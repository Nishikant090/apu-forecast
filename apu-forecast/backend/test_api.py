"""
test_api.py
------------
Lightweight smoke test for the APU forecasting API. Not a full pytest suite
(kept dependency-light for this prototype), but exercises every endpoint and
checks basic structural/sanity invariants. Run with the server already up:

    uvicorn main:app --port 8000 &
    python3 test_api.py
"""

import sys
import requests

BASE = "http://localhost:8000"


def check(label, condition):
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {label}")
    return condition


def main():
    all_ok = True

    r = requests.get(f"{BASE}/")
    all_ok &= check("GET / returns 200", r.status_code == 200)
    all_ok &= check("GET / lists feeders", len(r.json().get("feeders", [])) == 3)

    r = requests.get(f"{BASE}/api/forecast?horizons=96")
    all_ok &= check("GET /api/forecast returns 200", r.status_code == 200)
    data = r.json()
    all_ok &= check("forecast has 96 blocks", len(data["forecast"]) == 96)
    all_ok &= check("forecast includes all 3 feeders per block",
                     all(f in data["forecast"][0] for f in data["feeders"]))
    all_ok &= check("no negative predicted loads",
                     all(row[f] >= 0 for row in data["forecast"] for f in data["feeders"]))

    r = requests.get(f"{BASE}/api/weather?days=2")
    all_ok &= check("GET /api/weather returns 200", r.status_code == 200)
    wdata = r.json()
    all_ok &= check("weather has location info", "lat" in wdata["location"])
    all_ok &= check("weather source is reported", wdata["source"] in ("open-meteo-live", "synthetic-fallback"))
    all_ok &= check("weather has records", len(wdata["weather"]) > 0)
    all_ok &= check("humidity values in [0,100]",
                     all(0 <= rec["humidity"] <= 100 for rec in wdata["weather"]))

    r = requests.get(f"{BASE}/api/holidays")
    all_ok &= check("GET /api/holidays returns 200", r.status_code == 200)
    hdata = r.json()
    all_ok &= check("holidays include Jharkhand-local festivals",
                     any(h["category"] == "jharkhand_local" for h in hdata["holidays"]))

    r = requests.get(f"{BASE}/api/metadata")
    all_ok &= check("GET /api/metadata returns 200", r.status_code == 200)

    print("\n" + ("ALL CHECKS PASSED" if all_ok else "SOME CHECKS FAILED"))
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
