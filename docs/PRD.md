# Product Requirements Document (PRD): Public Transport Passenger Experience Platform

## 1. Executive Summary
Daily public transport commuters face three recurring pain points: unreliable arrival estimates (ETAs that ignore real-time traffic and bunching delays), lack of visibility into vehicle crowding before boarding, and opaque trade-offs between direct crowded routes and slightly slower, less crowded transfer options.

The **Public Transport Passenger Experience Platform** is a commuter-facing journey intelligence and transit operations analytics application. It combines real-time stop-level telemetry, a scheduled-vs-actual reliability KPI engine, a multi-criteria route recommender, and a tagged passenger feedback portal into a single full-stack platform.

---

## 2. Problem Statement & Target Personas

### Problem Statement
Static transit schedules fail commuters during peak hours when bus bunching, headway drift, and station bottlenecks cause cascading delays and severe overcrowding. Transit agencies also struggle to link objective operational metrics (delay, headway irregularity, load factor) to subjective commuter pain points.

### Target Personas
1. **Daily Peak Commuter ("Maya")**: Prioritizes predictable arrival times and avoiding severe overcrowding, willing to take a 1-transfer metro+bus route if it guarantees a seat and reliable ETA.
2. **Time-Sensitive Rider ("Devon")**: Prioritizes the absolute fastest delay-adjusted ETA between origin and destination, even if crowding is Moderate or High.
3. **Transit Product Manager / Operations Analyst ("Priya")**: Monitors On-Time Performance (OTP %), Mean Delay, Headway Irregularity, and Crowding Index across modes, and correlates operational bottlenecks with tagged passenger pain points to prioritize route interventions.

---

## 3. Product Goals & Scope

### In-Scope Features (v1.0)
1. **Live Route & Stop Telemetry Store**:
   - Stores bus and metro routes, stops, scheduled vs. actual arrival timestamps/delays, scheduled vs. actual headways, and passenger load vs. vehicle capacity.
   - Supports querying route-level stop ETAs and ingesting new real-time telemetry observations via REST API.
2. **Scheduled-vs-Actual Delay KPI Engine (`pandas`)**:
   - **On-Time Performance (OTP %)**: Percentage of stop observations with `-1.0 <= delay_min <= 3.0` minutes.
   - **Mean Delay (min)**: Average schedule deviation across observations.
   - **Headway Irregularity (min)**: Mean absolute deviation between actual headway and scheduled headway (`|actual_headway_min - scheduled_headway_min|`), plus headway irregularity ratio where applicable.
   - **Crowding Index (%) & Threshold Labels**: Load factor `(passenger_load / vehicle_capacity) * 100`, mapped deterministically:
     - `Low`: `< 45%`
     - `Moderate`: `45% to < 75%`
     - `High`: `75% to < 95%`
     - `Severe`: `>= 95%`
3. **Multi-Criteria Route Recommender**:
   - Evaluates direct and 1-transfer itineraries between any two connected stops.
   - Computes **delay-adjusted ETA** (scheduled segment travel time + live route mean delay + transfer wait penalty).
   - Supports three ranking strategies:
     - `fastest`: Minimizes total delay-adjusted travel time (tie-broken by crowding & transfers).
     - `least_crowded`: Minimizes peak/average crowding index (tie-broken by travel time).
     - `balanced`: Weighted composite score combining normalized travel time, crowding index, and route OTP reliability.
4. **Passenger Feedback & Pain-Point Tracker**:
   - Allows commuters to submit structured feedback linked to a route (`route_id`, `rating` 1-5, `tags` from controlled vocabulary, `comment`).
   - Aggregates feedback by pain-point tag (`crowding`, `delay`, `missed_transfer`, `info_accuracy`, `cleanliness`, `ac_ventilation`, `accessibility`) with frequency counts and average ratings.
5. **Interactive Web Dashboard (`/`)**:
   - Single-page responsive web UI featuring the Live Route & Crowding Finder, Reliability KPI Scorecard, and Passenger Feedback Portal.

### Out-of-Scope (Future Roadmap)
- GTFS-RT protobuf binary stream ingestion (v1.0 uses JSON REST telemetry ingestion).
- User authentication / personal commuter saved profiles.
- Predictive ML delay forecasting beyond rolling telemetry windows.

---

## 4. Functional Requirements

| ID | Requirement | Priority | Verification |
| :--- | :--- | :--- | :--- |
| FR-1 | System shall store and serve bus/metro routes, stops, and stop-level telemetry records in SQLite. | P0 | `GET /api/routes`, `GET /api/stops`, `GET /api/routes/{id}/telemetry` |
| FR-2 | System shall ingest new telemetry events and validate non-negative capacity, load, and headway values. | P0 | `POST /api/telemetry` + negative unit tests |
| FR-3 | KPI engine shall compute OTP %, Mean Delay, Headway Irregularity, and Crowding Index using `pandas`. | P0 | `GET /api/kpis` + exact calculation unit tests |
| FR-4 | Crowding Index shall map deterministically to `Low`, `Moderate`, `High`, `Severe`. | P0 | Boundary tests at 44.9%, 45%, 74.9%, 75%, 94.9%, 95% |
| FR-5 | Route recommender shall discover direct and 1-transfer routes and rank them under `fastest`, `least_crowded`, and `balanced`. | P0 | `GET /api/recommendations` + delay shift ranking tests |
| FR-6 | Feedback API shall validate ratings (1-5), route existence, and pain-point tags, and return aggregated tag stats. | P0 | `POST /api/feedback`, `GET /api/feedback` |
| FR-7 | Web UI at `/` shall connect to all backend endpoints cleanly with zero build step. | P1 | `GET /` serving `index.html` + UI integration |

---

## 5. Non-Functional Requirements
- **Reliability & Data Integrity**: All database writes use parameterized queries; invalid inputs return structured HTTP `400`, `404`, or `422` errors.
- **Testability**: Isolated temporary SQLite database per test run via `DB_PATH` configuration; 100% deterministic unit and integration test coverage of core metrics and ranking logic.
- **Portability**: Container-ready via `deploy/Dockerfile` and `deploy/docker-compose.yml` with environment-variable configuration.
