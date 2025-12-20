from __future__ import annotations

from dataclasses import dataclass
import numpy as np

from .data.loader import ConstituentGrid


@dataclass(frozen=True)
class InterpolationResult:
    value: complex | None
    method: str
    warnings: list[str]


def _nearest_index(values: np.ndarray, target: float) -> int:
    idx = int(np.searchsorted(values, target))
    if idx <= 0:
        return 0
    if idx >= values.size:
        return values.size - 1
    before = values[idx - 1]
    after = values[idx]
    return idx - 1 if (target - before) <= (after - target) else idx


def _window_indices(center: int, size: int, n: int, wrap: bool) -> list[int]:
    if n <= 0:
        return []
    if size >= n and not wrap:
        return list(range(n))
    half = size // 2
    start = center - half
    if wrap:
        return [int((start + i) % n) for i in range(size)]
    if start < 0:
        start = 0
    end = start + size
    if end > n:
        end = n
        start = max(0, end - size)
    return list(range(start, end))


def _adjust_lon(lon_values: np.ndarray, target_lon: float) -> np.ndarray:
    return lon_values + 360.0 * np.round((target_lon - lon_values) / 360.0)


def _quadratic_fit_complex(
    z: np.ndarray,
    lat_vals: np.ndarray,
    lon_vals: np.ndarray,
    target_lat: float,
    target_lon: float,
) -> complex | None:
    lon_adj = _adjust_lon(lon_vals, target_lon)
    y = lat_vals - target_lat
    x = lon_adj - target_lon
    xx, yy = np.meshgrid(x, y)

    real = np.real(z)
    imag = np.imag(z)
    mask = np.isfinite(real) & np.isfinite(imag)
    if mask.sum() < 6:
        return None
    A = np.column_stack(
        [
            np.ones(mask.sum()),
            xx[mask],
            yy[mask],
            xx[mask] ** 2,
            xx[mask] * yy[mask],
            yy[mask] ** 2,
        ]
    )
    try:
        coeff_real, *_ = np.linalg.lstsq(A, real[mask], rcond=None)
        coeff_imag, *_ = np.linalg.lstsq(A, imag[mask], rcond=None)
    except np.linalg.LinAlgError:
        return None
    return complex(coeff_real[0], coeff_imag[0])


def _bilinear_complex(
    z: np.ndarray,
    lat: np.ndarray,
    lon: np.ndarray,
    target_lat: float,
    target_lon: float,
) -> complex | None:
    lat_idx = int(np.searchsorted(lat, target_lat))
    if lat_idx <= 0:
        i0, i1, fy = 0, 0, 0.0
    elif lat_idx >= lat.size:
        i0, i1, fy = lat.size - 1, lat.size - 1, 0.0
    else:
        i0, i1 = lat_idx - 1, lat_idx
        fy = (target_lat - lat[i0]) / (lat[i1] - lat[i0])

    lon_idx = int(np.searchsorted(lon, target_lon))
    if lon_idx <= 0:
        j0, j1, fx = 0, 0, 0.0
    elif lon_idx >= lon.size:
        j0, j1 = lon.size - 1, 0
        lon0 = lon[j0]
        lon1 = lon[j1] + 360.0
        lon_t = target_lon if target_lon >= lon0 else target_lon + 360.0
        fx = (lon_t - lon0) / (lon1 - lon0)
    else:
        j0, j1 = lon_idx - 1, lon_idx
        lon0 = lon[j0]
        lon1 = lon[j1]
        lon_t = target_lon
        if lon1 < lon0:
            lon1 += 360.0
        if lon_t < lon0:
            lon_t += 360.0
        fx = (lon_t - lon0) / (lon1 - lon0)

    v00 = z[i0, j0]
    v01 = z[i0, j1]
    v10 = z[i1, j0]
    v11 = z[i1, j1]
    if not (np.isfinite(v00) and np.isfinite(v01) and np.isfinite(v10) and np.isfinite(v11)):
        return None
    v0 = v00 * (1.0 - fx) + v01 * fx
    v1 = v10 * (1.0 - fx) + v11 * fx
    return v0 * (1.0 - fy) + v1 * fy


def _nearest_complex(
    z: np.ndarray,
    lat: np.ndarray,
    lon: np.ndarray,
    target_lat: float,
    target_lon: float,
    max_window: int,
) -> complex | None:
    center_i = _nearest_index(lat, target_lat)
    center_j = _nearest_index(lon, target_lon)
    best_val: complex | None = None
    best_dist: float | None = None
    for size in range(1, max_window + 1, 2):
        lat_idx = _window_indices(center_i, size, lat.size, wrap=False)
        lon_idx = _window_indices(center_j, size, lon.size, wrap=True)
        if not lat_idx or not lon_idx:
            continue
        lat_vals = lat[lat_idx]
        lon_vals = _adjust_lon(lon[lon_idx], target_lon)
        for i, lat_val in enumerate(lat_vals):
            for j, lon_val in enumerate(lon_vals):
                val = z[lat_idx[i], lon_idx[j]]
                if not np.isfinite(val):
                    continue
                dist = (lat_val - target_lat) ** 2 + (lon_val - target_lon) ** 2
                if best_dist is None or dist < best_dist:
                    best_dist = dist
                    best_val = val
        if best_val is not None:
            return best_val
    return None


class Interpolator:
    def __init__(self, interp_window: int, max_window: int, fallback_methods: tuple[str, ...]) -> None:
        self.interp_window = interp_window
        self.max_window = max_window
        self.fallback_methods = fallback_methods

    @staticmethod
    def normalize_lon(lon: float) -> float:
        return lon % 360.0

    def interpolate(self, grid: ConstituentGrid, lat: float, lon: float) -> InterpolationResult:
        warnings: list[str] = []
        lon = self.normalize_lon(lon)
        center_i = _nearest_index(grid.lat, lat)
        center_j = _nearest_index(grid.lon, lon)

        if "quadratic" in self.fallback_methods:
            for size in range(self.interp_window, self.max_window + 1, 2):
                lat_idx = _window_indices(center_i, size, grid.lat.size, wrap=False)
                lon_idx = _window_indices(center_j, size, grid.lon.size, wrap=True)
                if not lat_idx or not lon_idx:
                    continue
                sub = grid.z[np.ix_(lat_idx, lon_idx)]
                lat_vals = grid.lat[lat_idx]
                lon_vals = grid.lon[lon_idx]
                val = _quadratic_fit_complex(sub, lat_vals, lon_vals, lat, lon)
                if val is not None and np.isfinite(val):
                    if size != self.interp_window:
                        warnings.append(f"interpolation_expanded_window:{self.interp_window}->{size}")
                    return InterpolationResult(value=val, method="quadratic", warnings=warnings)

        if "bilinear" in self.fallback_methods:
            val = _bilinear_complex(grid.z, grid.lat, grid.lon, lat, lon)
            if val is not None and np.isfinite(val):
                warnings.append("interpolation_fallback:bilinear")
                return InterpolationResult(value=val, method="bilinear", warnings=warnings)

        if "nearest" in self.fallback_methods:
            val = _nearest_complex(grid.z, grid.lat, grid.lon, lat, lon, self.max_window)
            if val is not None and np.isfinite(val):
                warnings.append("interpolation_fallback:nearest")
                return InterpolationResult(value=val, method="nearest", warnings=warnings)

        warnings.append("interpolation_failed")
        return InterpolationResult(value=None, method="failed", warnings=warnings)
