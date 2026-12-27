"""Typed, range-checked access to the settings in a parsed config file."""

import math
from typing import Any, Optional

KNOWN_SETTINGS: dict[str, frozenset[str]] = {
    "device": frozenset({"address", "name"}),
    "lock": frozenset({
        "distance_m", "hysteresis_m", "check_interval_s", "missing_timeout_s", "samples",
        "breach_samples", "lock_cooldown_s", "command", "rssi_fallback", "debug",
        "link_rssi_threshold",
    }),
    "bluetooth": frozenset({"adapter", "tx_power", "path_loss_exponent"}),
}


def unknown_settings(data: dict[str, Any]) -> list[str]:
    """Sections and keys BlueLock doesn't know, which are most likely typos."""
    unknown = []
    for section, values in data.items():
        if section not in KNOWN_SETTINGS:
            unknown.append(f"[{section}]")
        elif isinstance(values, dict):
            unknown += [f"{section}.{key}" for key in values if key not in KNOWN_SETTINGS[section]]
    return unknown


class SettingsReader:
    """Reads settings, collecting every problem so they can be reported at once.

    A bad value yields its default, so reading can go on; call
    ``raise_if_invalid()`` before using any of the results.
    """

    def __init__(self, data: dict[str, Any]) -> None:
        self._data = data
        self._errors = [
            f"{section} must be a [{section}] section"
            for section in KNOWN_SETTINGS
            if not isinstance(data.get(section, {}), dict)
        ]

    def raw(self, section: str, key: str, default: Any = None) -> Any:
        values = self._data.get(section, {})
        return values.get(key, default) if isinstance(values, dict) else default

    def number(
        self,
        section: str,
        key: str,
        default: Optional[float],
        minimum: Optional[float] = None,
        above: Optional[float] = None,
    ) -> Optional[float]:
        """A finite number, at least ``minimum`` or strictly greater than ``above``."""
        raw = self.raw(section, key, default)
        if raw is None:
            return None
        try:
            value = math.nan if isinstance(raw, bool) else float(raw)
        except (TypeError, ValueError, OverflowError):
            value = math.nan
        if not math.isfinite(value):
            return self._reject(section, key, raw, "a number", default)
        if minimum is not None and value < minimum:
            return self._reject(section, key, raw, f"{minimum} or more", default)
        if above is not None and value <= above:
            return self._reject(section, key, raw, f"greater than {above}", default)
        return value

    def integer(
        self, section: str, key: str, default: Optional[int], minimum: Optional[int] = None
    ) -> Optional[int]:
        value = self.number(section, key, default, minimum=minimum)
        return None if value is None else int(value)

    def text(self, section: str, key: str) -> Optional[str]:
        raw = self.raw(section, key)
        if raw is None or isinstance(raw, str):
            return raw
        return self._reject(section, key, raw, "text in quotes", None)

    def boolean(self, section: str, key: str, default: bool) -> bool:
        raw = self.raw(section, key, default)
        if isinstance(raw, bool):
            return raw
        return self._reject(section, key, raw, "true or false, without quotes", default)

    def raise_if_invalid(self) -> None:
        if self._errors:
            raise ValueError("Invalid config: " + "; ".join(self._errors))

    def _reject(self, section: str, key: str, raw: Any, expected: str, default: Any) -> Any:
        self._errors.append(f"{section}.{key} must be {expected} (got {raw!r})")
        return default
