"""FastAPI application entrypoint for the Public Transport Passenger Experience Platform."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.db import get_connection, init_db
from backend.models import (
    VALID_FEEDBACK_TAGS,
    VALID_MODES,
    VALID_PREFERENCES,
    FeedbackCreate,
    FeedbackOut,
    FeedbackSummaryOut,
    HealthOut,
    KpiScorecardOut,
    RecommendationsResponseOut,
    RouteSummaryOut,
    RouteTelemetryDetailOut,
    StopOut,
    TelemetryCreate,
    TelemetryRecordOut,
)
from backend.services.feedback_service import create_feedback, list_feedback
from backend.services.kpi_service import get_kpi_scorecard
from backend.services.recommender_service import recommend_routes
from backend.services.telemetry_service import (
    get_route_telemetry,
    ingest_telemetry,
    list_routes,
    list_stops,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"


def ensure_initialized(db_path: Path | str | None = None, seed: bool = True) -> None:
    """Safely and idempotently ensure the SQLite schema and seed data exist."""
    init_db(db_path=db_path, seed=seed)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_initialized()
    yield


app = FastAPI(
    title="Public Transport Passenger Experience Platform",
    description=(
        "Real-time bus/metro ETA delays, crowding telemetry, scheduled-vs-actual KPI "
        "analytics, multi-criteria route recommendations, and tagged passenger feedback."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/", include_in_schema=False)
def serve_frontend() -> FileResponse:
    index_file = FRONTEND_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="Frontend entrypoint not found")
    return FileResponse(index_file)


@app.get("/health", response_model=HealthOut, tags=["System"])
def health_check() -> HealthOut:
    ensure_initialized()
    with get_connection() as conn:
        stops_count = conn.execute("SELECT COUNT(*) FROM stops").fetchone()[0]
        routes_count = conn.execute("SELECT COUNT(*) FROM routes").fetchone()[0]
        telemetry_count = conn.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0]
        feedback_count = conn.execute("SELECT COUNT(*) FROM feedback").fetchone()[0]

    return HealthOut(
        status="ok",
        database_connected=True,
        stops_count=int(stops_count),
        routes_count=int(routes_count),
        telemetry_count=int(telemetry_count),
        feedback_count=int(feedback_count),
    )


@app.get("/api/meta", tags=["System"])
def get_metadata() -> dict[str, list[str]]:
    return {
        "modes": list(VALID_MODES),
        "preferences": list(VALID_PREFERENCES),
        "feedback_tags": list(VALID_FEEDBACK_TAGS),
    }


@app.get("/api/stops", response_model=list[StopOut], tags=["Transit Network"])
def api_list_stops(hub_only: bool = Query(default=False)) -> list[StopOut]:
    ensure_initialized()
    return list_stops(hub_only=hub_only)


@app.get("/api/routes", response_model=list[RouteSummaryOut], tags=["Transit Network"])
def api_list_routes(
    mode: str | None = Query(default=None, description="Filter by 'bus' or 'metro'"),
) -> list[RouteSummaryOut]:
    ensure_initialized()
    try:
        return list_routes(mode=mode)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@app.get(
    "/api/routes/{route_id}/telemetry",
    response_model=RouteTelemetryDetailOut,
    tags=["Telemetry"],
)
def api_route_telemetry(route_id: str) -> RouteTelemetryDetailOut:
    ensure_initialized()
    try:
        return get_route_telemetry(route_id=route_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.post(
    "/api/telemetry",
    response_model=TelemetryRecordOut,
    status_code=status.HTTP_201_CREATED,
    tags=["Telemetry"],
)
def api_ingest_telemetry(payload: TelemetryCreate) -> TelemetryRecordOut:
    ensure_initialized()
    try:
        return ingest_telemetry(payload)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@app.get("/api/kpis", response_model=KpiScorecardOut, tags=["Analytics & KPIs"])
def api_get_kpis(
    mode: str | None = Query(default=None, description="Filter by 'bus' or 'metro'"),
    route_id: str | None = Query(default=None, description="Filter by route_id"),
) -> KpiScorecardOut:
    ensure_initialized()
    try:
        return get_kpi_scorecard(mode=mode, route_id=route_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@app.get(
    "/api/recommendations",
    response_model=RecommendationsResponseOut,
    tags=["Route Recommender"],
)
def api_get_recommendations(
    origin: str = Query(..., description="Origin stop_id, e.g. S01"),
    destination: str = Query(..., description="Destination stop_id, e.g. S06"),
    preference: str = Query(
        default="balanced",
        description="Optimization preference: fastest | least_crowded | balanced",
    ),
    limit: int = Query(default=6, ge=1, le=20),
) -> RecommendationsResponseOut:
    ensure_initialized()
    try:
        return recommend_routes(
            origin_id=origin,
            destination_id=destination,
            preference=preference,
            limit=limit,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@app.get("/api/feedback", response_model=FeedbackSummaryOut, tags=["Passenger Feedback"])
def api_list_feedback(
    route_id: str | None = Query(default=None, description="Optional route_id filter"),
    tag: str | None = Query(default=None, description="Optional pain-point tag filter"),
) -> FeedbackSummaryOut:
    ensure_initialized()
    try:
        return list_feedback(route_id=route_id, tag=tag)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@app.post(
    "/api/feedback",
    response_model=FeedbackOut,
    status_code=status.HTTP_201_CREATED,
    tags=["Passenger Feedback"],
)
def api_create_feedback(payload: FeedbackCreate) -> FeedbackOut:
    ensure_initialized()
    try:
        return create_feedback(payload)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
