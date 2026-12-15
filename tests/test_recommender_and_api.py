"""Integration tests for multi-criteria route recommendations, delay shifts, and system routes."""

from __future__ import annotations


def test_health_and_frontend_served(client) -> None:
    """Verify /health status and static HTML UI served at /."""
    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["database_connected"] is True
    assert body["stops_count"] == 10
    assert body["routes_count"] == 5

    home = client.get("/")
    assert home.status_code == 200
    assert "MetroPulse Passenger Experience" in home.text


def test_route_ranking_fastest_vs_least_crowded_under_delays(client) -> None:
    """Verify delayed/crowded direct bus B12 is beaten by metro 1-transfer under least_crowded and balanced."""
    # Market Square (S02) -> Tech Park (S06):
    # Direct: B12 (scheduled 15m + ~6.5m delay = ~21.5m, High/Severe crowding ~90%)
    # 1-Transfer: M2 (S02->S03, 4m) + M1 (S03->S06, 12m) + ~3.3m wait = ~21.7m, Moderate crowding (~49%)
    least_crowded = client.get(
        "/api/recommendations?origin=S02&destination=S06&preference=least_crowded"
    )
    assert least_crowded.status_code == 200
    lc_data = least_crowded.json()
    assert lc_data["count"] >= 2
    top_lc = lc_data["recommendations"][0]
    assert top_lc["itinerary_type"] == "transfer"
    assert top_lc["transfer_stop_id"] == "S03"
    assert top_lc["legs"][0]["route_id"] == "M2"
    assert top_lc["legs"][1]["route_id"] == "M1"

    balanced = client.get(
        "/api/recommendations?origin=S02&destination=S06&preference=balanced"
    )
    assert balanced.status_code == 200
    assert balanced.json()["recommendations"][0]["itinerary_type"] == "transfer"


def test_route_ranking_adapts_dynamically_when_severe_delay_is_ingested(client) -> None:
    """Injecting heavy delay on M1 causes fastest recommendation S01->S06 to shift or reflect new ETA."""
    before = client.get(
        "/api/recommendations?origin=S01&destination=S06&preference=fastest"
    ).json()
    top_before = before["recommendations"][0]
    assert top_before["legs"][0]["route_id"] == "M1"
    eta_before = top_before["total_eta_min"]

    # Inject severe delays on M1 so its mean delay increases dramatically above B12
    for idx in range(6):
        res = client.post(
            "/api/telemetry",
            json={
                "route_id": "M1",
                "stop_id": "S03",
                "vehicle_id": f"M1-DELAY-{idx}",
                "scheduled_time": "09:00",
                "delay_min": 25.0,
                "actual_headway_min": 18.0,
                "scheduled_headway_min": 6.0,
                "passenger_load": 235,
                "vehicle_capacity": 240,
            },
        )
        assert res.status_code == 201

    after = client.get(
        "/api/recommendations?origin=S01&destination=S06&preference=fastest"
    ).json()
    top_after = after["recommendations"][0]
    # Direct B12 (~26.5m) now beats heavily delayed M1 (~32+ min)!
    assert top_after["legs"][0]["route_id"] == "B12"
    assert top_after["total_eta_min"] > eta_before


def test_recommendations_validation_and_error_codes(client) -> None:
    """Verify recommender rejects same origin/dest, unknown stops, and invalid preference."""
    same_stop = client.get("/api/recommendations?origin=S01&destination=S01")
    assert same_stop.status_code == 400

    unknown_origin = client.get("/api/recommendations?origin=S99&destination=S06")
    assert unknown_origin.status_code == 404

    unknown_dest = client.get("/api/recommendations?origin=S01&destination=S99")
    assert unknown_dest.status_code == 404

    bad_pref = client.get(
        "/api/recommendations?origin=S01&destination=S06&preference=cheapest"
    )
    assert bad_pref.status_code == 400


def test_network_endpoints_and_route_telemetry_detail(client) -> None:
    """Verify stops, routes, and route-level telemetry endpoints."""
    hubs = client.get("/api/stops?hub_only=true")
    assert hubs.status_code == 200
    assert all(s["hub_flag"] is True for s in hubs.json())

    routes = client.get("/api/routes?mode=bus")
    assert routes.status_code == 200
    assert len(routes.json()) == 3

    detail = client.get("/api/routes/B12/telemetry")
    assert detail.status_code == 200
    assert len(detail.json()["stops"]) == 4

    missing = client.get("/api/routes/NOPE/telemetry")
    assert missing.status_code == 404
