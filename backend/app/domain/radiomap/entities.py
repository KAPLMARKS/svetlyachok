from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime

from app.domain.radiomap.value_objects import RSSIVector
from app.domain.shared.exceptions import ValidationError


@dataclass(frozen=True)
class Fingerprint:
    """RSSI-радиоотпечаток.

    Два режима:

    - **Калибровочный** (`is_calibration=True`): эталонная точка от
      admin'а. ОБЯЗАН иметь `zone_id` (зеркалит DB CHECK
      calibration_requires_zone).
    - **Live** (`is_calibration=False`): замер с устройства сотрудника.
      `zone_id` может быть `None` до классификации.

    Frozen — после создания не мутируется; обновление через
    `with_zone` или `replace`.
    """

    id: int
    employee_id: int | None
    zone_id: int | None
    is_calibration: bool
    captured_at: datetime
    device_id: str | None
    rssi_vector: RSSIVector
    sample_count: int
    # Координаты в локальной системе walk'а (метры). Заполняются только
    # для отпечатков, снятых во время «прохода по периметру» в режиме
    # PDR-калибровки. Origin (0, 0) — точка старта walk'а; +x = магнитный
    # восток, +y = магнитный север (расчёт по rotation_vector). Старые
    # калибровочные точки (без walk'а) остаются с None — это OK,
    # классификаторы не используют (x, y), только RSSI-вектор.
    x_rel: float | None = None
    y_rel: float | None = None
    walk_id: int | None = None

    def __post_init__(self) -> None:
        # Доменный инвариант — зеркалит CHECK calibration_requires_zone
        # в БД. Реализация repository тоже его проверит, но domain
        # ловит раньше — улучшая сообщение об ошибке.
        if self.is_calibration and self.zone_id is None:
            raise ValidationError(
                code="calibration_requires_zone",
                message="Калибровочный отпечаток обязан быть привязан к зоне",
            )
        if self.sample_count < 1:
            raise ValidationError(
                code="sample_count_must_be_positive",
                message=f"sample_count должен быть >= 1, получено {self.sample_count}",
            )
        if self.captured_at.tzinfo is None:
            raise ValidationError(
                code="captured_at_must_be_timezone_aware",
                message="captured_at обязан быть timezone-aware (предпочтительно UTC)",
            )

    def with_zone(self, zone_id: int | None) -> Fingerprint:
        """Возвращает копию с обновлённым `zone_id` (например, после
        классификации live-отпечатка)."""
        return replace(self, zone_id=zone_id)
