# APU Intelligent Power Demand Forecasting

**Proof-of-Concept for Apex Power & Utilities (APU) — Dhanbad, Jharkhand**
*Data Developer Intern Assignment — Exascale Deeptech & AI Pvt. Ltd.*

---

## Overview

An end-to-end demand forecasting system that predicts electricity load for every 10-minute block of the day (144 blocks / 24 hours) across three 132kV feeders (F1, F2, F3) in the Dhanbad, Jharkhand region. The system integrates:

- **Historical load data** from `Utility_consumption.csv` (2017, 52,416 rows at 10-min resolution)
- **Independent weather data** from [Open-Meteo](https://open-meteo.com) (ERA5 reanalysis for training; live forecast API for serving), with an automatic climatology-calibrated synthetic fallback if the API is unreachable
- **Localized holiday/observance calendar** for Dhanbad/Jharkhand (including Sarhul, Karam Puja, Sohrai, Tusu Parab, and Hul Diwas — festivals that a generic national calendar would miss entirely)
- A **LightGBM** multi-step direct forecasting model with horizon-aware features
- A **FastAPI** backend serving forecast, weather, and holiday data
- A **Grid Forecast Console** dashboard (single-page HTML/JS) styled as a utility control-room interface

---

## Project Structure

```
apu-forecast/
├── notebook/
│   ├── demand_forecasting.ipynb          # Main EDA + modeling notebook (source)
│   ├── demand_forecasting_executed.ipynb # Executed version with all outputs
│   ├── demand_forecasting.html           # HTML export (outputs only, easy to view)
│   ├── demand_forecasting_with_code.html # HTML export (code + outputs)
│   └── outputs/                          # EDA plot images
│
├── data/
│   ├── Utility_consumption.csv           # Provided historical load data
│   ├── jharkhand_dhanbad_holidays_2017.csv # Sourced localized holiday calendar
│   ├── dhanbad_weather_2017.csv          # Cached weather data for 2017
│   ├── build_holiday_calendar.py         # Holiday calendar builder (documented sourcing)
│   └── fetch_weather.py                  # Open-Meteo fetch module + synthetic fallback
│
├── models/
│   ├── lgbm_F1_132KV_PowerConsumption.pkl
│   ├── lgbm_F2_132KV_PowerConsumption.pkl
│   ├── lgbm_F3_132KV_PowerConsumption.pkl
│   └── model_metadata.json               # Feature schemas + evaluation metrics
│
├── backend/
│   ├── app/
│   │   ├── main.py                       # FastAPI app
│   │   ├── forecasting.py                # Inference engine (replicates training features)
│   │   ├── data_state.py                 # Historical data loader + origin-state builder
│   │   ├── fetch_weather.py              # Weather module (copy, self-contained)
│   │   ├── models/                       # Model artifacts (copied from ../models/)
│   │   └── data/                         # Holiday CSV + historical load CSV
│   ├── requirements.txt
│   ├── Dockerfile
│   └── test_api.py                       # Smoke test suite for all endpoints
│
├── frontend/
│   ├── index.html                        # Dashboard (single HTML file)
│   ├── app.js                            # Dashboard JS (Chart.js, no build step)
│   └── Dockerfile
│
└── docker-compose.yml
```

---

## Quick Start — Docker (Recommended)

### Prerequisites
- Docker ≥ 20.10
- Docker Compose ≥ 2.0

```bash
git clone <your-repo-url>
cd apu-forecast

# Build and start both services
docker compose up --build
```

- **Dashboard**: http://localhost:3000
- **API**: http://localhost:8000
- **API docs (Swagger)**: http://localhost:8000/docs

To stop:
```bash
docker compose down
```

---

## Quick Start — Local (Without Docker)

### 1. Backend

```bash
cd backend

# Create and activate a virtual environment (recommended)
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

pip install -r requirements.txt

cd app
uvicorn main:app --reload --port 8000
```

The API will be available at http://localhost:8000. On first request to `/api/forecast`, the server spends ~4 seconds computing the forecast (LightGBM inference); subsequent calls return the cached result in ~3ms. Weather and holiday endpoints are always fast (<100ms).

### 2. Frontend

In a separate terminal:

```bash
cd frontend
# Any static file server works:
python3 -m http.server 3000
# or: npx serve -s . -l 3000
```

Open http://localhost:3000 in your browser. The "API BASE" field at the top defaults to `http://localhost:8000` — click **Reload** if the dashboard doesn't load automatically.

### 3. Notebook

```bash
pip install jupyter pandas numpy matplotlib seaborn scikit-learn lightgbm

cd notebook
jupyter notebook demand_forecasting.ipynb
```

Or open `demand_forecasting.html` directly in any browser (no Jupyter needed) to view the outputs.

---

## API Reference

All endpoints return JSON. CORS is open (`*`) for local development.

| Endpoint | Description |
|---|---|
| `GET /` | Health check, lists available endpoints |
| `GET /api/forecast` | 24-hour load forecast: 96 × 10-min blocks for all 3 feeders |
| `GET /api/weather?days=N` | Hourly weather (temp, humidity, cloud cover, wind) for next N days |
| `GET /api/holidays` | Full Dhanbad/Jharkhand localized holiday calendar |
| `GET /api/metadata` | Model metadata: feeders, feature schemas, evaluation metrics |
| `GET /docs` | Auto-generated Swagger UI |

### Run API smoke tests

```bash
# With the backend running:
cd backend
python3 test_api.py
```

---

## Notebook Walkthrough (Key Findings)

### Data Quality: What "gaps, errors, and outliers" Actually Means Here

The `Utility_consumption.csv` file mixes **two distinct datetime formats** within a single column (`DD-MM-YYYY HH:MM` and `M/D/YYYY H:MM`), which naive `pd.to_datetime(..., format='mixed')` parsing would handle silently but incorrectly for ambiguous dates. We detect and fix this explicitly.

Once correctly parsed, the data is a **perfectly continuous 10-min series with zero missing timestamps** — so "gaps" aren't missing rows. The real data quality issue is **physically implausible readings**: we identified 80–96% of large (>25%) consecutive-reading jumps occur at **exactly midnight**, consistent with a SCADA/meter day-boundary rollover artifact. The remaining ~4–20% are genuine one-off anomalies (e.g. an April 20 mid-day dip) that we fix with **local, context-aware interpolation** — not global IQR, which would mistakenly flag legitimate seasonal-variation peaks as outliers.

### Why LightGBM (and Not LSTM/Transformer)?

See the notebook (Section 7) for the full justification. Short version:
- The data has a very strong, predictable daily cycle + seasonal pattern — exactly what tabular gradient boosting captures well via explicit feature engineering
- With 52k rows / 1 year of training data, a large sequence model would overfit without extensive regularization and is harder to explain to stakeholders
- LightGBM's feature importance gives interpretable output (directly EDA-verifiable: day-of-year and same-time-yesterday dominate, exactly as expected)
- The horizon-aware direct multi-step setup (one model, `horizon` as a feature, all 96 steps predicted in one batch inference call) is fast at serving time

### Holiday Data: Why "Generic" Isn't Enough

We compared the daily load shape across three groups: Jharkhand-local festival days (Sarhul, Karam, Sohrai, Tusu Parab, Hul Diwas), other national/pan-India holidays, and normal days. All three show measurably different profiles — particularly in the 10:00–17:00 window — confirming that a generic national calendar would systematically misclassify a meaningful fraction of load-anomaly days.

---

## Technical Decisions & Honest Limitations

| Decision | Rationale |
|---|---|
| Forecast origin = last row of 2017 training data | Prototype without a live SCADA feed. Documented in `data_state.py`; production deployment replaces this with a live meter read. |
| Holiday calendar matches on (month, day) not full date | The sourced calendar is for 2017; the live forecast window is 2026. Recurring fixed-date observances (e.g. Republic Day Jan 26, Hul Diwas Jun 30) still match correctly. Lunar festivals drift year-to-year and would need a per-year calendar in production. |
| Weather: synthetic fallback when API unreachable | Open-Meteo is blocked in some sandboxed environments. The fallback is clearly labelled in both the API response (`"source": "synthetic-fallback"`) and the dashboard UI. |
| No coal-sector strike dates in 2017 holiday list | Dhanbad coal-belt strikes are a real, well-documented demand driver; no specific verified 2017 date could be confirmed without risk of fabrication. Extension column `is_potential_industrial_disruption` is included and documented. |
| Forecast cache invalidation | The cache is in-process and never invalidated in this prototype. A production system would expose a `POST /api/forecast/refresh` endpoint triggered by the meter-data pipeline. |

---

## Model Evaluation Summary

From `models/model_metadata.json`:

| Feeder | Seasonal-Naive MAE | Linear Regression MAE | **LightGBM MAE** | LightGBM MAPE | R² |
|---|---|---|---|---|---|
| F1 | 1,673 kW | 1,612 kW | **1,558 kW** | 5.16% | 0.899 |
| F2 | 1,641 kW | 1,748 kW | **1,444 kW** | 6.85% | 0.889 |
| F3 | 1,684 kW | 1,673 kW | **1,421 kW** | 11.53% | 0.890 |

LightGBM beats the naive baseline on all feeders. F3's higher MAPE reflects its larger seasonal swing (load nearly doubles from winter to monsoon) — a known data characteristic, not a modeling failure.

---

## Technology Stack

| Layer | Technology | Why |
|---|---|---|
| Modeling | LightGBM + scikit-learn | Fast training + inference, interpretable, well-suited for tabular time-series with explicit features |
| EDA & training | Jupyter + pandas + matplotlib/seaborn | Standard, reproducible notebook workflow |
| Backend | FastAPI + uvicorn | Async-first, auto Swagger docs, easy typing |
| Inference threading | Python ThreadPoolExecutor | Keeps CPU-bound LightGBM inference off the async event loop |
| Frontend | Vanilla HTML + Chart.js | Zero build step, one file, works anywhere — appropriate for a prototype dashboard |
| Containerization | Docker + Docker Compose | Single `docker compose up --build` to run everything |
| Weather API | Open-Meteo (ERA5 archive + live forecast) | Free, no API key, global coverage, hourly resolution |

---

## Reproducing Model Training

1. Open `notebook/demand_forecasting.ipynb` in Jupyter
2. Ensure `data/Utility_consumption.csv` is present (included in this repo)
3. Run all cells — the notebook fetches weather from Open-Meteo (or falls back to synthetic), builds the holiday calendar, trains all three models, and saves artifacts to `models/`
4. Copy the updated `.pkl` files and `model_metadata.json` to `backend/app/models/` before rebuilding Docker

---

*Built for the Exascale Deeptech & AI Data Developer Intern hiring assignment.*
