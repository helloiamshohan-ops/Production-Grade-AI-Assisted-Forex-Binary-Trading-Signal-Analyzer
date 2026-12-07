"""Canonical-to-broker symbol mapping.

Brokers suffix symbols (``EURUSD.a``, ``EURUSDm``, ``EURUSD_raw``). This module
resolves canonical pairs to broker names deterministically and reports any
unresolved pair explicitly rather than guessing silently.
"""

from __future__ import annotations

from binary_bot.data.types import SymbolInfo
from binary_bot.utils.logging import get_logger

log = get_logger("data.symbol_mapper", "market")

_SUFFIXES = ("", ".a", ".m", ".raw", "_raw", ".pro", "#", "m", "i")


def canonical_from_broker(name: str) -> str:
    """Best-effort canonical form from a broker symbol name.

    ``EURUSD.a`` -> ``EURUSD``; ``EURUSDm`` -> ``EURUSD``; ``EURUSD_RAW`` ->
    ``EURUSD``. Only the six majors are handled specially; other symbols are
    returned uppercased with dots/underscores removed.
    """
    upper = name.upper().strip()
    for major in ("EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD", "USDCAD", "NZDUSD"):
        if upper.startswith(major):
            remainder = upper[len(major) :]
            if remainder == "" or not remainder.isalpha() or remainder in {"M", "A", "RAW"}:
                return major
    return upper.replace(".", "").replace("_", "").replace("#", "")


class SymbolMapper:
    """Resolves and persists canonical -> broker symbol mappings."""

    def __init__(self, overrides: dict[str, str] | None = None) -> None:
        self._overrides = {k.upper(): v for k, v in (overrides or {}).items()}
        self._resolved: dict[str, str] = {}
        self._unresolved: list[str] = []

    @property
    def resolved(self) -> dict[str, str]:
        return dict(self._resolved)

    @property
    def unresolved(self) -> list[str]:
        return list(self._unresolved)

    def resolve(
        self,
        canonicals: tuple[str, ...],
        available: tuple[str, ...],
    ) -> dict[str, str]:
        """Map canonical pairs onto available broker symbols.

        Resolution order per canonical: explicit override, exact match,
        prefix/contains match (shortest candidate wins).
        """
        self._resolved = {}
        self._unresolved = []
        available_upper = {name.upper(): name for name in available}
        for canonical in canonicals:
            canonical_upper = canonical.upper()
            override = self._overrides.get(canonical_upper)
            if override:
                match = self._find(override, available)
                if match:
                    self._resolved[canonical] = match
                    continue
                log.warning("Configured override %s -> %s is not available", canonical, override)

            exact = available_upper.get(canonical_upper)
            if exact:
                self._resolved[canonical] = exact
                continue

            candidates = [
                name
                for name in available
                if canonical_upper in name.upper().replace(".", "").replace("_", "")
                or name.upper().startswith(canonical_upper)
            ]
            if candidates:
                candidates.sort(key=lambda n: (len(n), n))
                self._resolved[canonical] = candidates[0]
                continue

            self._unresolved.append(canonical)
            log.warning("No broker symbol resolves for %s", canonical)
        return self.resolved

    @staticmethod
    def _find(name: str, available: tuple[str, ...]) -> str | None:
        if name in available:
            return name
        upper = name.upper()
        for candidate in available:
            if candidate.upper() == upper:
                return candidate
        return None

    def build_symbol_infos(
        self,
        canonicals: tuple[str, ...],
        discovered: dict[str, SymbolInfo],
    ) -> dict[str, SymbolInfo]:
        """Attach canonical names to discovered broker symbol info."""
        result: dict[str, SymbolInfo] = {}
        for canonical in canonicals:
            info = discovered.get(canonical)
            if info is not None:
                info.canonical = canonical
                result[canonical] = info
        return result

    def suggest_overrides(self) -> dict[str, str]:
        return dict(self._overrides)
