"""
data_state.py
--------------
Loads the historical load data once at API startup and provides the
"current state" needed as a forecast origin.

IMPORTANT — PROTOTYPE SIMPLIFICATION (documented honestly):
This is a proof-of-concept without a live SCADA/meter feed into APU's
systems. To still produce a genuinely working, demonstrable 24-hour-ahead
forecast, we use the **last available timestamp in the historical training
data** (2017-12-30 23:50) as a stand-in "now" / forecast origin, and the
real recorded load at that point as the most recent known reading. The
calendar-based features (holiday/weekend flags, etc.) for the *forecast
target* blocks are then computed relative to that origin, exactly as they
would be at real serving time.

A production deployment would replace `get_forecast_origin_state()` with a
live read from APU's meter/SCADA database (e.g. "give me the most recent
10-minute reading right now"), and the rest of the pipeline (forecasting.py)
would work unchanged, since it only depends on having that small state dict
-- it doesn't care where it came from.
"""

import pandas as pd
from pathlib import Path
from functools import lru_cache

BASE_DIR = Path(__file__).parent
DATA_PATH = BASE_DIR / "data" / "Utility_consumption.csv"

FEEDERS = ["F1_132KV_PowerConsumption", "F2_132KV_PowerConsumption", "F3_132KV_PowerConsumption"]


def _parse_datetime(s):
    if "-" in s:
        return pd.to_datetime(s, format="%d-%m-%Y %H:%M")
    else:
        return pd.to_datetime(s, format="%m/%d/%Y %H:%M")


@lru_cache(maxsize=1)
def load_historical_data() -> pd.DataFrame:
    df = pd.read_csv(DATA_PATH)
    df["Datetime"] = df["Datetime"].apply(_parse_datetime)
    df = df.sort_values("Datetime").reset_index(drop=True)
    return df


def get_forecast_origin_state():
    """
    Returns everything needed to call forecasting.generate_forecast():
      - origin_dt: the forecast origin timestamp
      - recent_loads: per-feeder dict of lag_1 / lag_6 / lag_144 / roll_mean_6
      - weather_now: dict with temperature / humidity / wind_speed at origin
      - same_time_yesterday_by_feeder: per-feeder dict {horizon_step: value}
        giving the load 24h before each of the next 96 target blocks
        (this is "yesterday" relative to the ORIGIN, shifted by each horizon)
    """
    df = load_historical_data()
    origin_idx = len(df) - 1
    origin_dt = df.loc[origin_idx, "Datetime"]

    recent_loads = {}
    for feeder in FEEDERS:
        recent_loads[feeder] = {
            "lag_1": float(df.loc[origin_idx, feeder]),
            "lag_6": float(df.loc[max(0, origin_idx - 5), feeder]),
            "lag_144": float(df.loc[max(0, origin_idx - 143), feeder]),
            "roll_mean_6": float(df.loc[max(0, origin_idx - 5):origin_idx, feeder].mean()),
        }

    weather_now = {
        "temperature": float(df.loc[origin_idx, "Temperature"]),
        "humidity": float(df.loc[origin_idx, "Humidity"]),
        "wind_speed": float(df.loc[origin_idx, "WindSpeed"]),
    }

    # same_time_yesterday relative to each of the next 96 target blocks:
    # target block at horizon step h is (origin + h*10min); "yesterday" for
    # that block is (origin + h*10min - 24h) = (origin_idx + h - 144) in row terms.
    same_time_yesterday_by_feeder = {feeder: {} for feeder in FEEDERS}
    for feeder in FEEDERS:
        for h in range(1, 97):
            idx = origin_idx + h - 144
            if 0 <= idx < len(df):
                same_time_yesterday_by_feeder[feeder][h] = float(df.loc[idx, feeder])
            else:
                same_time_yesterday_by_feeder[feeder][h] = recent_loads[feeder]["lag_144"]

    return {
        "origin_dt": origin_dt,
        "recent_loads": recent_loads,
        "weather_now": weather_now,
        "same_time_yesterday_by_feeder": same_time_yesterday_by_feeder,
    }
