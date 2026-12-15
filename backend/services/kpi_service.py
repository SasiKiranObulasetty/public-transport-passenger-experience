"""Scheduled-vs-actual delay and crowding KPI engine powered by pandas."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from backend.db import get_connection
from backend.models import (
    ON_TIME_MAX_DELAY_MIN,
    ON_TIME_MIN_DELAY_MIN,
    VALID_MODES,
    KpiScorecardOut,
    RouteKpiOut,
)


def compute_crowding_index(passenger_load: float, vehicle_capacity: float) -> float:
    """Compute percentage load factor capped at 150% for extreme crush loads."""
    if vehicle_capacity <= 0:
        raise ValueError("vehicle_capacity must be positive")
    if passenger_load < 0:
        raise ValueError("passenger_load cannot be negative")
    ratio = (float(passenger_load) / float(vehicle_capacity)) * 100.0
    return round(min(150.0, ratio), 1)


def classify_crowding_label(crowding_index: float) -> str:
    """Map numeric crowding percentage to deterministic passenger comfort labels."""
    if crowding_index < 45.0:
        return "Low"
    if crowding_index < 75.0:
        return "Moderate"
    if crowding_index < 95.0:
        return "High"
    return "Severe"


def compute_kpis_from_dataframe(df: pd.DataFrame) -> dict[str, Any]:
    """Calculate OTP %, Mean Delay, Headway Irregularity, Crowding Index, and North-Star KPI."""
    if df.empty:
        return {
            "observations": 0,
            "otp_pct": 0.0,
            "mean_delay_min": 0.0,
            "headway_irregularity_min": 0.0,
            "crowding_index": 0.0,
            "crowding_label": "Low",
            "comfort_ontime_pct": 0.0,
        }

    work = df.copy()
    work["delay_min"] = pd.to_numeric(work["delay_min"], errors="coerce")
    work["actual_headway_min"] = pd.to_numeric(work["actual_headway_min"], errors="coerce")
    work["scheduled_headway_min"] = pd.to_numeric(work["scheduled_headway_min"], errors="coerce")
    work["passenger_load"] = pd.to_numeric(work["passenger_load"], errors="coerce")
    work["vehicle_capacity"] = pd.to_numeric(work["vehicle_capacity"], errors="coerce")
    work = work.dropna(
        subset=[
            "delay_min",
            "actual_headway_min",
            "scheduled_headway_min",
            "passenger_load",
            "vehicle_capacity",
        ]
    )

    if work.empty:
        return {
            "observations": 0,
            "otp_pct": 0.0,
            "mean_delay_min": 0.0,
            "headway_irregularity_min": 0.0,
            "crowding_index": 0.0,
            "crowding_label": "Low",
            "comfort_ontime_pct": 0.0,
        }

    on_time_mask = (work["delay_min"] >= ON_TIME_MIN_DELAY_MIN) & (
        work["delay_min"] <= ON_TIME_MAX_DELAY_MIN
    )
    row_crowding = ((work["passenger_load"] / work["vehicle_capacity"]) * 100.0).clip(upper=150.0)
    comfort_ontime_mask = on_time_mask & (row_crowding < 75.0)
    headway_abs_diff = (work["actual_headway_min"] - work["scheduled_headway_min"]).abs()

    crowding_index = round(float(row_crowding.mean()), 1)
    return {
        "observations": int(len(work)),
        "otp_pct": round(float(on_time_mask.mean() * 100.0), 1),
        "mean_delay_min": round(float(work["delay_min"].mean()), 2),
        "headway_irregularity_min": round(float(headway_abs_diff.mean()), 2),
        "crowding_index": crowding_index,
        "crowding_label": classify_crowding_label(crowding_index),
        "comfort_ontime_pct": round(float(comfort_ontime_mask.mean() * 100.0), 1),
    }


def get_kpi_scorecard(
    mode: str | None = None,
    route_id: str | None = None,
    db_path: Path | str | None = None,
) -> KpiScorecardOut:
    """Return network-wide and per-route KPI scorecard filtered by mode or route_id."""
    if mode is not None and mode not in VALID_MODES:
        raise ValueError(f"Unsupported mode '{mode}'. Must be one of {VALID_MODES}")

    with get_connection(db_path) as conn:
        if route_id is not None:
            exists = conn.execute(
                "SELECT 1 FROM routes WHERE route_id = ?", (route_id,)
            ).fetchone()
            if not exists:
                raise LookupError(f"Route '{route_id}' not found")

        route_query = "SELECT route_id, name, mode, color FROM routes WHERE 1=1"
        params: list[Any] = []
        if mode is not None:
            route_query += " AND mode = ?"
            params.append(mode)
        if route_id is not None:
            route_query += " AND route_id = ?"
            params.append(route_id)
        route_query += " ORDER BY route_id"

        routes_rows = conn.execute(route_query, params).fetchall()

        tel_query = """
            SELECT
                t.route_id,
                r.name AS route_name,
                r.mode,
                r.color,
                t.delay_min,
                t.actual_headway_min,
                t.scheduled_headway_min,
                t.passenger_load,
                t.vehicle_capacity
            FROM telemetry t
            JOIN routes r ON r.route_id = t.route_id
            WHERE 1=1
        """
        tel_params: list[Any] = []
        if mode is not None:
            tel_query += " AND r.mode = ?"
            tel_params.append(mode)
        if route_id is not None:
            tel_query += " AND t.route_id = ?"
            tel_params.append(route_id)

        tel_rows = [dict(row) for row in conn.execute(tel_query, tel_params).fetchall()]

    df = pd.DataFrame(tel_rows)
    overall = compute_kpis_from_dataframe(df)

    route_kpis: list[RouteKpiOut] = []
    for r in routes_rows:
        if df.empty:
            sub_df = df
        else:
            sub_df = df[df["route_id"] == r["route_id"]]
        stats = compute_kpis_from_dataframe(sub_df)
        route_kpis.append(
            RouteKpiOut(
                route_id=r["route_id"],
                route_name=r["name"],
                mode=r["mode"],
                color=r["color"],
                observations=stats["observations"],
                otp_pct=stats["otp_pct"],
                mean_delay_min=stats["mean_delay_min"],
                headway_irregularity_min=stats["headway_irregularity_min"],
                crowding_index=stats["crowding_index"],
                crowding_label=stats["crowding_label"],
                comfort_ontime_pct=stats["comfort_ontime_pct"],
            )
        )

    return KpiScorecardOut(
        filter_mode=mode,
        filter_route_id=route_id,
        total_observations=overall["observations"],
        otp_pct=overall["otp_pct"],
        mean_delay_min=overall["mean_delay_min"],
        headway_irregularity_min=overall["headway_irregularity_min"],
        crowding_index=overall["crowding_index"],
        crowding_label=overall["crowding_label"],
        comfort_ontime_pct=overall["comfort_ontime_pct"],
        routes=route_kpis,
    )
