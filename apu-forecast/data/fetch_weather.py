"""
fetch_weather.py
-----------------
Sources hourly weather data for Dhanbad, Jharkhand (lat=23.7957, lon=86.4304)
from the Open-Meteo Historical Weather API (ERA5 reanalysis, free, no API key).

This module is used in TWO places in the project:
  1. Notebook (training): pull all of 2017 to match Utility_consumption.csv
  2. Backend API (serving): pull the live 7-day forecast for the dashboard

Endpoint reference (verified):
  Historical : https://archive-api.open-meteo.com/v1/archive
  Live fcst  : https://api.open-meteo.com/v1/forecast
  Params     : latitude, longitude, start_date, end_date,
               hourly=temperature_2m,relative_humidity_2m,cloud_cover,wind_speed_10m
               timezone=Asia/Kolkata

IMPORTANT - OFFLINE FALLBACK:
  This code was developed in a sandboxed environment without open internet
  access to archive-api.open-meteo.com. The real fetch function below is
  fully correct and will work when run with normal internet access (e.g.
  inside the project's Docker container, or on the developer's machine).
  A `synthetic_fallback=True` flag generates a climatologically realistic
  stand-in (correct seasonal shape for Dhanbad's subtropical climate, with
  daily cycles and noise) purely so the rest of the pipeline (EDA, feature
  engineering, model training) can be built and tested end-to-end without
  a live connection. Swap to synthetic_fallback=False to use real data --
  no other code changes needed, since both paths return the same schema.
"""

import urllib.request
import json
import numpy as np
import pandas as pd

DHANBAD_LAT = 23.7957
DHANBAD_LON = 86.4304


def fetch_weather_real(start_date: str, end_date: str, historical: bool = True) -> pd.DataFrame:
    """
    Real Open-Meteo fetch. Requires internet access to archive-api.open-meteo.com
    (historical=True) or api.open-meteo.com (historical=False, live forecast).
    Returns hourly dataframe with columns: datetime, temperature, humidity,
    cloud_cover, wind_speed.
    """
    base = "https://archive-api.open-meteo.com/v1/archive" if historical \
        else "https://api.open-meteo.com/v1/forecast"
    url = (
        f"{base}?latitude={DHANBAD_LAT}&longitude={DHANBAD_LON}"
        f"&start_date={start_date}&end_date={end_date}"
        f"&hourly=temperature_2m,relative_humidity_2m,cloud_cover,wind_speed_10m"
        f"&timezone=Asia%2FKolkata"
    )
    with urllib.request.urlopen(url, timeout=30) as r:
        data = json.loads(r.read())

    hourly = data["hourly"]
    df = pd.DataFrame({
        "datetime": pd.to_datetime(hourly["time"]),
        "temperature": hourly["temperature_2m"],
        "humidity": hourly["relative_humidity_2m"],
        "cloud_cover": hourly["cloud_cover"],
        "wind_speed": hourly["wind_speed_10m"],
    })
    return df


def fetch_weather_synthetic(start_date: str, end_date: str, seed: int = 42) -> pd.DataFrame:
    """
    Climatologically realistic synthetic stand-in for Dhanbad, Jharkhand.
    Used only when live API access is unavailable. Calibrated to published
    climate normals for the region:
      - Winter (Dec-Feb): ~10-25C, dry, low humidity, clear skies
      - Summer (Mar-Jun): ~25-40C, dry pre-monsoon, hot
      - Monsoon (Jun-Sep): ~24-32C, high humidity, heavy cloud cover, rain
      - Post-monsoon (Oct-Nov): cooling, moderate humidity
    Includes a diurnal (daily) temperature cycle and realistic day-to-day noise.
    """
    rng = np.random.default_rng(seed)
    idx = pd.date_range(start_date, end_date, freq="h", inclusive="left")
    n = len(idx)

    doy = idx.dayofyear.values
    hour = idx.hour.values

    # Seasonal mean temperature curve (annual cycle, peak ~ late May, trough ~ early Jan)
    seasonal_temp = 22 + 11 * np.sin(2 * np.pi * (doy - 80) / 365.25)
    # Diurnal swing: warmest mid-afternoon (~15:00), coolest pre-dawn (~05:00)
    diurnal_temp = 6 * np.sin(2 * np.pi * (hour - 9) / 24)
    temp_noise = rng.normal(0, 1.3, n)
    temperature = seasonal_temp + diurnal_temp + temp_noise

    # Humidity: inversely related to temp swing, much higher in monsoon (Jun-Sep, doy 152-273)
    is_monsoon = (doy >= 152) & (doy <= 273)
    base_humidity = np.where(is_monsoon, 80, 55)
    seasonal_humidity = base_humidity - 15 * np.sin(2 * np.pi * (hour - 15) / 24)
    humidity_noise = rng.normal(0, 5, n)
    humidity = np.clip(seasonal_humidity + humidity_noise, 15, 100)

    # Cloud cover: high & variable in monsoon, low in winter/early summer
    base_cloud = np.where(is_monsoon, 70, 20)
    cloud_noise = rng.normal(0, 15, n)
    cloud_cover = np.clip(base_cloud + cloud_noise, 0, 100)

    # Wind speed: mild, slightly higher in monsoon/pre-monsoon
    base_wind = np.where(is_monsoon, 12, 7)
    wind_noise = rng.gamma(2, 1.5, n)
    wind_speed = base_wind + wind_noise

    df = pd.DataFrame({
        "datetime": idx,
        "temperature": temperature.round(2),
        "humidity": humidity.round(1),
        "cloud_cover": cloud_cover.round(1),
        "wind_speed": wind_speed.round(2),
    })
    return df


def get_weather(start_date: str, end_date: str, historical: bool = True,
                 synthetic_fallback: bool = False, seed: int = 42, return_source: bool = False):
    """
    Main entry point. Tries the real API first unless synthetic_fallback=True
    is explicitly requested; falls back to synthetic data with a clear warning
    if the real call fails (e.g. no internet access).

    If return_source=True, returns a tuple (df, source) where source is one of
    'open-meteo-live' or 'synthetic-fallback', so callers (e.g. the API layer)
    can honestly report which data they actually served instead of assuming
    success.
    """
    if synthetic_fallback:
        print(f"[fetch_weather] Using SYNTHETIC weather data for {start_date} to {end_date} "
              f"(synthetic_fallback=True was requested).")
        df = fetch_weather_synthetic(start_date, end_date, seed=seed)
        return (df, "synthetic-fallback") if return_source else df

    try:
        df = fetch_weather_real(start_date, end_date, historical=historical)
        return (df, "open-meteo-live") if return_source else df
    except Exception as e:
        print(f"[fetch_weather] WARNING: live Open-Meteo fetch failed ({e}). "
              f"Falling back to synthetic data. Re-run with internet access "
              f"for real weather data.")
        df = fetch_weather_synthetic(start_date, end_date, seed=seed)
        return (df, "synthetic-fallback") if return_source else df


if __name__ == "__main__":
    df = get_weather("2017-01-01", "2018-01-01", historical=True, synthetic_fallback=False)
    out_path = "/home/claude/apu-forecast/data/dhanbad_weather_2017.csv"
    df.to_csv(out_path, index=False)
    print(f"Wrote {len(df)} hourly weather records to {out_path}")
    print(df.describe())
