"""Unit and integration tests for KPI calculations, crowding labels, and telemetry ingestion."""

from __future__ import annotations

import pandas as pd
import pytest

from backend.services.kpi_service import (
    classify_crowding_label,
    compute_crowding_index,
    compute_kpis_from_dataframe,
)


def test_otp_delay_headway_and_crowding_calculations() -> None:
    """Verify exact pandas KPI math including OTP bounds (-1.0 to +3.0 min)."""
    df = pd.DataFrame(
        [
            {
                "delay_min": -1.0,  # On time (lower bound)
                "actual_headway_min": 10.0,
                "scheduled_headway_min": 10.0,
                "passenger_load": 40,
                "vehicle_capacity": 100,
            },
            {
                "delay_min": 3.0,  # On time (upper bound)
                "actual_headway_min": 12.0,
                "scheduled_headway_min": 10.0,
                "passenger_load": 60,
                "vehicle_capacity": 100,
            },
            {
                "delay_min": -1.5,  # Early off-schedule
                "actual_headway_min": 8.0,
                "scheduled_headway_min": 10.0,
                "passenger_load": 80,
                "vehicle_capacity": 100,
            },
            {
                "delay_min": 5.5,  # Late off-schedule
                "actual_headway_min": 14.0,
                "scheduled_headway_min": 10.0,
                "passenger_load": 100,
                "vehicle_capacity": 100,
            },
        ]
    )

    result = compute_kpis_from_dataframe(df)

    assert result["observations"] == 4
    assert result["otp_pct"] == 50.0
    assert result["mean_delay_min"] == 1.5
    # |0| + |2| + |-2| + |4| = 8 / 4 = 2.0
    assert result["headway_irregularity_min"] == 2.0
    # (40 + 60 + 80 + 100) / 4 = 70.0 -> Moderate
    assert result["crowding_index"] == 70.0
    assert result["crowding_label"] == "Moderate"
    # Rows 0 (40%) and 1 (60%) are both on-time and <75% load -> 2/4 = 50.0%
    assert result["comfort_ontime_pct"] == 50.0


def test_kpi_empty_dataframe_edge_case() -> None:
    """Verify empty telemetry sets return clean zeros without NaN errors."""
    empty_df = pd.DataFrame(
        columns=[
            "delay_min",
            "actual_headway_min",
            "scheduled_headway_min",
            "passenger_load",
            "vehicle_capacity",
        ]
    )
    result = compute_kpis_from_dataframe(empty_df)

    assert result["observations"] == 0
    assert result["otp_pct"] == 0.0
    assert result["mean_delay_min"] == 0.0
    assert result["headway_irregularity_min"] == 0.0
    assert result["crowding_index"] == 0.0
    assert result["crowding_label"] == "Low"
    assert result["comfort_ontime_pct"] == 0.0


@pytest.mark.parametrize(
    ("index_value", "expected_label"),
    [
        (0.0, "Low"),
        (44.9, "Low"),
        (45.0, "Moderate"),
        (74.9, "Moderate"),
        (75.0, "High"),
        (94.9, "High"),
        (95.0, "Severe"),
        (135.0, "Severe"),
    ],
)
def test_crowding_threshold_labels(index_value: float, expected_label: str) -> None:
    """Verify deterministic crowding labels across every boundary."""
    assert classify_crowding_label(index_value) == expected_label


def test_compute_crowding_index_caps_and_guards() -> None:
    """Verify crowding index caps extreme crush loads at 150% and rejects invalid inputs."""
    assert compute_crowding_index(200, 100) == 150.0
    assert compute_crowding_index(30, 60) == 50.0

    with pytest.raises(ValueError):
        compute_crowding_index(10, 0)
    with pytest.raises(ValueError):
        compute_crowding_index(-1, 60)


def test_api_kpis_filters_and_errors(client) -> None:
    """Verify /api/kpis mode/route filtering and 400/404 handling."""
    all_res = client.get("/api/kpis")
    assert all_res.status_code == 200
    all_data = all_res.json()
    assert all_data["total_observations"] == 22
    assert len(all_data["routes"]) == 5

    metro_res = client.get("/api/kpis?mode=metro")
    assert metro_res.status_code == 200
    metro_data = metro_res.json()
    assert all(r["mode"] == "metro" for r in metro_data["routes"])
    assert metro_data["otp_pct"] > 80.0

    bad_mode = client.get("/api/kpis?mode=ferry")
    assert bad_mode.status_code == 400

    unknown_route = client.get("/api/kpis?route_id=Z99")
    assert unknown_route.status_code == 404


def test_telemetry_ingestion_updates_kpis_and_validates_route_stops(client) -> None:
    """Verify POST /api/telemetry persists records, updates KPIs, and rejects mismatched stops."""
    before = client.get("/api/kpis?route_id=M2").json()

    payload = {
        "route_id": "M2",
        "stop_id": "S03",
        "vehicle_id": "M2-209",
        "scheduled_time": "09:10",
        "delay_min": 8.0,
        "actual_headway_min": 14.0,
        "scheduled_headway_min": 8.0,
        "passenger_load": 215,
        "vehicle_capacity": 220,
    }
    create_res = client.post("/api/telemetry", json=payload)
    assert create_res.status_code == 201
    created = create_res.json()
    assert created["crowding_label"] == "Severe"
    assert created["crowding_index"] == 97.7

    after = client.get("/api/kpis?route_id=M2").json()
    assert after["total_observations"] == before["total_observations"] + 1
    assert after["mean_delay_min"] > before["mean_delay_min"]

    # Stop S10 (Airport) is not served by B12 -> 400 Bad Request
    mismatch = client.post(
        "/api/telemetry",
        json={**payload, "route_id": "B12", "stop_id": "S10"},
    )
    assert mismatch.status_code == 400

    # Unknown route -> 404 Not Found
    missing_route = client.post(
        "/api/telemetry",
        json={**payload, "route_id": "UNKNOWN"},
    )
    assert missing_route.status_code == 404

    # Negative passenger load -> 422 Unprocessable Entity
    invalid_load = client.post(
        "/api/telemetry",
        json={**payload, "passenger_load": -5},
    )
    assert invalid_load.status_code == 422
