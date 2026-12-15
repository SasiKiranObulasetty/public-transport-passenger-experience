# System Architecture

## 1. High-Level Architecture

The platform follows a clean, layered FastAPI architecture backed by SQLite and `pandas` for analytical aggregations, serving a vanilla HTML/CSS/JS frontend directly from `/` with zero external frontend build dependencies.

```mermaid
flowchart LR
    UI["Web UI (/)\nLive Finder | KPI Scorecard | Feedback"] -->|HTTP / JSON| API["FastAPI App\n(backend/app.py)"]
    API --> Val["Pydantic Models\n(backend/models.py)"]
    API --> TelSvc["Telemetry Service\n(telemetry_service.py)"]
    API --> KpiSvc["KPI Engine (pandas)\n(kpi_service.py)"]
    API --> RecSvc["Multi-Criteria Recommender\n(recommender_service.py)"]
    API --> FbSvc["Feedback & Tag Service\n(feedback_service.py)"]
    TelSvc --> DB["SQLite Store\n(backend/db.py)"]
    KpiSvc --> DB
    RecSvc --> DB
    FbSvc --> DB
    Seed["Seed Dataset\n(data/transit_seed.json)"] -->|Idempotent Init| DB
```

---

## 2. Module Responsibilities

### Database Layer (`backend/db.py`)
- Manages SQLite connections with `sqlite3.Row` factory and foreign-key enforcement (`PRAGMA foreign_keys = ON`).
- Defines relational schema across 5 tables:
  1. `stops`: Transit stops/stations (`stop_id`, `name`, `zone`, `hub_flag`).
  2. `routes`: Bus and metro lines (`route_id`, `name`, `mode`, `color`, `scheduled_headway_min`, `vehicle_capacity`).
  3. `route_stops`: Ordered stop sequence per route (`route_id`, `stop_id`, `stop_order`, `segment_minutes_from_prev`).
  4. `telemetry`: Stop-level arrival & crowding observations (`id`, `route_id`, `stop_id`, `vehicle_id`, `scheduled_time`, `delay_min`, `actual_headway_min`, `scheduled_headway_min`, `passenger_load`, `vehicle_capacity`, `recorded_at`).
  5. `feedback`: Commuter feedback entries (`id`, `route_id`, `rating`, `tags_json`, `comment`, `created_at`).
- Performs idempotent seed initialization from `data/transit_seed.json` on startup when tables are empty.

### Domain Services (`backend/services/`)
- `telemetry_service.py`: Lists stops and routes, returns per-stop live ETAs and crowding, and validates/inserts new telemetry events.
- `kpi_service.py`: Loads telemetry records into `pandas.DataFrame` to compute OTP %, Mean Delay, Headway Irregularity, Crowding Index, and deterministic Crowding Labels at network, mode, and route granularity.
- `recommender_service.py`: Builds a route-stop graph from `route_stops` and live route KPIs, enumerates direct and 1-transfer candidate journeys between `origin` and `destination`, applies live delays + transfer wait penalties, and ranks candidates for `fastest`, `least_crowded`, or `balanced`.
- `feedback_service.py`: Validates feedback submissions against allowed pain-point tags and existing routes, persists them, and computes per-tag counts and mean ratings.

### API & Static Frontend (`backend/app.py`, `frontend/`)
- FastAPI lifespan initializes the database and seed state cleanly (and exposes an idempotent `ensure_initialized()` helper for test clients).
- Mounts `frontend/` static assets and serves `frontend/index.html` at `/`.
- Exposes `/health` and `/api/*` JSON endpoints with consistent HTTP error codes (`400`, `404`, `422`).
