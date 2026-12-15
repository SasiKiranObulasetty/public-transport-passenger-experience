"""Multi-criteria direct and 1-transfer route recommender under live delays & crowding."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from backend.db import get_connection
from backend.models import (
    VALID_PREFERENCES,
    ItineraryLegOut,
    RecommendationOut,
    RecommendationsResponseOut,
    StopOut,
)
from backend.services.kpi_service import classify_crowding_label, get_kpi_scorecard


@dataclass
class _RouteGraphNode:
    route_id: str
    name: str
    mode: str
    color: str
    scheduled_headway_min: float
    stops_ordered: list[dict]
    stop_index: dict[str, int]
    mean_delay_min: float
    headway_irregularity_min: float
    crowding_index: float
    crowding_label: str
    otp_pct: float


def _segment_stats(route: _RouteGraphNode, start_id: str, end_id: str) -> tuple[float, int] | None:
    """Calculate scheduled travel minutes and stop count between two stops on a route."""
    idx_a = route.stop_index.get(start_id)
    idx_b = route.stop_index.get(end_id)
    if idx_a is None or idx_b is None or idx_a == idx_b:
        return None

    low, high = (idx_a, idx_b) if idx_a < idx_b else (idx_b, idx_a)
    # Segment minutes on stop[k] represent time from stop[k-1] -> stop[k].
    total_min = sum(
        float(route.stops_ordered[i]["segment_minutes_from_prev"])
        for i in range(low + 1, high + 1)
    )
    return round(total_min, 1), high - low


def _build_leg(
    route: _RouteGraphNode,
    from_stop: StopOut,
    to_stop: StopOut,
    scheduled_min: float,
    stops_count: int,
) -> ItineraryLegOut:
    delay_min = round(max(0.0, route.mean_delay_min), 1)
    eta_min = round(scheduled_min + delay_min, 1)
    return ItineraryLegOut(
        route_id=route.route_id,
        route_name=route.name,
        mode=route.mode,
        color=route.color,
        from_stop_id=from_stop.stop_id,
        from_stop_name=from_stop.name,
        to_stop_id=to_stop.stop_id,
        to_stop_name=to_stop.name,
        stops_count=stops_count,
        scheduled_min=scheduled_min,
        delay_min=delay_min,
        eta_min=eta_min,
        crowding_index=route.crowding_index,
        crowding_label=route.crowding_label,
        otp_pct=route.otp_pct,
    )


def _build_rationale(
    preference: str,
    itinerary_type: str,
    total_eta_min: float,
    delay_delta_min: float,
    crowding_index: float,
    crowding_label: str,
    transfer_stop_name: str | None,
    reliability_score: float,
) -> str:
    if itinerary_type == "direct":
        prefix = "Direct ride"
    else:
        prefix = f"1-transfer via {transfer_stop_name}"

    if preference == "fastest":
        return (
            f"{prefix}: {total_eta_min:.1f} min delay-adjusted ETA "
            f"(+{delay_delta_min:.1f} min delay), {crowding_label} crowding ({crowding_index:.0f}%)."
        )
    if preference == "least_crowded":
        return (
            f"{prefix}: {crowding_label} crowding ({crowding_index:.0f}% peak load), "
            f"{total_eta_min:.1f} min total ETA."
        )
    return (
        f"{prefix}: {total_eta_min:.1f} min ETA, {crowding_label} crowding ({crowding_index:.0f}%), "
        f"{reliability_score:.0f}% OTP reliability."
    )


def recommend_routes(
    origin_id: str,
    destination_id: str,
    preference: str = "balanced",
    limit: int = 6,
    db_path: Path | str | None = None,
) -> RecommendationsResponseOut:
    """Find and rank direct and 1-transfer itineraries according to passenger preference."""
    if preference not in VALID_PREFERENCES:
        raise ValueError(
            f"Unsupported preference '{preference}'. Must be one of {VALID_PREFERENCES}"
        )
    if origin_id == destination_id:
        raise ValueError("Origin and destination stops must be different")

    scorecard = get_kpi_scorecard(db_path=db_path)
    kpi_map = {r.route_id: r for r in scorecard.routes}

    with get_connection(db_path) as conn:
        stop_rows = conn.execute(
            "SELECT stop_id, name, zone, hub_flag FROM stops ORDER BY stop_id"
        ).fetchall()
        stops_map = {
            row["stop_id"]: StopOut(
                stop_id=row["stop_id"],
                name=row["name"],
                zone=row["zone"],
                hub_flag=bool(row["hub_flag"]),
            )
            for row in stop_rows
        }

        if origin_id not in stops_map:
            raise LookupError(f"Origin stop '{origin_id}' not found")
        if destination_id not in stops_map:
            raise LookupError(f"Destination stop '{destination_id}' not found")

        route_rows = conn.execute(
            "SELECT route_id, name, mode, color, scheduled_headway_min FROM routes ORDER BY route_id"
        ).fetchall()

        rs_rows = conn.execute(
            """
            SELECT route_id, stop_id, stop_order, segment_minutes_from_prev
            FROM route_stops
            ORDER BY route_id, stop_order
            """
        ).fetchall()

    stops_by_route: dict[str, list[dict]] = {}
    for row in rs_rows:
        stops_by_route.setdefault(row["route_id"], []).append(dict(row))

    routes_graph: list[_RouteGraphNode] = []
    for r in route_rows:
        ordered = stops_by_route.get(r["route_id"], [])
        kpi = kpi_map.get(r["route_id"])
        routes_graph.append(
            _RouteGraphNode(
                route_id=r["route_id"],
                name=r["name"],
                mode=r["mode"],
                color=r["color"],
                scheduled_headway_min=float(r["scheduled_headway_min"]),
                stops_ordered=ordered,
                stop_index={item["stop_id"]: idx for idx, item in enumerate(ordered)},
                mean_delay_min=kpi.mean_delay_min if kpi else 0.0,
                headway_irregularity_min=kpi.headway_irregularity_min if kpi else 0.0,
                crowding_index=kpi.crowding_index if kpi else 0.0,
                crowding_label=kpi.crowding_label if kpi else "Low",
                otp_pct=kpi.otp_pct if kpi else 100.0,
            )
        )

    origin = stops_map[origin_id]
    destination = stops_map[destination_id]
    candidates: list[dict] = []

    # 1. Direct itineraries
    for route in routes_graph:
        seg = _segment_stats(route, origin_id, destination_id)
        if not seg:
            continue
        sched_min, stops_count = seg
        leg = _build_leg(route, origin, destination, sched_min, stops_count)
        candidates.append(
            {
                "itinerary_type": "direct",
                "transfers": 0,
                "transfer_stop_id": None,
                "transfer_stop_name": None,
                "transfer_wait_min": 0.0,
                "total_scheduled_min": leg.scheduled_min,
                "total_eta_min": leg.eta_min,
                "delay_delta_min": leg.delay_min,
                "avg_crowding_index": leg.crowding_index,
                "max_crowding_index": leg.crowding_index,
                "crowding_label": leg.crowding_label,
                "reliability_score": leg.otp_pct,
                "legs": [leg],
            }
        )

    # 2. One-transfer itineraries across shared stops (preferring hubs / best transfer point per pair)
    best_transfer_by_pair: dict[tuple[str, str], dict] = {}
    for route1 in routes_graph:
        if origin_id not in route1.stop_index:
            continue
        for route2 in routes_graph:
            if route2.route_id == route1.route_id or destination_id not in route2.stop_index:
                continue
            shared_stops = [
                sid
                for sid in route1.stop_index
                if sid in route2.stop_index and sid not in (origin_id, destination_id)
            ]
            for xfer_id in shared_stops:
                seg1 = _segment_stats(route1, origin_id, xfer_id)
                seg2 = _segment_stats(route2, xfer_id, destination_id)
                if not seg1 or not seg2:
                    continue
                xfer_stop = stops_map[xfer_id]
                leg1 = _build_leg(route1, origin, xfer_stop, seg1[0], seg1[1])
                leg2 = _build_leg(route2, xfer_stop, destination, seg2[0], seg2[1])
                transfer_wait = round(
                    max(
                        2.0,
                        0.5 * route2.scheduled_headway_min + 0.5 * route2.headway_irregularity_min,
                    ),
                    1,
                )
                total_sched = round(leg1.scheduled_min + leg2.scheduled_min + transfer_wait, 1)
                total_eta = round(leg1.eta_min + leg2.eta_min + transfer_wait, 1)
                delay_delta = round(leg1.delay_min + leg2.delay_min, 1)

                # Weighted average crowding by scheduled riding time
                ride_total = max(1.0, leg1.scheduled_min + leg2.scheduled_min)
                avg_crowd = round(
                    (
                        leg1.crowding_index * leg1.scheduled_min
                        + leg2.crowding_index * leg2.scheduled_min
                    )
                    / ride_total,
                    1,
                )
                max_crowd = round(max(leg1.crowding_index, leg2.crowding_index), 1)
                reliability = round((leg1.otp_pct + leg2.otp_pct) / 2.0, 1)

                pair_key = (route1.route_id, route2.route_id)
                candidate = {
                    "itinerary_type": "transfer",
                    "transfers": 1,
                    "transfer_stop_id": xfer_stop.stop_id,
                    "transfer_stop_name": xfer_stop.name,
                    "transfer_wait_min": transfer_wait,
                    "total_scheduled_min": total_sched,
                    "total_eta_min": total_eta,
                    "delay_delta_min": delay_delta,
                    "avg_crowding_index": avg_crowd,
                    "max_crowding_index": max_crowd,
                    "crowding_label": classify_crowding_label(max_crowd),
                    "reliability_score": reliability,
                    "legs": [leg1, leg2],
                }
                existing = best_transfer_by_pair.get(pair_key)
                if existing is None or candidate["total_eta_min"] < existing["total_eta_min"]:
                    best_transfer_by_pair[pair_key] = candidate

    candidates.extend(best_transfer_by_pair.values())

    # Compute deterministic composite score (lower = better) and sort according to preference
    for item in candidates:
        eta_component = min(100.0, item["total_eta_min"] * 2.2)
        reliability_penalty = 100.0 - item["reliability_score"]
        transfer_penalty = item["transfers"] * 2.5
        item["composite_score"] = round(
            0.45 * eta_component
            + 0.35 * item["avg_crowding_index"]
            + 0.20 * reliability_penalty
            + transfer_penalty,
            2,
        )

    if preference == "fastest":
        candidates.sort(
            key=lambda c: (c["total_eta_min"], c["avg_crowding_index"], c["transfers"])
        )
    elif preference == "least_crowded":
        candidates.sort(
            key=lambda c: (
                c["max_crowding_index"],
                c["avg_crowding_index"],
                c["total_eta_min"],
                c["transfers"],
            )
        )
    else:
        candidates.sort(
            key=lambda c: (c["composite_score"], c["total_eta_min"], c["avg_crowding_index"])
        )

    ranked: list[RecommendationOut] = []
    for idx, c in enumerate(candidates[:limit], start=1):
        display_crowding = (
            c["max_crowding_index"] if preference == "least_crowded" else c["avg_crowding_index"]
        )
        rationale = _build_rationale(
            preference=preference,
            itinerary_type=c["itinerary_type"],
            total_eta_min=c["total_eta_min"],
            delay_delta_min=c["delay_delta_min"],
            crowding_index=display_crowding,
            crowding_label=c["crowding_label"],
            transfer_stop_name=c["transfer_stop_name"],
            reliability_score=c["reliability_score"],
        )
        ranked.append(
            RecommendationOut(
                rank=idx,
                itinerary_type=c["itinerary_type"],
                transfers=c["transfers"],
                transfer_stop_id=c["transfer_stop_id"],
                transfer_stop_name=c["transfer_stop_name"],
                transfer_wait_min=c["transfer_wait_min"],
                total_scheduled_min=c["total_scheduled_min"],
                total_eta_min=c["total_eta_min"],
                delay_delta_min=c["delay_delta_min"],
                avg_crowding_index=c["avg_crowding_index"],
                max_crowding_index=c["max_crowding_index"],
                crowding_label=c["crowding_label"],
                reliability_score=c["reliability_score"],
                composite_score=c["composite_score"],
                rationale=rationale,
                legs=c["legs"],
            )
        )

    return RecommendationsResponseOut(
        origin=origin,
        destination=destination,
        preference=preference,
        count=len(ranked),
        recommendations=ranked,
    )
