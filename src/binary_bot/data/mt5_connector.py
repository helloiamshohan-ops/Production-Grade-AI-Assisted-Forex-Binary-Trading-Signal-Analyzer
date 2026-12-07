"""Read-only MetaTrader 5 connector.

This module is the **only** place that imports ``MetaTrader5``. It exposes a
deliberately narrow, read-only surface: terminal/account info, symbol
discovery, ticks and rates. There is no order, trade, or position function
here, and the GUI/core never receives the raw module.

``MetaTrader5`` is Windows-only and is imported lazily so the rest of the
application (and the test suite) works on any platform.

**Time semantics.** MT5 terminals encode times either as absolute UTC epochs
("native UTC") or as the broker server's wall clock expressed as a Unix-shaped
epoch ("server clock", e.g. 3 hours ahead of UTC on a UTC+3 broker). MetaQuotes
does not expose a reliable ``timezone`` attribute on ``terminal_info()``, so the
connector detects the mode empirically from live ticks: a tick whose epoch is
ahead of the local UTC clock by an exact quarter-hour multiple is a server
clock running that many hours fast. Historical rates are normalised with the
same detected offset. Windows local time is used only for display. Internal
market timestamps are always timezone-aware UTC.
"""

from __future__ import annotations

import importlib
import time
from abc import ABC, abstractmethod
from contextlib import suppress
from datetime import UTC, datetime
from typing import Any

from binary_bot.data.mt5_discovery import (
    discover_terminal,
    is_running,
    launch_terminal,
)
from binary_bot.data.types import Candle, ConnectionState, DataSourceStatus, SymbolInfo, Tick
from binary_bot.utils.dst_history import assign_utc_times
from binary_bot.utils.logging import get_logger
from binary_bot.utils.time_utils import as_utc, utc_now

log = get_logger("data.mt5_connector", "mt5")

TIMEFRAME_M1 = 1

# Empirical MT5 clock-mode detection.
NATIVE_MODE = "native-utc"
SERVER_CLOCK_MODE = "server-clock"
# A fresh tick ahead of the local UTC clock by more than this is never jitter.
_FUTURE_TOLERANCE_SECONDS = 90.0
# A server-clock offset must align to a quarter hour (IANA offsets are always
# multiples of 15 minutes) and the observed skew must match it within this
# many seconds. This rejects arbitrary local-clock skew being misread as a
# broker offset.
_OFFSET_ALIGNMENT_SECONDS = 30.0
_OFFSET_QUANTUM_SECONDS = 900.0
_MAX_OFFSET_HOURS = 14.0
# Re-check a detected offset periodically (broker DST switches shift it by 1h).
_OFFSET_RECHECK_SECONDS = 300.0


class MarketDataSource(ABC):
    """Abstract read-only market-data source."""

    name: str = "abstract"

    @abstractmethod
    def connect(self) -> ConnectionState: ...

    @abstractmethod
    def disconnect(self) -> None: ...

    @abstractmethod
    def connection_state(self) -> ConnectionState: ...

    @abstractmethod
    def discover_symbols(self, canonicals: tuple[str, ...]) -> dict[str, SymbolInfo]: ...

    @abstractmethod
    def get_tick(self, symbol: str) -> Tick | None: ...

    @abstractmethod
    def get_ticks_range(
        self, symbol: str, start: datetime, end: datetime
    ) -> list[Tick]: ...

    @abstractmethod
    def get_candles(
        self, symbol: str, timeframe_minutes: int, count: int
    ) -> list[Candle]: ...

    def select_symbol(self, symbol: str) -> bool:
        """Best-effort Market Watch subscription for tick streaming.

        The default is a no-op so alternative sources (synthetic, recording)
        need no terminal. ``MT5Connector`` overrides it.
        """
        return True

    def last_tick_diagnostics(self, symbol: str) -> dict[str, Any] | None:
        """Raw values observed during the most recent tick retrieval.

        Diagnostics only; contains prices-independent clock data, never
        credentials. ``None`` for sources that do not support it.
        """
        return None

    def request_offset_refresh(self) -> None:
        """Ask the source to re-check its clock-mode interpretation.

        No-op by default. Callers use this after a batch of timestamp
        rejections so a stale auto-detection cannot pin the feed.
        """
        return None


def _row_names(raw: Any, required: tuple[str, ...]) -> set[str]:
    dtype = getattr(raw, "dtype", None)
    names = getattr(dtype, "names", None)
    if names:
        return set(names)
    first = next(iter(raw), None)
    if isinstance(first, dict):
        return set(first)
    return set(required)


def _row_get(row: Any, names: set[str], key: str, default: Any) -> Any:
    if key not in names:
        return default
    try:
        return row[key]
    except Exception:  # noqa: BLE001 - fall back to .get for mapping-like rows
        getter = getattr(row, "get", None)
        return getter(key, default) if callable(getter) else default


def _row_epoch(row: Any, names: set[str]) -> float:
    ms = float(_row_get(row, names, "time_msc", 0) or 0)
    if ms > 0:
        return ms / 1000.0
    return float(_row_get(row, names, "time", 0) or 0)


def _load_mt5() -> Any | None:
    """Import MetaTrader5, returning None when unavailable (non-Windows)."""
    try:
        return importlib.import_module("MetaTrader5")
    except ImportError:
        return None


class MT5Connector(MarketDataSource):
    """Windows MT5 read-only adapter.

    The connector is intentionally stateless with respect to threads: MT5's
    Python binding is initialized once per process. All calls are wrapped so a
    terminal disappearance surfaces as a domain error, never a raw traceback.
    """

    name = "mt5"

    def __init__(
        self,
        *,
        terminal_path: str | None = None,
        timeout: float = 10.0,
        auto_start: bool = False,
        auto_start_approved: bool = False,
        server_utc_offset_hours: float | None = None,
        broker_dst_rule: str | None = None,
    ) -> None:
        self._terminal_path_override = terminal_path
        self._timeout = timeout
        self._auto_start = auto_start
        self._auto_start_approved = auto_start_approved
        self._configured_offset = server_utc_offset_hours
        rule = (broker_dst_rule or "").strip().lower()
        self._broker_dst_rule = rule if rule in {"eu", "us"} else None
        if rule and self._broker_dst_rule is None:
            log.warning(
                "Unknown mt5.broker_dst_rule %r ignored (expected 'eu' or 'us')",
                broker_dst_rule,
            )
        self._mt5: Any = None
        self._path: str | None = None
        self._server_offset_hours: float = 0.0
        self._offset_source: str = "unresolved"
        self._time_mode: str = NATIVE_MODE
        self._last_offset_refresh = time.monotonic()
        self._offset_refresh_requested = False
        self._last_detection_warn = 0.0
        self._tick_diagnostics: dict[str, dict[str, Any]] = {}
        self._state = ConnectionState(status=DataSourceStatus.UNKNOWN)
        self._initialized = False

    # -- lifecycle ----------------------------------------------------------- #
    def connect(self) -> ConnectionState:
        mt5 = _load_mt5()
        if mt5 is None:
            self._state = ConnectionState(
                status=DataSourceStatus.NOT_INSTALLED,
                error="MetaTrader5 package unavailable (Windows-only)",
            )
            return self._state
        self._mt5 = mt5

        try:
            path = discover_terminal(self._terminal_path_override)
        except Exception as exc:
            self._state = ConnectionState(status=DataSourceStatus.NOT_INSTALLED, error=str(exc))
            return self._state

        if not is_running():
            if self._auto_start and self._auto_start_approved:
                log.warning("MT5 not running; launching approved terminal %s", path)
                if not launch_terminal(path):
                    self._state = ConnectionState(
                        status=DataSourceStatus.NOT_RUNNING,
                        terminal_path=str(path),
                        error="Auto-start failed",
                    )
                    return self._state
                time.sleep(2.0)
            else:
                self._state = ConnectionState(
                    status=DataSourceStatus.NOT_RUNNING,
                    terminal_path=str(path),
                    error="Terminal installed but not running",
                )
                return self._state

        init_kwargs: dict[str, Any] = {"timeout": int(self._timeout * 1000)}
        if self._terminal_path_override:
            init_kwargs["path"] = str(path)
        ok = False
        try:
            ok = bool(mt5.initialize(**init_kwargs))
        except Exception as exc:  # noqa: BLE001 - surface any binding failure
            log.exception("MT5 initialize raised")
            self._state = ConnectionState(
                status=DataSourceStatus.ERROR,
                terminal_path=str(path),
                error=f"initialize() failed: {exc}",
            )
            return self._state

        if not ok:
            code = getattr(mt5, "last_error", lambda: ("?", "?"))()
            self._state = ConnectionState(
                status=DataSourceStatus.DISCONNECTED,
                terminal_path=str(path),
                error=f"initialize() returned False: {code}",
            )
            return self._state

        self._path = str(path)
        self._initialized = True
        self._resolve_server_offset()
        self._state = self._build_state(status=DataSourceStatus.CONNECTED)
        log.info(
            "Connected to MT5 at %s (clock mode: %s, offset %+.2fh via %s)",
            self._path,
            self._time_mode,
            self._server_offset_hours,
            self._offset_source,
        )
        return self._state

    def disconnect(self) -> None:
        if self._mt5 is not None and self._initialized:
            try:
                self._mt5.shutdown()
            except Exception:  # noqa: BLE001
                log.exception("MT5 shutdown raised")
        self._initialized = False
        self._state = ConnectionState(status=DataSourceStatus.DISCONNECTED)
        log.info("Disconnected from MT5")

    def connection_state(self) -> ConnectionState:
        if not self._initialized:
            return self._state
        try:
            info = self._mt5.terminal_info()
        except Exception as exc:  # noqa: BLE001
            return ConnectionState(status=DataSourceStatus.ERROR, error=str(exc))
        if info is None:
            return ConnectionState(
                status=DataSourceStatus.DISCONNECTED,
                terminal_path=self._path,
                error="terminal_info() returned None",
            )
        return self._build_state(status=DataSourceStatus.CONNECTED)

    # -- symbol discovery ---------------------------------------------------- #
    def discover_symbols(self, canonicals: tuple[str, ...]) -> dict[str, SymbolInfo]:
        self._require_initialized()
        available = self._available_symbols()
        result: dict[str, SymbolInfo] = {}
        for canonical in canonicals:
            broker_symbol = self._match_symbol(canonical, available)
            if broker_symbol is None:
                log.warning("Symbol %s not available on this broker", canonical)
                continue
            info = self._symbol_info(broker_symbol)
            if info is not None:
                result[canonical] = info
        return result

    def _available_symbols(self) -> tuple[str, ...]:
        try:
            symbols = self._mt5.symbols_get()
        except Exception:  # noqa: BLE001
            log.exception("symbols_get() failed")
            return ()
        if not symbols:
            return ()
        return tuple(str(getattr(s, "name", "")) for s in symbols)

    def _match_symbol(self, canonical: str, available: tuple[str, ...]) -> str | None:
        if canonical in available:
            return canonical
        base = canonical.upper()
        candidates = [
            name
            for name in available
            if name.upper().startswith(base)
            or base in name.upper().replace(".", "").replace("_", "")
        ]
        if not candidates:
            return None
        # Prefer the shortest / plainest name (EURUSD over EURUSD.a over EURUSDm.raw).
        candidates.sort(key=lambda n: (len(n), n))
        return candidates[0]

    def _symbol_info(self, broker_symbol: str) -> SymbolInfo | None:
        try:
            raw = self._mt5.symbol_info(broker_symbol)
        except Exception:  # noqa: BLE001
            log.exception("symbol_info(%s) failed", broker_symbol)
            return None
        if raw is None:
            return None
        canonical = broker_symbol.upper().rstrip("0123456789")
        return SymbolInfo(
            canonical=canonical,
            broker_symbol=broker_symbol,
            digits=int(getattr(raw, "digits", 5)),
            point=float(getattr(raw, "point", 1e-5)),
            tick_size=float(getattr(raw, "trade_tick_size", getattr(raw, "point", 1e-5))),
            tick_value=float(getattr(raw, "trade_tick_value", 1.0)),
            contract_size=float(getattr(raw, "trade_contract_size", 100000.0)),
            min_volume=float(getattr(raw, "volume_min", 0.01)),
            max_volume=float(getattr(raw, "volume_max", 100.0)),
            volume_step=float(getattr(raw, "volume_step", 0.01)),
            description=str(getattr(raw, "description", "")),
            visible=bool(getattr(raw, "visible", True)),
            path=str(getattr(raw, "path", "")),
            supported=True,
        )

    def select_symbol(self, broker_symbol: str) -> bool:
        """Enable a symbol in Market Watch (required for tick streaming)."""
        self._require_initialized()
        try:
            return bool(self._mt5.symbol_select(broker_symbol, True))
        except Exception:  # noqa: BLE001
            log.exception("symbol_select(%s) failed", broker_symbol)
            return False

    # -- ticks --------------------------------------------------------------- #
    def get_tick(self, symbol: str) -> Tick | None:
        self._require_initialized()
        try:
            raw = self._mt5.symbol_info_tick(symbol)
        except Exception:  # noqa: BLE001
            log.exception("symbol_info_tick(%s) failed", symbol)
            return None
        if raw is None:
            return None
        raw_time_s = float(getattr(raw, "time", 0) or 0.0)
        raw_time_msc = float(getattr(raw, "time_msc", 0) or 0.0)
        if raw_time_s <= 0 and raw_time_msc <= 0:
            log.warning("Rejecting MT5 tick for %s: non-positive epoch %s", symbol, raw_time_s)
            return None
        epoch_s = raw_time_msc / 1000.0 if raw_time_msc > 0 else raw_time_s
        now = utc_now()
        offset_h = self._offset_hours_for(epoch_s, now)
        tick_time = datetime.fromtimestamp(epoch_s - offset_h * 3600.0, tz=UTC)
        self._tick_diagnostics[symbol] = {
            "raw_time": raw_time_s,
            "raw_time_msc": raw_time_msc if raw_time_msc > 0 else None,
            "time_mode": self._time_mode,
            "offset_hours": offset_h,
            "interpreted_utc": tick_time,
            "local_display": tick_time.astimezone(),
            "now_utc": now,
        }
        spread = float(getattr(raw, "ask", 0)) - float(getattr(raw, "bid", 0))
        return Tick(
            symbol=symbol,
            time=tick_time,
            bid=float(raw.bid),
            ask=float(raw.ask),
            last=float(getattr(raw, "last", 0.0)) or None,
            volume=float(getattr(raw, "volume", 0.0)),
            spread=spread if spread >= 0 else None,
            source=self.name,
        )

    def get_ticks_range(self, symbol: str, start: datetime, end: datetime) -> list[Tick]:
        self._require_initialized()
        flags = getattr(self._mt5, "COPY_TICKS_ALL", 1)
        try:
            raw = self._mt5.copy_ticks_range(
                symbol, self._as_mt5_query_time(start), self._as_mt5_query_time(end), flags
            )
        except Exception:  # noqa: BLE001
            log.exception("copy_ticks_range(%s) failed", symbol)
            return []
        ticks: list[Tick] = []
        if raw is None:
            return ticks
        now = utc_now()
        names = _row_names(raw, ("time", "time_msc", "bid", "ask", "last", "volume"))
        row_epochs = [_row_epoch(row, names) for row in raw]
        self._note_epoch_rows(row_epochs, now)
        assigned_times = self._assign_times(row_epochs, resource=f"ticks[{symbol}]")
        lo, hi = as_utc(start), as_utc(end)
        for row, server_time in zip(raw, assigned_times, strict=True):
            if server_time < lo or server_time > hi:
                continue  # expanded pre-detection query bounds: keep only the request
            bid = float(_row_get(row, names, "bid", 0.0))
            ask = float(_row_get(row, names, "ask", 0.0))
            spread = ask - bid
            ticks.append(
                Tick(
                    symbol=symbol,
                    time=server_time,
                    bid=bid,
                    ask=ask,
                    last=float(_row_get(row, names, "last", 0.0) or 0.0) or None,
                    volume=float(_row_get(row, names, "volume", 0.0) or 0.0),
                    spread=spread if spread >= 0 else None,
                    source=self.name,
                )
            )
        ticks.sort(key=lambda t: t.time)
        return ticks

    # -- candles ------------------------------------------------------------- #
    def get_candles(self, symbol: str, timeframe_minutes: int, count: int) -> list[Candle]:
        self._require_initialized()
        tf = self._timeframe_constant(timeframe_minutes)
        now = utc_now()
        try:
            raw = self._mt5.copy_rates_from(symbol, tf, self._as_mt5_query_time(now), int(count))
        except Exception:  # noqa: BLE001
            log.exception("copy_rates_from(%s) failed", symbol)
            return []
        return self._rates_to_candles(symbol, raw, point=self._symbol_point(symbol))

    def get_candles_range(
        self, symbol: str, timeframe_minutes: int, start: datetime, end: datetime
    ) -> list[Candle]:
        self._require_initialized()
        tf = self._timeframe_constant(timeframe_minutes)
        try:
            raw = self._mt5.copy_rates_range(
                symbol, tf, self._as_mt5_query_time(start), self._as_mt5_query_time(end)
            )
        except Exception:  # noqa: BLE001
            log.exception("copy_rates_range(%s) failed", symbol)
            return []
        return self._rates_to_candles(
            symbol, raw, point=self._symbol_point(symbol), start=start, end=end
        )

    def _symbol_point(self, symbol: str) -> float:
        info = self._symbol_info(symbol)
        return float(info.point) if info is not None else 1e-5

    def _rates_to_candles(
        self,
        symbol: str,
        raw: Any,
        *,
        point: float = 1e-5,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[Candle]:
        if raw is None:
            return []
        names = _row_names(raw, ("time", "open", "high", "low", "close", "tick_volume", "spread", "real_volume"))
        now = utc_now()
        row_epochs = [_row_epoch(row, names) for row in raw]
        if row_epochs:
            self._note_epoch_rows(row_epochs, now)
        assigned_times = self._assign_times(row_epochs, resource=f"candles[{symbol}]")
        lo = as_utc(start) if start is not None else None
        hi = as_utc(end) if end is not None else None
        candles: list[Candle] = []
        for row, open_time in zip(raw, assigned_times, strict=True):
            if (lo is not None and open_time < lo) or (hi is not None and open_time > hi):
                continue  # expanded pre-detection query bounds: keep only the request
            spread_points = float(_row_get(row, names, "spread", 0.0) or 0.0)
            candles.append(
                Candle(
                    symbol=symbol,
                    time=open_time,
                    open=float(_row_get(row, names, "open", 0.0)),
                    high=float(_row_get(row, names, "high", 0.0)),
                    low=float(_row_get(row, names, "low", 0.0)),
                    close=float(_row_get(row, names, "close", 0.0)),
                    tick_volume=float(_row_get(row, names, "tick_volume", 0.0) or 0.0),
                    spread=(spread_points * point) if spread_points >= 0 else None,
                    real_volume=float(_row_get(row, names, "real_volume", 0.0) or 0.0),
                    source=self.name,
                )
            )
        candles.sort(key=lambda c: c.time)
        return candles

    # -- internals ----------------------------------------------------------- #
    def _timeframe_constant(self, minutes: int) -> int:
        mapping = {
            1: TIMEFRAME_M1,
            5: getattr(self._mt5, "TIMEFRAME_M5", 5),
            15: getattr(self._mt5, "TIMEFRAME_M15", 15),
            60: getattr(self._mt5, "TIMEFRAME_H1", 16385),
        }
        return int(mapping.get(minutes, TIMEFRAME_M1))

    def _require_initialized(self) -> None:
        if not self._initialized or self._mt5 is None:
            from binary_bot.core.exceptions import MT5ConnectionError

            raise MT5ConnectionError("MT5 connector is not initialised")
        assert self._mt5 is not None

    # -- clock-mode detection ------------------------------------------------ #
    @staticmethod
    def _aligned_offset_seconds(delta_seconds: float) -> float | None:
        """Return the quarter-hour-aligned offset for a future tick skew.

        Returns ``None`` when the skew is not within
        ``_OFFSET_ALIGNMENT_SECONDS`` of a quarter-hour multiple (or out of a
        plausible range) — e.g. arbitrary local-clock skew, which must not be
        mistaken for a broker offset.
        """
        if delta_seconds <= 0:
            return None
        nearest = round(delta_seconds / _OFFSET_QUANTUM_SECONDS) * _OFFSET_QUANTUM_SECONDS
        if nearest <= 0 or nearest > _MAX_OFFSET_HOURS * 3600.0:
            return None
        if abs(delta_seconds - nearest) > _OFFSET_ALIGNMENT_SECONDS:
            return None
        return nearest

    def _detect_from_epoch(self, epoch_seconds: float, now: datetime, *, reason: str) -> float:
        """Switch to server-clock mode based on evidence in a live epoch."""
        now_epoch = now.timestamp()
        delta = float(epoch_seconds) - now_epoch
        aligned = self._aligned_offset_seconds(delta)
        if aligned is None:
            should_log = (
                time.monotonic() - self._last_detection_warn > _OFFSET_RECHECK_SECONDS
            )
            self._last_detection_warn = time.monotonic()
            if should_log:
                log.warning(
                    "MT5 tick epoch is %+.0fs ahead of the local UTC clock but is not "
                    "aligned to a broker offset; keeping UTC interpretation. Check the "
                    "terminal machine's system clock, or set mt5.server_utc_offset_hours "
                    "to the broker's offset (e.g. 2 or 3 for most forex brokers).",
                    delta,
                )
            return 0.0
        self._time_mode = SERVER_CLOCK_MODE
        self._server_offset_hours = aligned / 3600.0
        self._offset_source = f"tick-detection({reason})"
        self._last_offset_refresh = time.monotonic()
        self._offset_refresh_requested = False
        log.warning(
            "Detected MT5 broker server clock (%s): tick epochs run %+.2fh ahead of "
            "UTC. Interpreting all MT5 timestamps with offset %+.2fh. Set "
            "mt5.server_utc_offset_hours to pin this value and silence detection.",
            reason,
            self._server_offset_hours,
            self._server_offset_hours,
        )
        return self._server_offset_hours

    def _offset_hours_for(self, epoch_seconds: float, now: datetime | None = None) -> float:
        """Return the configured or auto-detected offset for one MT5 epoch.

        Updates the detection state machine. Detection is intentionally based
        on live tick/candle epochs rather than on ``terminal_info()``
        attributes, which the Python binding does not reliably expose.
        """
        if self._configured_offset is not None:
            self._time_mode = SERVER_CLOCK_MODE
            self._offset_source = "config"
            return float(self._configured_offset)

        now = now if now is not None else utc_now()
        if self._offset_refresh_requested or (
            self._time_mode == SERVER_CLOCK_MODE
            and time.monotonic() - self._last_offset_refresh > _OFFSET_RECHECK_SECONDS
        ):
            # Periodic re-check (broker DST) or an explicit request from the
            # feed after repeated rejections: re-anchor to the live epoch.
            self._offset_refresh_requested = False
            self._last_offset_refresh = time.monotonic()
            delta = float(epoch_seconds) - now.timestamp()
            aligned = self._aligned_offset_seconds(delta)
            if aligned is not None:
                refreshed = aligned / 3600.0
                jump = abs(refreshed - self._server_offset_hours)
                if jump > 1.0 + 1e-9:
                    # EU/US DST moves a broker clock by exactly 1 h. A larger
                    # step is a re-based broker clock or corrupt ticks — the
                    # future-timestamp validation must not be silently
                    # re-anchored onto an arbitrary new offset.
                    log.warning(
                        "MT5 broker clock re-detected %+.2fh -> %+.2fh (jump "
                        "%.2fh > 1 h, not a DST transition); keeping the "
                        "previous offset. If the broker really moved its clock, "
                        "pin mt5.server_utc_offset_hours.",
                        self._server_offset_hours,
                        refreshed,
                        jump,
                    )
                elif jump >= 0.25:
                    log.warning(
                        "MT5 broker clock offset re-detected %+.2fh -> %+.2fh "
                        "(DST or detection drift)",
                        self._server_offset_hours,
                        refreshed,
                    )
                    self._server_offset_hours = refreshed
                    self._time_mode = SERVER_CLOCK_MODE
                    self._offset_source = "tick-detection(recheck)"
            elif self._time_mode == SERVER_CLOCK_MODE and abs(delta) <= _FUTURE_TOLERANCE_SECONDS:
                # Broker now reports native UTC (e.g. UTC broker, or DST back to
                # standard time): flip back rather than reject every tick.
                log.warning(
                    "MT5 broker clock now matches UTC within %.0fs; switching "
                    "interpretation from server-clock to native UTC",
                    delta,
                )
                self._time_mode = NATIVE_MODE
                self._server_offset_hours = 0.0
                self._offset_source = "tick-detection(recheck)"

        if self._time_mode == SERVER_CLOCK_MODE:
            return self._server_offset_hours

        delta = float(epoch_seconds) - now.timestamp()
        if abs(delta) <= _FUTURE_TOLERANCE_SECONDS:
            return 0.0
        if delta > _FUTURE_TOLERANCE_SECONDS:
            return self._detect_from_epoch(epoch_seconds, now, reason="future-tick")
        # Lagging epoch: indistinguishable from a stale (closed-market) snapshot.
        # Negative broker offsets (e.g. US brokers) cannot be auto-detected from
        # ticks alone; set mt5.server_utc_offset_hours for those.
        log.debug(
            "MT5 tick epoch lags UTC by %.0fs; treating as stale data "
            "(not auto-adjusting). If this is a US-broker server clock, set "
            "mt5.server_utc_offset_hours.",
            -delta,
        )
        return 0.0

    def _note_epoch_rows(self, epochs: list[float], now: datetime | None = None) -> None:
        """Feed a batch of MT5 epochs (rates/ticks history) into detection.

        Newest rows within the offset of ``now`` that lie in the future prove the
        server-clock mode even when no live tick is available (e.g. closed
        market at launch). Detection state is updated in place.
        """
        if self._configured_offset is not None or not epochs:
            return
        now = now if now is not None else utc_now()
        newest = max(float(e) for e in epochs)
        delta = newest - now.timestamp()
        if delta > _FUTURE_TOLERANCE_SECONDS:
            aligned = self._aligned_offset_seconds(delta)
            if aligned is not None and self._time_mode != SERVER_CLOCK_MODE:
                self._time_mode = SERVER_CLOCK_MODE
                self._server_offset_hours = aligned / 3600.0
                self._offset_source = "rates-detection(future-candle)"
                self._last_offset_refresh = time.monotonic()
                log.warning(
                    "Detected MT5 broker server clock from historical rates: "
                    "candle epochs run %+.2fh ahead of UTC; interpreting all MT5 "
                    "timestamps with offset %+.2fh.",
                    self._server_offset_hours,
                    self._server_offset_hours,
                )

    def _convert_epoch(self, epoch_seconds: float) -> datetime:
        """Convert an MT5 epoch using the current (already resolved) offset."""
        return datetime.fromtimestamp(
            float(epoch_seconds) - self._server_offset_hours * 3600.0, tz=UTC
        )

    def _assign_times(self, epochs: list[float], *, resource: str) -> list[datetime]:
        """Assign per-row UTC times over a whole batch.

        Applies the wall-clock segment repair for broker DST transitions
        (see :mod:`binary_bot.utils.dst_history`); the live single-tick path
        keeps using ``_convert_epoch``. Offset changes made during a batch's
        detection therefore never reinterpret already-converted rows.
        """
        assigned, seam_seen, rule_applied = assign_utc_times(
            epochs, self._server_offset_hours, rule=self._broker_dst_rule,
            now=utc_now(),
        )
        if seam_seen:
            if rule_applied:
                log.info(
                    "MT5 history for %s spans a broker DST fall-back seam; "
                    "per-segment offsets applied (rule=%s)",
                    resource,
                    self._broker_dst_rule,
                )
            else:
                log.warning(
                    "MT5 history for %s spans a broker DST fall-back seam and "
                    "mt5.broker_dst_rule is not set; pre-transition candles are "
                    "stamped with the current offset (±1 h across the seam). "
                    "Set mt5.broker_dst_rule ('eu' or 'us') for exact conversion.",
                    resource,
                )
        return assigned

    def _query_shift_hours(self) -> float:
        """Shift (hours) from UTC into the broker clock domain for queries.

        Known clock mode (configured pin or detected server clock): the
        current offset, exact. Undetected: the maximum plausible broker
        offset as a lookahead, so a broker whose clock is ahead still
        returns its forming bar — this is what lets rates-based detection
        fire at warm-up instead of silently missing the newest rows.
        """
        if self._configured_offset is not None or self._time_mode == SERVER_CLOCK_MODE:
            return float(self._server_offset_hours)
        return _MAX_OFFSET_HOURS

    def _as_mt5_query_time(self, dt: datetime) -> int:
        """Epoch seconds (UTC domain of the broker) for MT5 time queries.

        The Python binding accepts either a datetime or seconds since
        1970-01-01; an integer removes all doubt about which timezone a
        naive/aware datetime would be read in.
        """
        return int(round(as_utc(dt).timestamp() + self._query_shift_hours() * 3600.0))

    def request_offset_refresh(self) -> None:
        """Ask the connector to re-anchor its clock mode on the next call."""
        self._offset_refresh_requested = True

    def last_tick_diagnostics(self, symbol: str) -> dict[str, Any] | None:
        return self._tick_diagnostics.get(symbol)

    @property
    def time_mode(self) -> str:
        return self._time_mode

    def _resolve_server_offset(self) -> None:
        """Legacy hook kept for connect-time logging; real detection is empirical."""
        if self._configured_offset is not None:
            self._server_offset_hours = float(self._configured_offset)
            self._time_mode = SERVER_CLOCK_MODE
            self._offset_source = "config"
            log.info(
                "MT5 server UTC offset pinned by config: %+.2fh",
                self._server_offset_hours,
            )
            return
        log.info(
            "MT5 clock mode will be auto-detected from live ticks/rates "
            "(override with mt5.server_utc_offset_hours)."
        )

    def _build_state(self, *, status: DataSourceStatus) -> ConnectionState:
        info = None
        with suppress(Exception):
            info = self._mt5.terminal_info() if self._mt5 is not None else None
        account = None
        with suppress(Exception):
            account = self._mt5.account_info() if self._mt5 is not None else None
        accessible = self._available_symbols() if status is DataSourceStatus.CONNECTED else ()
        last_tick: datetime | None = None
        if accessible:
            # symbols_get() order is broker-defined and often starts with an
            # instrument with no usable tick stream; probe a few instead of
            # just the first so a live pair's tick surfaces in diagnostics.
            for candidate_symbol in accessible[:5]:
                probe = self.get_tick(candidate_symbol)
                if probe is not None:
                    last_tick = probe.time
                    break
            if last_tick is None:
                log.debug(
                    "connection_state: no usable tick from the first %d accessible symbols",
                    min(5, len(accessible)),
                )
        return ConnectionState(
            status=status,
            terminal_path=self._path,
            terminal_version=(
                str(getattr(info, "build", "")) if info is not None else None
            ),
            broker=str(getattr(account, "company", "") or "") or None,
            server=str(getattr(account, "server", "") or "") or None,
            account_login=str(getattr(account, "login", "") or "") or None,
            server_timezone_offset_hours=self._server_offset_hours,
            time_mode=self._time_mode,
            offset_source=self._offset_source,
            accessible_symbols=accessible,
            last_tick_time=last_tick,
            checked_at=utc_now(),
        )


class RecordingDataSource(MarketDataSource):
    """Test double that replays recorded MT5 responses.

    Used by integration tests and the diagnostic replay tool. It is never used
    in the live signal path.
    """

    name = "recording"

    def __init__(
        self,
        *,
        connection_state: ConnectionState,
        symbols: dict[str, SymbolInfo] | None = None,
        ticks: dict[str, list[Tick]] | None = None,
        candles: dict[str, list[Candle]] | None = None,
    ) -> None:
        self._state = connection_state
        self._symbols = symbols or {}
        self._ticks = ticks or {}
        self._candles = candles or {}
        self._disconnected = False

    def connect(self) -> ConnectionState:
        return self._state

    def disconnect(self) -> None:
        self._disconnected = True

    def connection_state(self) -> ConnectionState:
        return self._state

    def discover_symbols(self, canonicals: tuple[str, ...]) -> dict[str, SymbolInfo]:
        return {c: self._symbols[c] for c in canonicals if c in self._symbols}

    def get_tick(self, symbol: str) -> Tick | None:
        ticks = self._ticks.get(symbol)
        return ticks[-1] if ticks else None

    def get_ticks_range(self, symbol: str, start: datetime, end: datetime) -> list[Tick]:
        return [
            tick
            for tick in self._ticks.get(symbol, [])
            if start <= tick.time <= end
        ]

    def get_candles(self, symbol: str, timeframe_minutes: int, count: int) -> list[Candle]:
        return self._candles.get(symbol, [])[-count:]
