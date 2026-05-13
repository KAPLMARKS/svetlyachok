from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.domain.shared.exceptions import ValidationError


@dataclass(frozen=True)
class CalibrationWalk:
    """Проход по периметру зоны для PDR-калибровки.

    Frozen — после создания не мутируется. Завершение walk'а через
    `with_finished()`.
    """

    id: int
    zone_id: int
    employee_id: int | None
    started_at: datetime
    ended_at: datetime | None
    step_length_m: float

    def __post_init__(self) -> None:
        if self.started_at.tzinfo is None:
            raise ValidationError(
                code="started_at_must_be_timezone_aware",
                message="started_at обязан быть timezone-aware (UTC)",
            )
        if self.ended_at is not None and self.ended_at.tzinfo is None:
            raise ValidationError(
                code="ended_at_must_be_timezone_aware",
                message="ended_at обязан быть timezone-aware (UTC)",
            )
        if self.ended_at is not None and self.ended_at < self.started_at:
            raise ValidationError(
                code="ended_at_before_started_at",
                message="ended_at не может быть раньше started_at",
            )
        # Длина шага вне диапазона физически возможного — индикатор бага.
        if self.step_length_m <= 0 or self.step_length_m > 2.0:
            raise ValidationError(
                code="step_length_out_of_range",
                message=(
                    f"step_length_m={self.step_length_m}: ожидается (0, 2.0]. "
                    "Реалистичный диапазон — 0.5-1.0 м."
                ),
            )

    @property
    def is_finished(self) -> bool:
        return self.ended_at is not None
