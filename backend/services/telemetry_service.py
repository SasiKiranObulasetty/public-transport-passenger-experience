"""Route, stop, and real-time stop arrival telemetry service."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from backend.db import get_connection
from backend.models import (
    VALID_MODES,
    RouteStopTelemetryOut,
    RouteSummaryOut,
    RouteTelemetryDetailOut,
    StopOut,
    TelemetryCreate,
    TelemetryRecordOut,
)
from backend.services.kpi_service import (
    classify_crowding_label,
    compute_crowding_index,
    get_kpi_scorecard,
)


def list_stops(hub_only: bool = False, db_path: Path | str | None = None) -> list[StopOut]:
    """Return all transit stops ordered by stop_id."""
    with get_connection(db_path) as conn:
        query = "SELECT stop_id, name, zone, hub_flag FROM stops"
        if hub_only:
            query += " WHERE hub_flag = 1"
        query += " ORDER BY stop_id"
        rows = conn.execute(query).fetchall()
    return [
        StopOut(
            stop_id=row["stop_id"],
            name=row["name"],
            zone=row["zone"],
            hub_flag=bool(row["hub_flag"]),
        )
        for row in rows
    ]


def list_routes(mode: str | None = None, db_path: Path | str | None = None) -> list[RouteSummaryOut]:
    """List routes enriched with stop counts and live KPI reliability/crowding metrics."""
    if mode is not None and mode not in VALID_MODES:
        raise ValueError(f"Unsupported mode '{mode}'. Must be one of {VALID_MODES}")

    scorecard = get_kpi_scorecard(mode=mode, db_path=db_path)
    kpi_by_route = {r.route_id: r for r in scorecard.routes}

    with get_connection(db_path) as conn:
        query = """
            SELECT
                r.route_id,
                r.name,
                r.mode,
                r.color,
                r.scheduled_headway_min,
                r.vehicle_capacity,
                COUNT(rs.stop_id) AS stop_count
            FROM routes r
            LEFT JOIN route_stops rs ON rs.route_id = r.route_id
            WHERE 1=1
        """
        params: list[str] = []
        if mode is not None:
            query += " AND r.mode = ?"
            params.append(mode)
        query += " GROUP BY r.route_id ORDER BY r.route_id"
        rows = conn.execute(query, params).fetchall()

    results: list[RouteSummaryOut] = []
    for row in rows:
        kpi = kpi_by_route.get(row["route_id"])
        results.append(
            RouteSummaryOut(
                route_id=row["route_id"],
                name=row["name"],
                mode=row["mode"],
                color=row["color"],
                scheduled_headway_min=float(row["scheduled_headway_min"]),
                vehicle_capacity=int(row["vehicle_capacity"]),
                stop_count=int(row["stop_count"]),
                mean_delay_min=kpi.mean_delay_min if kpi else 0.0,
                otp_pct=kpi.otp_pct if kpi else 0.0,
                crowding_index=kpi.crowding_index if kpi else 0.0,
                crowding_label=kpi.crowding_label if kpi else "Low",
            )
        )
    return results


def get_route_telemetry(
    route_id: str, db_path: Path | str | None = None
) -> RouteTelemetryDetailOut:
    """Return ordered stop-by-stop telemetry and estimated arrival offsets for a route."""
    with get_connection(db_path) as conn:
        route_row = conn.execute(
            """
            SELECT route_id, name, mode, color, scheduled_headway_min, vehicle_capacity
            FROM routes
            WHERE route_id = ?
            """,
            (route_id,),
        ).fetchone()
        if not route_row:
            raise LookupError(f"Route '{route_id}' not found")

        stops_rows = conn.execute(
            """
            SELECT
                rs.stop_id,
                s.name AS stop_name,
                s.zone,
                s.hub_flag,
                rs.stop_order,
                rs.segment_minutes_from_prev
            FROM route_stops rs
            JOIN stops s ON s.stop_id = rs.stop_id
            WHERE rs.route_id = ?
            ORDER BY rs.stop_order
            """,
            (route_id,),
        ).fetchall()

        latest_rows = conn.execute(
            """
            SELECT t.*
            FROM telemetry t
            INNER JOIN (
                SELECT stop_id, MAX(id) AS max_id
                FROM telemetry
                WHERE route_id = ?
                GROUP BY stop_id
            ) latest ON t.id = latest.max_id
            """,
            (route_id,),
        ).fetchall()

    latest_by_stop = {row["stop_id"]: row for row in latest_rows}

    cumulative_scheduled = 0.0
    stop_details: list[RouteStopTelemetryOut] = []
    for s in stops_rows:
        cumulative_scheduled += float(s["segment_minutes_from_prev"])
        latest = latest_by_stop.get(s["stop_id"])
        if latest:
            delay_min = round(float(latest["delay_min"]), 1)
            crowding_idx = compute_crowding_index(
                latest["passenger_load"], latest["vehicle_capacity"]
            )
            crowding_lbl = classify_crowding_label(crowding_idx)
            actual_hw = round(float(latest["actual_headway_min"]), 1)
            sched_hw = round(float(latest["scheduled_headway_min"]), 1)
            vehicle_id = latest["vehicle_id"]
            sched_time = latest["scheduled_time"]
            recorded_at = latest["recorded_at"]
        else:
            delay_min = 0.0
            crowding_idx = 0.0
            crowding_lbl = "Low"
            actual_hw = float(route_row["scheduled_headway_min"])
            sched_hw = float(route_row["scheduled_headway_min"])
            vehicle_id = None
            sched_time = None
            recorded_at = None

        stop_details.append(
            RouteStopTelemetryOut(
                stop_id=s["stop_id"],
                stop_name=s["stop_name"],
                zone=s["zone"],
                hub_flag=bool(s["hub_flag"]),
                stop_order=int(s["stop_order"]),
                segment_minutes_from_prev=float(s["segment_minutes_from_prev"]),
                latest_vehicle_id=vehicle_id,
                scheduled_time=sched_time,
                latest_delay_min=delay_min,
                estimated_arrival_offset_min=round(
                    max(0.0, cumulative_scheduled + delay_min), 1
                ),
                crowding_index=crowding_idx,
                crowding_label=crowding_lbl,
                actual_headway_min=actual_hw,
                scheduled_headway_min=sched_hw,
                recorded_at=recorded_at,
            )
        )

    return RouteTelemetryDetailOut(
        route_id=route_row["route_id"],
        route_name=route_row["name"],
        mode=route_row["mode"],
        color=route_row["color"],
        vehicle_capacity=int(route_row["vehicle_capacity"]),
        scheduled_headway_min=float(route_row["scheduled_headway_min"]),
        stops=stop_details,
    )


def ingest_telemetry(
    payload: TelemetryCreate, db_path: Path | str | None = None
) -> TelemetryRecordOut:
    """Validate foreign references and store a new real-time stop telemetry record."""
    recorded_at = payload.recorded_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    with get_connection(db_path) as conn:
        route_exists = conn.execute(
            "SELECT 1 FROM routes WHERE route_id = ?", (payload.route_id,)
        ).fetchone()
        if not route_exists:
            raise LookupError(f"Route '{payload.route_id}' not found")

        stop_exists = conn.execute(
            "SELECT 1 FROM stops WHERE stop_id = ?", (payload.stop_id,)
        ).fetchone()
        if not stop_exists:
            raise LookupError(f"Stop '{payload.stop_id}' not found")

        on_route = conn.execute(
            "SELECT 1 FROM route_stops WHERE route_id = ? AND stop_id = ?",
            (payload.route_id, payload.stop_id),
        ).fetchone()
        if not on_route:
            raise ValueError(
                f"Stop '{payload.stop_id}' is not served by route '{payload.route_id}'"
            )

        cursor = conn.execute(
            """
            INSERT INTO telemetry (
                route_id, stop_id, vehicle_id, scheduled_time, delay_min,
                actual_headway_min, scheduled_headway_min, passenger_load,
                vehicle_capacity, recorded_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.route_id,
                payload.stop_id,
                payload.vehicle_id,
                payload.scheduled_time,
                payload.delay_min,
                payload.actual_headway_min,
                payload.scheduled_headway_min,
                payload.passenger_load,
                payload.vehicle_capacity,
                recorded_at,
            ),
        )
        new_id = int(cursor.lastrowid)

    crowding_idx = compute_crowding_index(payload.passenger_load, payload.vehicle_capacity)
    return TelemetryRecordOut(
        id=new_id,
        route_id=payload.route_id,
        stop_id=payload.stop_id,
        vehicle_id=payload.vehicle_id,
        scheduled_time=payload.scheduled_time,
        delay_min=round(float(payload.delay_min), 2),
        actual_headway_min=round(float(payload.actual_headway_min), 2),
        scheduled_headway_min=round(float(payload.scheduled_headway_min), 2),
        passenger_load=payload.passenger_load,
        vehicle_capacity=payload.vehicle_capacity,
        crowding_index=crowding_idx,
        crowding_label=classify_crowding_label(crowding_idx),
        recorded_at=recorded_at,
    )
