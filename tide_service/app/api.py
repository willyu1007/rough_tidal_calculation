from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from typing import Iterable
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from .config import Settings
from .data.loader import DataLoader
from .engine import TideEngine, parse_time
from .interpolate import Interpolator


def _utc_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class QueryResponse(BaseModel):
    lat: float
    lon: float
    time_utc: str
    height_m: float | None
    components_used: list[str]
    method: dict
    warnings: list[str]


class Point(BaseModel):
    lat: float = Field(..., ge=-90.0, le=90.0)
    lon: float = Field(..., ge=-180.0, le=360.0)


class BatchQueryRequest(BaseModel):
    points: list[Point] = Field(default_factory=list)
    time: str | None = None
    times: list[str] | None = None
    mode: str | None = "default"
    constituents: list[str] | None = None

class ConfigRequest(BaseModel):
    data_root: str

settings = Settings.from_env()
loader = DataLoader(settings)
interpolator = Interpolator(
    interp_window=settings.interp_window,
    max_window=settings.max_window,
    fallback_methods=settings.fallback_methods,
)
engine = TideEngine(settings=settings, loader=loader, interpolator=interpolator)

app = FastAPI(title="Tide Service", version="0.1.0")


def _parse_constituents(value: str | None) -> Iterable[str] | None:
    if not value:
        return None
    return [item.strip().upper() for item in value.split(",") if item.strip()]


def _build_response(lat: float, lon: float, dt: datetime, result) -> QueryResponse:
    method_set = sorted(set(result.methods_used))
    if not method_set:
        spatial_method = "unknown"
    elif len(method_set) == 1:
        spatial_method = method_set[0]
    else:
        spatial_method = "mixed"
    return QueryResponse(
        lat=lat,
        lon=lon,
        time_utc=_utc_iso(dt),
        height_m=result.height_m,
        components_used=result.components_used,
        method={
            "spatial": spatial_method,
            "spatial_methods": method_set,
            "time": "harmonic_sum_fixed_freq",
            "epoch": settings.epoch_utc,
        },
        warnings=result.warnings,
    )


@app.get("/query", response_model=QueryResponse)
def query(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lon: float = Query(..., ge=-180.0, le=360.0),
    time: str = Query(...),
    mode: str | None = Query("default"),
    constituents: str | None = Query(None),
) -> QueryResponse:
    dt = parse_time(time)
    result = engine.compute_height(
        lat=lat,
        lon=lon,
        timestamp=_utc_iso(dt),
        mode=mode,
        constituents=_parse_constituents(constituents),
    )
    return _build_response(lat, lon, dt, result)


@app.post("/query/batch", response_model=list[QueryResponse])
def query_batch(body: BatchQueryRequest) -> list[QueryResponse]:
    if not body.points:
        raise HTTPException(status_code=400, detail="points is required")
    if body.time and body.times:
        raise HTTPException(status_code=400, detail="use either time or times")
    if body.times and len(body.points) != 1:
        raise HTTPException(status_code=400, detail="times requires exactly one point")

    results: list[QueryResponse] = []
    constituents = body.constituents
    if body.time:
        dt = parse_time(body.time)
        for point in body.points:
            result = engine.compute_height(
                lat=point.lat,
                lon=point.lon,
                timestamp=_utc_iso(dt),
                mode=body.mode,
                constituents=constituents,
            )
            results.append(_build_response(point.lat, point.lon, dt, result))
        return results

    if body.times:
        point = body.points[0]
        results = []
        series_results = engine.compute_series(
            lat=point.lat,
            lon=point.lon,
            timestamps=body.times,
            mode=body.mode,
            constituents=constituents,
        )
        for time_str, result in zip(body.times, series_results):
            dt = parse_time(time_str)
            results.append(_build_response(point.lat, point.lon, dt, result))
        return results

    raise HTTPException(status_code=400, detail="time or times is required")

@app.get("/config")
def get_config():
    return {
        "data_root": str(settings.data_root),
        "ocean_dir": str(settings.ocean_dir) if settings.ocean_dir else None,
        "load_dir": str(settings.load_dir) if settings.load_dir else None,
    }

@app.post("/config")
def update_config(body: ConfigRequest):
    global settings, loader, engine
    try:
        new_path = Path(body.data_root)
        if not new_path.exists():
            raise HTTPException(status_code=400, detail=f"Path does not exist: {body.data_root}")
        
        # Create a new Settings instance with updated data_root
        # Since Settings is frozen, we use replace() to create a new instance
        settings = replace(settings, data_root=new_path, ocean_dir=None, load_dir=None)
        
        # Re-initialize loader and engine with new settings
        loader = DataLoader(settings)
        engine = TideEngine(settings=settings, loader=loader, interpolator=interpolator)
        
        return {"status": "updated", "data_root": str(settings.data_root)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("tide_service.app.api:app", host="0.0.0.0", port=8000, reload=False)
