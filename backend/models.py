"""Pydantic models and domain constants for the Passenger Experience platform."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

VALID_MODES = ("bus", "metro")
VALID_PREFERENCES = ("fastest", "least_crowded", "balanced")
VALID_FEEDBACK_TAGS = (
    "crowding",
    "delay",
    "missed_transfer",
    "info_accuracy",
    "cleanliness",
    "ac_ventilation",
    "accessibility",
)

ON_TIME_MIN_DELAY_MIN = -1.0
ON_TIME_MAX_DELAY_MIN = 3.0


class StopOut(BaseModel):
    stop_id: str
    name: str
    zone: str
    hub_flag: bool


class RouteSummaryOut(BaseModel):
    route_id: str
    name: str
    mode: Literal["bus", "metro"]
    color: str
    scheduled_headway_min: float
    vehicle_capacity: int
    stop_count: int
    mean_delay_min: float
    otp_pct: float
    crowding_index: float
    crowding_label: str


class RouteStopTelemetryOut(BaseModel):
    stop_id: str
    stop_name: str
    zone: str
    hub_flag: bool
    stop_order: int
    segment_minutes_from_prev: float
    latest_vehicle_id: str | None = None
    scheduled_time: str | None = None
    latest_delay_min: float
    estimated_arrival_offset_min: float
    crowding_index: float
    crowding_label: str
    actual_headway_min: float
    scheduled_headway_min: float
    recorded_at: str | None = None


class RouteTelemetryDetailOut(BaseModel):
    route_id: str
    route_name: str
    mode: Literal["bus", "metro"]
    color: str
    vehicle_capacity: int
    scheduled_headway_min: float
    stops: list[RouteStopTelemetryOut]


class TelemetryCreate(BaseModel):
    route_id: str = Field(..., min_length=1, max_length=20)
    stop_id: str = Field(..., min_length=1, max_length=20)
    vehicle_id: str = Field(..., min_length=2, max_length=32)
    scheduled_time: str = Field(..., pattern=r"^\d{2}:\d{2}$")
    delay_min: float = Field(..., ge=-15.0, le=180.0)
    actual_headway_min: float = Field(..., gt=0.0, le=180.0)
    scheduled_headway_min: float = Field(..., gt=0.0, le=180.0)
    passenger_load: int = Field(..., ge=0, le=1000)
    vehicle_capacity: int = Field(..., gt=0, le=1000)
    recorded_at: str | None = None

    @field_validator("route_id", "stop_id", "vehicle_id")
    @classmethod
    def strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank")
        return cleaned


class TelemetryRecordOut(BaseModel):
    id: int
    route_id: str
    stop_id: str
    vehicle_id: str
    scheduled_time: str
    delay_min: float
    actual_headway_min: float
    scheduled_headway_min: float
    passenger_load: int
    vehicle_capacity: int
    crowding_index: float
    crowding_label: str
    recorded_at: str


class RouteKpiOut(BaseModel):
    route_id: str
    route_name: str
    mode: Literal["bus", "metro"]
    color: str
    observations: int
    otp_pct: float
    mean_delay_min: float
    headway_irregularity_min: float
    crowding_index: float
    crowding_label: str
    comfort_ontime_pct: float


class KpiScorecardOut(BaseModel):
    filter_mode: str | None = None
    filter_route_id: str | None = None
    total_observations: int
    otp_pct: float
    mean_delay_min: float
    headway_irregularity_min: float
    crowding_index: float
    crowding_label: str
    comfort_ontime_pct: float
    routes: list[RouteKpiOut]


class ItineraryLegOut(BaseModel):
    route_id: str
    route_name: str
    mode: Literal["bus", "metro"]
    color: str
    from_stop_id: str
    from_stop_name: str
    to_stop_id: str
    to_stop_name: str
    stops_count: int
    scheduled_min: float
    delay_min: float
    eta_min: float
    crowding_index: float
    crowding_label: str
    otp_pct: float


class RecommendationOut(BaseModel):
    rank: int
    itinerary_type: Literal["direct", "transfer"]
    transfers: int
    transfer_stop_id: str | None = None
    transfer_stop_name: str | None = None
    transfer_wait_min: float
    total_scheduled_min: float
    total_eta_min: float
    delay_delta_min: float
    avg_crowding_index: float
    max_crowding_index: float
    crowding_label: str
    reliability_score: float
    composite_score: float
    rationale: str
    legs: list[ItineraryLegOut]


class RecommendationsResponseOut(BaseModel):
    origin: StopOut
    destination: StopOut
    preference: Literal["fastest", "least_crowded", "balanced"]
    count: int
    recommendations: list[RecommendationOut]


class FeedbackCreate(BaseModel):
    route_id: str = Field(..., min_length=1, max_length=20)
    rating: int = Field(..., ge=1, le=5)
    tags: list[str] = Field(..., min_length=1, max_length=5)
    comment: str = Field(..., min_length=3, max_length=500)

    @field_validator("route_id", "comment")
    @classmethod
    def clean_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Text field cannot be blank")
        return cleaned

    @field_validator("comment")
    @classmethod
    def validate_comment_length(cls, value: str) -> str:
        if len(value) < 3:
            raise ValueError("Comment must be at least 3 non-whitespace characters")
        return value

    @field_validator("tags")
    @classmethod
    def validate_tags(cls, value: list[str]) -> list[str]:
        normalized: list[str] = []
        seen: set[str] = set()
        for raw_tag in value:
            tag = raw_tag.strip().lower()
            if tag not in VALID_FEEDBACK_TAGS:
                raise ValueError(
                    f"Unsupported tag '{raw_tag}'. Allowed tags: {', '.join(VALID_FEEDBACK_TAGS)}"
                )
            if tag not in seen:
                seen.add(tag)
                normalized.append(tag)
        if not normalized:
            raise ValueError("At least one valid pain-point tag is required")
        return normalized


class FeedbackOut(BaseModel):
    id: int
    route_id: str
    route_name: str
    mode: Literal["bus", "metro"]
    rating: int
    tags: list[str]
    comment: str
    created_at: str


class TagAggregationOut(BaseModel):
    tag: str
    count: int
    share_pct: float
    avg_rating: float


class FeedbackSummaryOut(BaseModel):
    total_feedback: int
    avg_rating: float
    tag_aggregations: list[TagAggregationOut]
    items: list[FeedbackOut]


class HealthOut(BaseModel):
    status: str
    database_connected: bool
    stops_count: int
    routes_count: int
    telemetry_count: int
    feedback_count: int
