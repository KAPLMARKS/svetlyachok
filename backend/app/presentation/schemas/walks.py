from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class StartWalkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    zone_id: int = Field(gt=0)
    step_length_m: float = Field(default=0.7, gt=0.0, le=2.0)


class WalkResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    zone_id: int
    employee_id: int | None
    started_at: datetime
    ended_at: datetime | None
    step_length_m: float
    is_finished: bool


_RSSI_VECTOR_FIELD = Annotated[
    dict[str, int],
    Field(min_length=1, max_length=200),
]


class CapturePointRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rssi_vector: _RSSI_VECTOR_FIELD
    x_rel: float = Field(
        description="Координата X в метрах относительно точки старта walk'а.",
    )
    y_rel: float
    captured_at: datetime
    device_id: str | None = Field(default=None, max_length=64)


class WalkPointResponse(BaseModel):
    """Точка walk'а (= fingerprint с координатами)."""

    model_config = ConfigDict(extra="forbid")

    id: int
    walk_id: int
    zone_id: int
    captured_at: datetime
    x_rel: float
    y_rel: float


class WalkWithPointsResponse(BaseModel):
    """Walk + его точки в порядке captured_at для рендера полигона."""

    model_config = ConfigDict(extra="forbid")

    walk: WalkResponse
    points: list[WalkPointResponse]
