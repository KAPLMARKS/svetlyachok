from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import Base, BigIntPK, TimestampMixin

if TYPE_CHECKING:
    from app.infrastructure.db.orm.employees import Employee
    from app.infrastructure.db.orm.zones import Zone


class CalibrationWalk(Base, TimestampMixin):
    """Сессия PDR-калибровки одной зоны."""

    __tablename__ = "calibration_walks"

    id: Mapped[BigIntPK]

    zone_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("zones.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Кто запустил walk. Nullable: при удалении сотрудника walk остаётся
    # (PII в координатах нет, данные нужны для радиокарты).
    employee_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("employees.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    # NULL до finish'а — walk ещё в процессе.
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Длина шага в метрах. Реалистично 0.5-1.0; настраивается на старте
    # walk'а через мобильный UI (default 0.7).
    step_length_m: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        server_default=text("0.7"),
    )

    zone: Mapped[Zone] = relationship(foreign_keys=[zone_id])
    employee: Mapped[Employee | None] = relationship(foreign_keys=[employee_id])

    __table_args__ = (
        CheckConstraint(
            "step_length_m > 0 AND step_length_m <= 2.0",
            name="step_length_realistic",
        ),
        CheckConstraint(
            "ended_at IS NULL OR ended_at >= started_at",
            name="ended_after_started",
        ),
        Index(
            "ix_calibration_walks_zone_started",
            "zone_id",
            "started_at",
        ),
    )
