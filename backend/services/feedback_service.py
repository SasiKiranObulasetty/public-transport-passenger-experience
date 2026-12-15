"""Passenger feedback persistence and pain-point tag aggregation service."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.db import get_connection
from backend.models import (
    VALID_FEEDBACK_TAGS,
    FeedbackCreate,
    FeedbackOut,
    FeedbackSummaryOut,
    TagAggregationOut,
)


def list_feedback(
    route_id: str | None = None,
    tag: str | None = None,
    db_path: Path | str | None = None,
) -> FeedbackSummaryOut:
    """Return filtered passenger feedback items and pain-point tag aggregations."""
    normalized_tag: str | None = None
    if tag is not None:
        normalized_tag = tag.strip().lower()
        if normalized_tag not in VALID_FEEDBACK_TAGS:
            raise ValueError(
                f"Unsupported tag '{tag}'. Allowed tags: {', '.join(VALID_FEEDBACK_TAGS)}"
            )

    with get_connection(db_path) as conn:
        if route_id is not None:
            exists = conn.execute(
                "SELECT 1 FROM routes WHERE route_id = ?", (route_id,)
            ).fetchone()
            if not exists:
                raise LookupError(f"Route '{route_id}' not found")

        query = """
            SELECT
                f.id,
                f.route_id,
                r.name AS route_name,
                r.mode,
                f.rating,
                f.tags_json,
                f.comment,
                f.created_at
            FROM feedback f
            JOIN routes r ON r.route_id = f.route_id
            WHERE 1=1
        """
        params: list[Any] = []
        if route_id is not None:
            query += " AND f.route_id = ?"
            params.append(route_id)
        query += " ORDER BY f.id DESC"

        rows = conn.execute(query, params).fetchall()

    items: list[FeedbackOut] = []
    for row in rows:
        tags = json.loads(row["tags_json"])
        if normalized_tag is not None and normalized_tag not in tags:
            continue
        items.append(
            FeedbackOut(
                id=int(row["id"]),
                route_id=row["route_id"],
                route_name=row["route_name"],
                mode=row["mode"],
                rating=int(row["rating"]),
                tags=tags,
                comment=row["comment"],
                created_at=row["created_at"],
            )
        )

    total = len(items)
    avg_rating = round(sum(i.rating for i in items) / total, 2) if total > 0 else 0.0

    tag_stats: dict[str, list[int]] = {}
    for item in items:
        for t in item.tags:
            tag_stats.setdefault(t, []).append(item.rating)

    aggregations = [
        TagAggregationOut(
            tag=t_name,
            count=len(ratings),
            share_pct=round((len(ratings) / total) * 100.0, 1) if total > 0 else 0.0,
            avg_rating=round(sum(ratings) / len(ratings), 2),
        )
        for t_name, ratings in tag_stats.items()
    ]
    aggregations.sort(key=lambda a: (-a.count, a.tag))

    return FeedbackSummaryOut(
        total_feedback=total,
        avg_rating=avg_rating,
        tag_aggregations=aggregations,
        items=items,
    )


def create_feedback(
    payload: FeedbackCreate, db_path: Path | str | None = None
) -> FeedbackOut:
    """Persist validated passenger feedback linked to an existing transit route."""
    created_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    with get_connection(db_path) as conn:
        route_row = conn.execute(
            "SELECT route_id, name, mode FROM routes WHERE route_id = ?",
            (payload.route_id,),
        ).fetchone()
        if not route_row:
            raise LookupError(f"Route '{payload.route_id}' not found")

        cursor = conn.execute(
            """
            INSERT INTO feedback (route_id, rating, tags_json, comment, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                payload.route_id,
                payload.rating,
                json.dumps(payload.tags),
                payload.comment,
                created_at,
            ),
        )
        new_id = int(cursor.lastrowid)

    return FeedbackOut(
        id=new_id,
        route_id=route_row["route_id"],
        route_name=route_row["name"],
        mode=route_row["mode"],
        rating=payload.rating,
        tags=payload.tags,
        comment=payload.comment,
        created_at=created_at,
    )
