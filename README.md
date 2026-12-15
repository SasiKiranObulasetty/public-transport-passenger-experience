# Public Transport Passenger Experience Platform

A full-stack **Product Management, Product Analytics & Business Intelligence** platform solving commuter uncertainty around real-time arrival delays, vehicle crowding, and direct-vs-transfer route trade-offs.

---

## Overview & Problem Statement

Public transit commuters routinely struggle with three interconnected blind spots:
1. **Unreliable Static ETAs**: Timetable schedules ignore live corridor congestion, bus bunching, and headway drift.
2. **Opaque Vehicle Crowding**: Riders cannot see load levels before boarding, leading to unexpected crush crowding or denied boardings.
3. **Transfer Blindness**: Commuters default to familiar direct routes even when a delayed or packed bus is outperformed by a faster or less crowded 1-transfer metro itinerary.

**MetroPulse (Public Transport Passenger Experience Platform)** bridges commuter decision-making and transit operations analytics by combining:
- A **SQLite + FastAPI** real-time stop & route telemetry store,
- A **`pandas`-powered KPI Engine** aligned to a **HEART & North-Star metrics framework**,
- A **Multi-Criteria Route Recommender** comparing direct and 1-transfer itineraries across `fastest`, `least_crowded`, and `balanced` modes,
- A **Tagged Passenger Feedback Portal** linking subjective rider pain points to corridor performance, and
- A responsive **Single-Page Web Dashboard** served directly at `/`.

---

## Motivation & Objectives

- **For Commuters**: Surface delay-adjusted ETAs, clear crowding threshold badges (`Low`, `Moderate`, `High`, `Severe`), and side-by-side direct vs. 1-transfer comparisons.
- **For Product Managers & Transit Analysts**: Track the **North-Star KPI (Comfort-Adjusted On-Time Journeys %)** alongside **On-Time Performance (OTP %)**, **Mean Delay**, **Headway Irregularity**, **Crowding Index**, and aggregated **Pain-Point Tags**.

Detailed product and analytics specifications are included in:
- [docs/PRD.md](docs/PRD.md)
- [docs/User_Research_and_Metrics.md](docs/User_Research_and_Metrics.md)
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)

---

## Key Features

- **Live Route & Crowding Finder (`/`)**:
  - Multi-criteria origin-destination routing (`Balanced`, `Fastest ETA`, `Least Crowded`) across direct and 1-transfer itineraries.
  - Real-time route/stop telemetry explorer with cumulative delay offsets and an interactive telemetry ingestion form (`POST /api/telemetry`).
- **Reliability KPI Scorecard (`/api/kpis`)**:
  - `pandas`-computed metrics filterable by mode (`bus`, `metro`) or `route_id`:
    - **North-Star Comfort-OTP %**: On-time (`-1.0` to `+3.0` min) AND `< 75%` vehicle load.
    - **OTP %**: Share of observations within `-1.0` to `+3.0` minutes of schedule.
    - **Mean Delay (min)** & **Headway Irregularity (min)** (mean absolute deviation from scheduled headway).
    - **Crowding Index (%)** mapped deterministically to `Low` (`<45%`), `Moderate` (`45%–<75%`), `High` (`75%–<95%`), and `Severe` (`>=95%`).
- **Passenger Feedback & Pain-Point Portal (`/api/feedback`)**:
  - Validated 1–5 star ratings, multi-tag selection (`crowding`, `delay`, `missed_transfer`, `info_accuracy`, `cleanliness`, `ac_ventilation`, `accessibility`), and comment submission.
  - Automatic tag frequency counts, share percentages, and average rating aggregation per tag.

---

## Tech Stack

- **Backend**: Python, FastAPI, Pydantic v2, Uvicorn
- **Analytics**: `pandas`
- **Persistence**: SQLite (`sqlite3` with foreign-key enforcement & parameterized SQL)
- **Frontend**: Vanilla HTML5, CSS3, ES6 JavaScript (zero build step, served at `/`)
- **Testing**: `pytest`, FastAPI `TestClient` (`httpx`)

---

## Architecture

```mermaid
flowchart LR
    UI["Web Dashboard (/)\nRoute Finder | KPI Scorecard | Feedback"] -->|REST / JSON| API["FastAPI App\n(backend/app.py)"]
    API --> Models["Pydantic Validation\n(backend/models.py)"]
    API --> Tel["Telemetry Service"]
    API --> KPI["KPI Engine (pandas)"]
    API --> Rec["Multi-Criteria Recommender"]
    API --> Fb["Feedback & Tag Aggregator"]
    Tel --> DB["SQLite Database\n(backend/db.py)"]
    KPI --> DB
    Rec --> DB
    Fb --> DB
    Seed["Seed Corpus\n(data/transit_seed.json)"] -->|Idempotent Init| DB
```

---

## Directory Structure

```text
Public_Transport_Passenger_Experience/
├── backend/
│   ├── __init__.py
│   ├── app.py                     # FastAPI app, lifespan init, API & static UI routes
│   ├── db.py                      # SQLite schema, parameterized connections, seed loader
│   ├── models.py                  # Pydantic v2 schemas & domain validation rules
│   └── services/
│       ├── __init__.py
│       ├── feedback_service.py    # Feedback persistence & pain-point tag aggregation
│       ├── kpi_service.py         # pandas OTP, delay, headway & crowding KPI engine
│       ├── recommender_service.py # Direct & 1-transfer multi-criteria route ranking
│       └── telemetry_service.py   # Route/stop queries & live telemetry ingestion
├── data/
│   └── transit_seed.json          # Zero-PII seed network (10 stops, 5 routes, telemetry, feedback)
├── deploy/
│   ├── .env.example
│   ├── Dockerfile
│   ├── docker-compose.yml
│   └── render.yaml
├── docs/
│   ├── ARCHITECTURE.md
│   ├── PRD.md
│   └── User_Research_and_Metrics.md
├── frontend/
│   ├── app.js
│   ├── index.html
│   └── styles.css
├── tests/
│   ├── conftest.py                # Isolated temporary SQLite fixture via tmp_path
│   ├── test_feedback.py
│   ├── test_kpi_and_crowding.py
│   └── test_recommender_and_api.py
├── .gitignore
├── README.md
└── requirements.txt
```

---

## Prerequisites & Setup

- Python 3.10+ (verified locally on Python 3.14)

```bash
# 1. Clone or enter the project directory
cd Public_Transport_Passenger_Experience

# 2. Create and activate a virtual environment (optional if using a shared venv)
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1

# 3. Install dependencies
pip install -r requirements.txt
```

---

## Environment Variables

Copy `deploy/.env.example` if overriding defaults:

| Variable | Default | Description |
| :--- | :--- | :--- |
| `DB_PATH` | `data/transit.db` | Path to the SQLite database file (created & seeded automatically on startup). |
| `PORT` | `8000` | HTTP port used by Uvicorn / container deployments. |

---

## Verified Run & Test Commands

### Run the Application Locally

```bash
uvicorn backend.app:app --reload --port 8000
```

Then open:
- Web UI: `http://127.0.0.1:8000/`
- Interactive OpenAPI Docs: `http://127.0.0.1:8000/docs`
- Health Endpoint: `http://127.0.0.1:8000/health`

### Run Automated Tests

Executed from the project root:

```bash
python -m pytest tests -v
```

**Observed Verification Result**: `21 passed` (`tests/test_feedback.py`, `tests/test_kpi_and_crowding.py`, `tests/test_recommender_and_api.py`) using isolated temporary SQLite databases per test.

---

## Deployment

Deployment manifests are provided under `deploy/`:
- `deploy/Dockerfile` and `deploy/docker-compose.yml` for containerized execution with persistent SQLite volume mounting (`/app/data`).
- `deploy/render.yaml` for Render Python web service deployment.

*Note*: `deploy/Dockerfile` and `deploy/docker-compose.yml` are ready for container environments; because a Docker daemon is not installed on the local Windows host used during development, a local Docker image build was not executed.

---

## Limitations

- Uses a curated, zero-PII seed transit network (`data/transit_seed.json`) and JSON telemetry ingestion rather than live GTFS-RT protobuf feeds.
- Route recommendations evaluate direct and 1-transfer itineraries (2+ transfer paths are out of scope for v1.0).
- Single-node SQLite storage is intended for portfolio, analytics prototyping, and moderate traffic rather than high-concurrency multi-writer production clusters.
