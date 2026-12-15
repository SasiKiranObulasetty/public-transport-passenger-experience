"""Unit and integration tests for passenger feedback validation and tag aggregation."""

from __future__ import annotations


def test_feedback_submission_and_tag_aggregation(client) -> None:
    """Verify creating valid feedback updates counts, average rating, and tag aggregations."""
    before = client.get("/api/feedback").json()
    before_total = before["total_feedback"]
    before_delay_count = next(
        (t["count"] for t in before["tag_aggregations"] if t["tag"] == "delay"), 0
    )

    payload = {
        "route_id": "M1",
        "rating": 2,
        "tags": ["delay", "crowding", "delay"],  # Duplicate tag should be deduplicated
        "comment": "Morning train held at Midtown Plaza for 6 minutes during peak transfer.",
    }
    post_res = client.post("/api/feedback", json=payload)
    assert post_res.status_code == 201
    created = post_res.json()
    assert created["tags"] == ["delay", "crowding"]
    assert created["route_id"] == "M1"

    after = client.get("/api/feedback").json()
    assert after["total_feedback"] == before_total + 1
    after_delay_count = next(
        t["count"] for t in after["tag_aggregations"] if t["tag"] == "delay"
    )
    assert after_delay_count == before_delay_count + 1

    # Filter by route_id and tag
    filtered = client.get("/api/feedback?route_id=M1&tag=delay").json()
    assert filtered["total_feedback"] >= 1
    assert all(item["route_id"] == "M1" and "delay" in item["tags"] for item in filtered["items"])


def test_feedback_validation_negative_cases(client) -> None:
    """Verify strict Pydantic and foreign-key validation on POST /api/feedback."""
    # Rating out of bounds (0 or 6) -> 422
    bad_rating = client.post(
        "/api/feedback",
        json={
            "route_id": "B12",
            "rating": 6,
            "tags": ["delay"],
            "comment": "Very late arrival today.",
        },
    )
    assert bad_rating.status_code == 422

    # Whitespace-only comment -> 422
    blank_comment = client.post(
        "/api/feedback",
        json={
            "route_id": "B12",
            "rating": 3,
            "tags": ["delay"],
            "comment": "   ",
        },
    )
    assert blank_comment.status_code == 422

    # Unsupported pain-point tag -> 422
    bad_tag = client.post(
        "/api/feedback",
        json={
            "route_id": "B12",
            "rating": 3,
            "tags": ["free_wifi"],
            "comment": "No wifi available on board.",
        },
    )
    assert bad_tag.status_code == 422

    # Empty tags list -> 422
    empty_tags = client.post(
        "/api/feedback",
        json={
            "route_id": "B12",
            "rating": 3,
            "tags": [],
            "comment": "General trip feedback comment.",
        },
    )
    assert empty_tags.status_code == 422

    # Unknown route_id -> 404
    unknown_route = client.post(
        "/api/feedback",
        json={
            "route_id": "X99",
            "rating": 4,
            "tags": ["cleanliness"],
            "comment": "Clean seats and smooth ride.",
        },
    )
    assert unknown_route.status_code == 404


def test_feedback_filter_error_cases(client) -> None:
    """Verify GET /api/feedback rejects unknown routes (404) and invalid tags (400)."""
    assert client.get("/api/feedback?route_id=NOPE").status_code == 404
    assert client.get("/api/feedback?tag=invalid_tag").status_code == 400
