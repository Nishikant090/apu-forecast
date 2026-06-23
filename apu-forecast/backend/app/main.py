"""
main.py — APU Demand Forecasting API
=====================================
FastAPI backend serving three endpoints:
  GET /api/forecast  — 24-hour load forecast (96 x 10-min blocks, all feeders)
  GET /api/weather   — weather for the forecast window (Open-Meteo / synthetic fallback)
  GET /api/holidays  — localized Dhanbad/Jharkhand holiday calendar

Run locally:
  uvicorn main:app --reload --port 8000

Design notes:
 - The forecast is CPU-bound (LightGBM inference). It runs in a ThreadPoolExecutor
   so it never blocks uvicorn's event loop, keeping weather/holiday endpoints
   responsive while the forecast computes.
 - A simple in-process dict cache stores the result after the first computation;
   subsequent calls return it instantly. A production system would invalidate this
   on new meter readings arriving; for a prototype the data is static.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pandas as pd
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from data_state import get_forecast_origin_state, FEEDERS
from forecasting import (generate_forecast, load_holiday_calendar, load_models,
                          METADATA, MAX_HORIZON, DHANBAD_LAT, DHANBAD_LON)
from fetch_weather import get_weather

app = FastAPI(title="APU Demand Forecasting API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
)

_executor = ThreadPoolExecutor(max_workers=2)
_forecast_cache: dict = {}


# ── startup: pre-load models into memory (fast; no inference yet) ─────────────
@app.on_event("startup")
async def startup():
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(_executor, load_models)
    print("[startup] Models loaded into memory.")


# ── forecast computation (CPU-bound, runs in thread pool) ─────────────────────
def _build_forecast_payload() -> dict:
    if _forecast_cache:
        return _forecast_cache

    state = get_forecast_origin_state()
    df = generate_forecast(
        origin_dt=state["origin_dt"],
        recent_loads=state["recent_loads"],
        weather_now=state["weather_now"],
        same_time_yesterday_by_feeder=state["same_time_yesterday_by_feeder"],
        horizons=96,
    )

    pivot = df.pivot(index="datetime", columns="feeder",
                     values="predicted_load_kw").reset_index()
    pivot["datetime"] = pivot["datetime"].dt.strftime("%Y-%m-%dT%H:%M:%S")

    total = df.groupby("datetime")["predicted_load_kw"].sum().reset_index()

    payload = {
        "origin_datetime": state["origin_dt"].strftime("%Y-%m-%dT%H:%M:%S"),
        "horizons": 96,
        "block_minutes": 10,
        "feeders": FEEDERS,
        "forecast": pivot.to_dict(orient="records"),
        "total_predicted_load_kw": [
            {"datetime": r["datetime"].strftime("%Y-%m-%dT%H:%M:%S"),
             "total_load_kw": round(r["predicted_load_kw"], 1)}
            for _, r in total.iterrows()
        ],
    }
    _forecast_cache.update(payload)
    return payload


# ── endpoints ──────────────────────────────────────────────────────────────────
@app.get("/")
async def root():
    return {"service": "APU Demand Forecasting API", "status": "ok",
            "feeders": FEEDERS,
            "endpoints": ["/api/forecast", "/api/weather", "/api/holidays", "/api/metadata"]}


@app.get("/api/forecast")
async def get_forecast():
    """24-hour-ahead forecast for all feeders. Runs in thread pool; non-blocking."""
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(_executor, _build_forecast_payload)
    return result


@app.get("/api/weather")
async def get_weather_endpoint(days: int = 2):
    """Weather for the forecast window. Tries Open-Meteo live; falls back to synthetic."""
    days  = max(1, min(days, 7))
    today = pd.Timestamp.now().normalize()
    start = today.strftime("%Y-%m-%d")
    end   = (today + timedelta(days=days)).strftime("%Y-%m-%d")

    weather_df, source = get_weather(start, end, historical=False,
                                      synthetic_fallback=False, return_source=True)
    weather_df = weather_df.copy()
    weather_df["datetime"] = weather_df["datetime"].dt.strftime("%Y-%m-%dT%H:%M:%S")

    return {
        "location": {"name": "Dhanbad, Jharkhand, India",
                     "lat": DHANBAD_LAT, "lon": DHANBAD_LON},
        "source":   source,
        "weather":  weather_df.to_dict(orient="records"),
    }


@app.get("/api/holidays")
async def get_holidays_endpoint():
    """Full sourced Dhanbad/Jharkhand localized holiday calendar."""
    df = load_holiday_calendar().copy()
    df["date"] = df["date"].dt.strftime("%Y-%m-%d")
    return {"holidays": df.to_dict(orient="records")}


@app.get("/api/metadata")
async def get_metadata():
    return METADATA
