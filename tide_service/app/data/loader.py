# -*- coding: utf-8 -*-
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

import numpy as np
import xarray as xr

from ..config import Settings

logger = logging.getLogger(__name__)

@dataclass
class ConstituentGrid:
    constituent: str
    tide_type: str  # "ocean" 或 "load"
    lat: np.ndarray  # 1D array
    lon: np.ndarray  # 1D array
    z: np.ndarray    # 2D complex array (lat, lon)
    file_path: Path

class DataLoader:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._cache: Dict[str, ConstituentGrid] = {}

    def available_constituents(self, tide_type: str = "ocean") -> List[str]:
        """扫描目录并返回可用的分潮列表"""
        directory = self._resolve_dir(tide_type)
        if not directory or not directory.exists():
            return []
        
        constituents = set()
        for f in directory.glob("*.nc"):
            name = f.name.split("_")[0].upper()
            if name:
                constituents.add(name)
        return sorted(list(constituents))

    def load_grid(self, constituent: str, tide_type: str = "ocean") -> Optional[ConstituentGrid]:
        """加载指定分潮的网格数据，带缓存"""
        cache_key = f"{tide_type}_{constituent.upper()}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        directory = self._resolve_dir(tide_type)
        if not directory or not directory.exists():
            logger.warning(f"目录不存在: {directory}")
            return None

        # 尝试匹配文件名: {constituent}_*ocean*.nc 或 {constituent}_*load*.nc
        pattern = f"{constituent.upper()}_*{tide_type}*.nc"
        files = list(directory.glob(pattern))
        
        if not files:
            # Fallback: 遍历所有 .nc 文件并尝试从文件名解析
            for f in directory.glob("*.nc"):
                if f.name.upper().startswith(f"{constituent.upper()}_"):
                    files = [f]
                    break
        
        if not files:
            return None

        try:
            grid = self._load_from_file(files[0], constituent.upper(), tide_type)
            if grid:
                self._cache[cache_key] = grid
            return grid
        except Exception as e:
            logger.error(f"加载文件 {files[0]} 失败: {e}")
            return None

    def _resolve_dir(self, tide_type: str) -> Path:
        if tide_type == "ocean":
            return self.settings.ocean_dir or (self.settings.data_root / "ocean_tides")
        else:
            return self.settings.load_dir or (self.settings.data_root / "load_tides")

    def _load_from_file(self, file_path: Path, constituent: str, tide_type: str) -> Optional[ConstituentGrid]:
        """从 NetCDF 文件读取数据并统一格式"""
        ds = xr.open_dataset(file_path, decode_times=False)

        # 1. 寻找坐标变量
        lat_var = self._find_coord(ds, ["lat", "latitude", "LAT"])
        lon_var = self._find_coord(ds, ["lon", "longitude", "LON"])
        
        if lat_var is None or lon_var is None:
            raise ValueError(f"在 {file_path} 中找不到经纬度坐标")

        lat = ds[lat_var].values.astype(np.float64)
        lon = ds[lon_var].values.astype(np.float64)

        # 2. 经度归一化到 [0, 360)
        lon = np.where(lon < 0, lon + 360, lon)
        
        # 处理 0 和 360 重复的情况 (EOT20 常见)
        # 使用 float() 确保比较的是标量值，避免 NumPy 数组歧义
        if len(lon) > 1 and np.isclose(float(lon[0]), 0.0) and np.isclose(float(lon[-1]), 360.0):
            lon = lon[:-1]
            lon_is_wrapped = True
        else:
            lon_is_wrapped = False

        # 保证升序
        lat_sort_idx = np.argsort(lat)
        lat = lat[lat_sort_idx]
        
        lon_sort_idx = np.argsort(lon)
        lon = lon[lon_sort_idx]

        # 3. 读取复数常数 Z
        z_data = self._extract_complex_z(ds, constituent, file_path)
        
        # 4. 调整形状对齐 (lat, lon)
        # 获取原始 z 数据的维度名顺序
        z_dims = ds[self._last_var_name].dims
        
        # 处理坐标翻转和 360 重复
        if lon_is_wrapped:
            # 假设维度是 (lat, lon) 或 (lon, lat)
            lon_dim_idx = z_dims.index(lon_var)
            slices = [slice(None)] * len(z_dims)
            slices[lon_dim_idx] = slice(0, -1)
            z_data = z_data[tuple(slices)]

        # 重新排序 z 数据以匹配排好序的 lat/lon
        # 这里简化处理：假设 z 的维度只有 lat 和 lon
        if z_dims[0] == lat_var:
            z_data = z_data[lat_sort_idx, :][:, lon_sort_idx]
        else:
            z_data = z_data[lon_sort_idx, :][:, lat_sort_idx].T

        # 5. 清理非有限值
        z_data = np.where(np.isfinite(z_data), z_data, np.nan + 0j)

        return ConstituentGrid(
            constituent=constituent,
            tide_type=tide_type,
            lat=lat,
            lon=lon,
            z=z_data,
            file_path=file_path
        )

    def _find_coord(self, ds: xr.Dataset, candidates: List[str]) -> Optional[str]:
        for c in candidates:
            if c in ds.coords or c in ds.data_vars:
                return c
        return None

    def _extract_complex_z(self, ds: xr.Dataset, constituent: str, file_path: Path) -> np.ndarray:
        """从 Dataset 中提取复数潮汐常数 Z = real + i*imag 或 A*exp(i*phi)"""
        # 优先寻找 real/imag
        real_var = self._find_var(ds, ["real", "re", f"{constituent}_real"])
        imag_var = self._find_var(ds, ["imag", "im", f"{constituent}_imag"])

        if real_var and imag_var:
            self._last_var_name = real_var
            re = ds[real_var].values
            im = ds[imag_var].values
            
            # 单位转换 (cm -> m)
            unit = ds[real_var].attrs.get("units", "").lower()
            if unit in ["cm", "centimeters", "centimetre"]:
                re /= 100.0
                im /= 100.0
            
            return (re + 1j * im).astype(np.complex128)

        # 其次寻找 amplitude/phase
        amp_var = self._find_var(ds, ["amplitude", "amp", f"{constituent}_amp", "h", "z_amp"])
        pha_var = self._find_var(ds, ["phase", "pha", f"{constituent}_pha", "g", "z_pha"])

        if amp_var and pha_var:
            self._last_var_name = amp_var
            amp = ds[amp_var].values
            pha = ds[pha_var].values

            # 单位转换 (cm -> m)
            unit = ds[amp_var].attrs.get("units", "").lower()
            if unit in ["cm", "centimeters", "centimetre"]:
                amp /= 100.0

            # 相位转换 (deg -> rad)
            pha_unit = ds[pha_var].attrs.get("units", self.settings.phase_unit).lower()
            if "deg" in pha_unit:
                pha_rad = np.radians(pha)
            else:
                pha_rad = pha

            # 应用相位符号
            pha_rad *= self.settings.phase_sign

            return (amp * np.exp(1j * pha_rad)).astype(np.complex128)

        raise ValueError(f"在 {file_path} 中找不到有效的潮汐分量变量 (real/imag 或 amplitude/phase)")

    def _find_var(self, ds: xr.Dataset, candidates: List[str]) -> Optional[str]:
        for v in candidates:
            if v in ds.data_vars:
                return v
        return None
