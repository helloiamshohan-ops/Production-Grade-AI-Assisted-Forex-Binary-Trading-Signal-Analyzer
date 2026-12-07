"""Read-only MetaTrader 5 connector.

This module is the **only** place that imports ``MetaTrader5``. It exposes a
deliberately narrow, read-only surface: terminal/account info, symbol
discovery, ticks and rates. There is no order, trade, or position function
here, and the GUI/core never receives the raw module.

``MetaTrader5`` is Windows-only and is imported lazily so the rest of the
application (and the test suite) works on any platform.
"""

from __future__ import annotations

import importlib
import time
from abc import ABC, abstractmethod
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from typing import Any

from binary_bot.data.mt5_discovery import (
    discover_terminal,
    is_running,
    launch_terminal,
)
from binary_bot.data.types import Candle, ConnectionState, DataSourceStatus, SymbolInfo, Tick
from binary_bot.utils.logging import get_logger
from binary_bot.utils.time_utils import as_utc, utc_now

log = get_logger("data.mt5_connector", "mt5")

TIMEFRAME_M1 = 1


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
    ) -> None:
        self._terminal_path_override = terminal_path
        self._timeout = timeout
        self._auto_start = auto_start
        self._auto_start_approved = auto_start_approved
        self._configured_offset = server_utc_offset_hours
        self._mt5: Any = None
        self._path: str | None = None
        self._server_offset_hours: float = 0.0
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
        log.info("Connected to MT5 at %s (offset %+gh)", self._path, self._server_offset_hours)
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
        tick_time = self._server_to_utc(
            datetime.fromtimestamp(float(raw.time), tz=UTC)
        )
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
                symbol, as_utc(start), as_utc(end), flags
            )
        except Exception:  # noqa: BLE001
            log.exception("copy_ticks_range(%s) failed", symbol)
            return []
        ticks: list[Tick] = []
        if raw is None:
            return ticks
        for row in raw:
            server_time = self._server_to_utc(
                datetime.fromtimestamp(float(row["time"]), tz=UTC)
            )
            bid = float(row["bid"])
            ask = float(row["ask"])
            ticks.append(
                Tick(
                    symbol=symbol,
                    time=server_time,
                    bid=bid,
                    ask=ask,
                    last=float(row.get("last", 0.0)) or None,
                    volume=float(row.get("volume", 0.0)),
                    spread=float(row["ask"]) - float(row["bid"]) or None,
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
            raw = self._mt5.copy_rates_from(symbol, tf, now, int(count))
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
            raw = self._mt5.copy_rates_range(symbol, tf, as_utc(start), as_utc(end))
        except Exception:  # noqa: BLE001
            log.exception("copy_rates_range(%s) failed", symbol)
            return []
        return self._rates_to_candles(symbol, raw, point=self._symbol_point(symbol))

    def _symbol_point(self, symbol: str) -> float:
        info = self._symbol_info(symbol)
        return float(info.point) if info is not None else 1e-5

    def _rates_to_candles(self, symbol: str, raw: Any, *, point: float = 1e-5) -> list[Candle]:
        if raw is None:
            return []
        dtype = getattr(raw, "dtype", None)
        names = set(dtype.names if dtype is not None else ())
        candles: list[Candle] = []
        for row in raw:
            open_time = self._server_to_utc(
                datetime.fromtimestamp(float(row["time"]), tz=UTC)
            )
            spread_points = float(row["spread"]) if "spread" in names else 0.0
            candles.append(
                Candle(
                    symbol=symbol,
                    time=open_time,
                    open=float(row["open"]),
                    high=float(row["high"]),
                    low=float(row["low"]),
                    close=float(row["close"]),
                    tick_volume=float(row["tick_volume"]) if "tick_volume" in names else 0.0,
                    spread=(spread_points * point) if spread_points >= 0 else None,
                    real_volume=float(row["real_volume"]) if "real_volume" in names else 0.0,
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

    def _resolve_server_offset(self) -> None:
        if self._configured_offset is not None:
            self._server_offset_hours = float(self._configured_offset)
            return
        offset: float | None = None
        try:
            term = self._mt5.terminal_info()
            if term is not None and hasattr(term, "timezone"):
                offset = float(term.timezone)
        except (TypeError, ValueError, AttributeError):
            offset = None
        if offset is None:
            try:
                account = self._mt5.account_info()
                if account is not None and hasattr(account, "timezone"):
                    offset = float(account.timezone)
            except (TypeError, ValueError, AttributeError):
                offset = None
        if offset is None:
            log.warning(
                "MT5 did not expose a server timezone; assuming UTC. "
                "Set mt5.server_utc_offset_hours if candle alignment is off."
            )
            offset = 0.0
        self._server_offset_hours = offset

    def _server_to_utc(self, server_dt: datetime) -> datetime:
        """Convert a server-time datetime to UTC."""
        if server_dt.tzinfo is None:
            server_dt = server_dt.replace(tzinfo=UTC)
        return as_utc(server_dt - timedelta(hours=self._server_offset_hours))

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
            probe = self.get_tick(accessible[0])
            if probe is not None:
                last_tick = probe.time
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
