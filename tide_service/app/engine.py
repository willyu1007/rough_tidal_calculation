from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable, Sequence
import numpy as np

from .config import Settings
from .data.loader import DataLoader
from .interpolate import Interpolator


def parse_time(value: str) -> datetime:
    normalized = value.replace("Z", "+00:00")
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@dataclass(frozen=True)
class TideResult:
    height_m: float | None
    components_used: list[str]
    methods_used: list[str]
    warnings: list[str]


class TideEngine:
    def __init__(self, settings: Settings, loader: DataLoader, interpolator: Interpolator) -> None:
        self.settings = settings
        self.loader = loader
        self.interpolator = interpolator
        self.epoch = parse_time(settings.epoch_utc)

    def _resolve_mode(self, mode: str | None) -> tuple[str, bool, list[str], list[str]]:
        ocean_constituents = self.loader.available_constituents("ocean")
        load_constituents = self.loader.available_constituents("load")
        include_load = False
        if mode in (None, "", "default"):
            return "default", include_load, ocean_constituents, []
        if mode in ("main", "primary"):
            selected = [c for c in self.settings.primary_constituents if c in ocean_constituents]
            return "main", include_load, selected, []
        if mode in ("ocean_load", "with_load", "include_load", "load"):
            include_load = True
            selected = sorted(set(ocean_constituents) | set(load_constituents))
            return "ocean_load", include_load, selected, []
        return "default", include_load, ocean_constituents, [f"unknown_mode:{mode}"]

    def _resolve_constituents(
        self, mode: str | None, constituents: Iterable[str] | None
    ) -> tuple[list[str], bool, list[str]]:
        mode_name, include_load, defaults, warnings = self._resolve_mode(mode)
        if constituents:
            selected = [c.strip().upper() for c in constituents if c.strip()]
            return selected, include_load, warnings
        return defaults, include_load, warnings

    def _interpolate_constituent(
        self, constituent: str, lat: float, lon: float, include_load: bool
    ) -> tuple[complex | None, list[str], list[str]]:
        warnings: list[str] = []
        methods: list[str] = []
        z_total: complex | None = None
        try:
            ocean_grid = self.loader.load_grid(constituent, "ocean")
            result = self.interpolator.interpolate(ocean_grid, lat, lon)
            warnings.extend(result.warnings)
            if result.value is not None:
                z_total = result.value
                methods.append(result.method)
        except FileNotFoundError:
            warnings.append(f"missing_ocean:{constituent}")

        if include_load:
            try:
                load_grid = self.loader.load_grid(constituent, "load")
                result = self.interpolator.interpolate(load_grid, lat, lon)
                warnings.extend(result.warnings)
                if result.value is not None:
                    z_total = (z_total or 0.0) + result.value
                    methods.append(result.method)
            except FileNotFoundError:
                warnings.append(f"missing_load:{constituent}")

        return z_total, warnings, methods

    def compute_height(
        self,
        lat: float,
        lon: float,
        timestamp: str,
        mode: str | None = "default",
        constituents: Iterable[str] | None = None,
    ) -> TideResult:
        warnings: list[str] = []
        selected, include_load, mode_warnings = self._resolve_constituents(mode, constituents)
        warnings.extend(mode_warnings)
        dt = parse_time(timestamp)
        t_seconds = (dt - self.epoch).total_seconds()

        total = 0.0
        used: list[str] = []
        methods_used: list[str] = []
        for constituent in selected:
            freq = self.settings.frequencies_rad_per_sec.get(constituent.upper())
            if freq is None:
                warnings.append(f"missing_frequency:{constituent}")
                continue
            z, interp_warnings, interp_methods = self._interpolate_constituent(
                constituent, lat, lon, include_load
            )
            warnings.extend(interp_warnings)
            if z is None or not np.isfinite(z):
                warnings.append(f"missing_data:{constituent}")
                continue
            total += float(np.real(z * np.exp(1j * freq * t_seconds)))
            used.append(constituent.upper())
            methods_used.extend(interp_methods)

        if not used:
            warnings.append("no_valid_components")
            return TideResult(height_m=None, components_used=[], methods_used=[], warnings=warnings)

        return TideResult(height_m=total, components_used=used, methods_used=methods_used, warnings=warnings)

    def compute_series(
        self,
        lat: float,
        lon: float,
        timestamps: Sequence[str],
        mode: str | None = "default",
        constituents: Iterable[str] | None = None,
    ) -> list[TideResult]:
        warnings: list[str] = []
        selected, include_load, mode_warnings = self._resolve_constituents(mode, constituents)
        warnings.extend(mode_warnings)
        if not timestamps:
            return []

        t_seconds = np.array([(parse_time(ts) - self.epoch).total_seconds() for ts in timestamps])

        used: list[str] = []
        methods_used: list[str] = []
        z_values: list[complex] = []
        freq_values: list[float] = []
        for constituent in selected:
            freq = self.settings.frequencies_rad_per_sec.get(constituent.upper())
            if freq is None:
                warnings.append(f"missing_frequency:{constituent}")
                continue
            z, interp_warnings, interp_methods = self._interpolate_constituent(
                constituent, lat, lon, include_load
            )
            warnings.extend(interp_warnings)
            if z is None or not np.isfinite(z):
                warnings.append(f"missing_data:{constituent}")
                continue
            used.append(constituent.upper())
            methods_used.extend(interp_methods)
            z_values.append(z)
            freq_values.append(freq)

        if not used:
            warnings.append("no_valid_components")
            return [
                TideResult(height_m=None, components_used=[], methods_used=[], warnings=warnings)
                for _ in timestamps
            ]

        z_array = np.array(z_values, dtype=np.complex128)
        freq_array = np.array(freq_values, dtype=float)
        phase = freq_array[:, None] * t_seconds[None, :]
        contribution = np.real(z_array[:, None] * np.exp(1j * phase))
        heights = contribution.sum(axis=0)

        return [
            TideResult(
                height_m=float(height),
                components_used=used,
                methods_used=methods_used,
                warnings=warnings,
            )
            for height in heights
        ]
