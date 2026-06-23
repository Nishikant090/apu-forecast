"""
forecasting.py
--------------
Core forecasting inference engine for the APU demand forecasting API.

Reconstructs at inference time the exact feature schema the saved
LightGBM models were trained on (see notebook Sections 6-8).

Performance note: _HOLIDAY_LOOKUP is built once at import from the CSV
into a plain Python dict keyed by (month, day). This gives O(1) per
block vs the original O(n * 288) per-request pandas rebuild.
"""

import json
import joblib
import numpy as np
import pandas as pd
from pathlib import Path
from datetime import timedelta

BASE_DIR   = Path(__file__).parent
MODELS_DIR = BASE_DIR / "models"
DATA_DIR   = BASE_DIR / "data"

DHANBAD_LAT = 23.7957
DHANBAD_LON  = 86.4304

with open(MODELS_DIR / "model_metadata.json") as f:
    METADATA = json.load(f)

FEEDERS        = METADATA["feeders"]
MAX_HORIZON    = METADATA["max_horizon"]

_MODEL_CACHE: dict = {}

# ── Holiday lookup ────────────────────────────────────────────────────────────
def _build_holiday_lookup() -> dict:
    """
    Build a (month, day) -> flags dict once at module import.
    Matching on (month, day) rather than full date lets the 2017-trained
    holiday calendar apply to the live forecast window (e.g. 2026) for
    recurring fixed-date observances. Documented prototype simplification.
    """
    df = pd.read_csv(DATA_DIR / "jharkhand_dhanbad_holidays_2017.csv",
                     parse_dates=["date"])
    lookup: dict = {}
    for _, row in df.iterrows():
        key = (row["date"].month, row["date"].day)
        if key not in lookup:
            lookup[key] = {"is_holiday": True, "is_jharkhand_local": False, "names": []}
        lookup[key]["names"].append(row["holiday_name"])
        if row["category"] == "jharkhand_local":
            lookup[key]["is_jharkhand_local"] = True
    return lookup


_HOLIDAY_LOOKUP: dict = _build_holiday_lookup()


def _is_holiday(d: pd.Timestamp) -> dict:
    return _HOLIDAY_LOOKUP.get(
        (d.month, d.day),
        {"is_holiday": False, "is_jharkhand_local": False, "names": []}
    )


# ── Model cache ───────────────────────────────────────────────────────────────
def load_models() -> dict:
    if not _MODEL_CACHE:
        for feeder in FEEDERS:
            _MODEL_CACHE[feeder] = joblib.load(
                MODELS_DIR / f"lgbm_{feeder}.pkl")
    return _MODEL_CACHE


def load_holiday_calendar() -> pd.DataFrame:
    return pd.read_csv(DATA_DIR / "jharkhand_dhanbad_holidays_2017.csv",
                       parse_dates=["date"])


# ── Feature helpers ───────────────────────────────────────────────────────────
def _cyc(value, period):
    return (np.sin(2 * np.pi * value / period),
            np.cos(2 * np.pi * value / period))


def _origin_features(origin_dt: pd.Timestamp, weather: dict) -> dict:
    block  = origin_dt.hour * 6 + origin_dt.minute // 10
    dow    = origin_dt.dayofweek
    doy    = origin_dt.dayofyear
    b_sin, b_cos     = _cyc(block, 144)
    dow_sin, dow_cos = _cyc(dow, 7)
    doy_sin, doy_cos = _cyc(doy, 365.25)
    h = _is_holiday(origin_dt)
    return {
        "block_of_day_sin":           b_sin,
        "block_of_day_cos":           b_cos,
        "day_of_week_num_sin":        dow_sin,
        "day_of_week_num_cos":        dow_cos,
        "day_of_year_sin":            doy_sin,
        "day_of_year_cos":            doy_cos,
        "is_weekend":                 int(dow in (5, 6)),
        "is_holiday":                 int(h["is_holiday"]),
        "is_jharkhand_local_holiday": int(h["is_jharkhand_local"]),
        "is_midnight_transition":     int(origin_dt.hour == 0 and origin_dt.minute == 0),
        "Temperature":                weather["temperature"],
        "Humidity":                   weather["humidity"],
        "WindSpeed":                  weather["wind_speed"],
    }


def _target_features(target_dt: pd.Timestamp, horizon: int,
                      same_time_yesterday: float) -> dict:
    block       = target_dt.hour * 6 + target_dt.minute // 10
    b_sin, b_cos = _cyc(block, 144)
    dow         = target_dt.dayofweek
    h           = _is_holiday(target_dt)
    return {
        "target_block_of_day_sin":           b_sin,
        "target_block_of_day_cos":           b_cos,
        "target_is_holiday":                 int(h["is_holiday"]),
        "target_is_jharkhand_local_holiday": int(h["is_jharkhand_local"]),
        "target_is_weekend":                 int(dow in (5, 6)),
        "horizon":                           horizon,
        "same_time_yesterday":               same_time_yesterday,
    }


# ── Public forecast function ──────────────────────────────────────────────────
def generate_forecast(origin_dt: pd.Timestamp,
                      recent_loads: dict,
                      weather_now: dict,
                      same_time_yesterday_by_feeder: dict,
                      horizons: int = 96) -> pd.DataFrame:
    models     = load_models()
    origin_row = _origin_features(origin_dt, weather_now)
    records    = []

    for feeder in FEEDERS:
        artifact  = models[feeder]
        model     = artifact["model"]
        feat_cols = artifact["features"]

        lag_block = {
            f"{feeder}_origin_lag_1":       recent_loads[feeder]["lag_1"],
            f"{feeder}_origin_lag_6":       recent_loads[feeder]["lag_6"],
            f"{feeder}_origin_lag_144":     recent_loads[feeder]["lag_144"],
            f"{feeder}_origin_roll_mean_6": recent_loads[feeder]["roll_mean_6"],
        }

        rows = []
        for step in range(1, horizons + 1):
            tdt = origin_dt + timedelta(minutes=10 * step)
            sty = same_time_yesterday_by_feeder[feeder].get(
                step, recent_loads[feeder]["lag_144"])
            rows.append((tdt, {**origin_row, **lag_block,
                                **_target_features(tdt, step, sty)}))

        X     = pd.DataFrame([r[1] for r in rows])[feat_cols]
        preds = model.predict(X)

        for (tdt, _), pred in zip(rows, preds):
            records.append({
                "datetime":          tdt,
                "feeder":            feeder,
                "horizon_steps":     (tdt - origin_dt).seconds // 600
                                     + (tdt - origin_dt).days * 144,
                "predicted_load_kw": max(0.0, float(pred)),
            })

    return pd.DataFrame(records)
