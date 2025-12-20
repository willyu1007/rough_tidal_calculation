from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import math
import os


DEFAULT_PRIMARY_CONSTITUENTS = (
    "M2",
    "S2",
    "K1",
    "O1",
    "N2",
    "K2",
    "P1",
    "Q1",
)

# Speeds in degrees per hour.
DEFAULT_SPEEDS_DEG_PER_HOUR = {
    "2N2": 27.8953548,
    "J1": 15.5854433,
    "K1": 15.0410686,
    "K2": 30.0821373,
    "M2": 28.9841042,
    "M4": 57.9682084,
    "MF": 1.0980331,
    "MM": 0.5443747,
    "N2": 28.4397295,
    "O1": 13.9430356,
    "P1": 14.9589314,
    "Q1": 13.3986609,
    "S1": 15.0,
    "S2": 30.0,
    "SA": 0.0410686,
    "SSA": 0.0821373,
    "T2": 29.9589333,
}


def _deg_per_hour_to_rad_per_sec(value: float) -> float:
    return value * math.pi / 180.0 / 3600.0


def default_frequencies_rad_per_sec() -> dict[str, float]:
    return {k: _deg_per_hour_to_rad_per_sec(v) for k, v in DEFAULT_SPEEDS_DEG_PER_HOUR.items()}


def _default_data_root() -> Path:
    return Path(__file__).resolve().parents[2] / "data"


@dataclass(frozen=True)
class Settings:
    data_root: Path = field(default_factory=_default_data_root)
    ocean_dir: Path | None = None
    load_dir: Path | None = None
    phase_unit: str = "degrees"
    phase_sign: int = 1
    interp_window: int = 4
    max_window: int = 8
    fallback_methods: tuple[str, ...] = ("quadratic", "bilinear", "nearest")
    epoch_utc: str = "2000-01-01T00:00:00Z"
    primary_constituents: tuple[str, ...] = DEFAULT_PRIMARY_CONSTITUENTS
    frequencies_rad_per_sec: dict[str, float] = field(default_factory=default_frequencies_rad_per_sec)

    @classmethod
    def from_env(cls) -> "Settings":
        data_root = Path(os.getenv("DATA_ROOT", str(_default_data_root())))
        ocean_dir = os.getenv("OCEAN_DIR")
        load_dir = os.getenv("LOAD_DIR")
        phase_unit = os.getenv("PHASE_UNIT", "degrees")
        phase_sign = int(os.getenv("PHASE_SIGN", "1"))
        interp_window = int(os.getenv("INTERP_WINDOW", "4"))
        max_window = int(os.getenv("MAX_WINDOW", "8"))
        epoch_utc = os.getenv("EPOCH_UTC", "2000-01-01T00:00:00Z")
        return cls(
            data_root=data_root,
            ocean_dir=Path(ocean_dir) if ocean_dir else None,
            load_dir=Path(load_dir) if load_dir else None,
            phase_unit=phase_unit,
            phase_sign=phase_sign,
            interp_window=interp_window,
            max_window=max_window,
            epoch_utc=epoch_utc,
        )

