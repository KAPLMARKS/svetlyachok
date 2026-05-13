"""add calibration_walks table and PDR coordinates on fingerprints

Revision ID: 0003
Revises: 0002
Create Date: 2026-05-05 21:00:00.000000

Добавляет инфраструктуру PDR-калибровки (Pedestrian Dead Reckoning):

1. **Новая таблица `calibration_walks`** — сессия «прохода по периметру
   зоны». Хранит zone_id, employee_id, started_at, ended_at, step_length_m.
   Отдельные точки walk'а лежат в `fingerprints` (см. ниже).

2. **Расширение `fingerprints`** — добавляются 3 nullable колонки:
   - `x_rel REAL` — координата X в локальной системе walk'а (метры)
   - `y_rel REAL` — координата Y
   - `walk_id BIGINT FK calibration_walks(id) ON DELETE SET NULL`

   Старые калибровочные точки (без walk'а) остаются с NULL — это OK,
   ML-классификаторы не используют (x, y), только RSSI-вектор. Радиокарта
   рисует периметр только для зон, у которых есть walk-точки с
   координатами.

3. **CHECK constraint** на парность `x_rel`/`y_rel`: оба NULL или оба заданы.

Обратная совместимость: миграция чисто аддитивная. Ни одна существующая
запись не теряется, ни один старый запрос не ломается.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ─── calibration_walks table ──────────────────────────────────────
    op.create_table(
        "calibration_walks",
        sa.Column(
            "id",
            sa.BigInteger(),
            sa.Identity(always=False),
            primary_key=True,
        ),
        sa.Column(
            "zone_id",
            sa.BigInteger(),
            sa.ForeignKey("zones.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "employee_id",
            sa.BigInteger(),
            sa.ForeignKey("employees.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "step_length_m",
            sa.Float(),
            nullable=False,
            server_default=sa.text("0.7"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "step_length_m > 0 AND step_length_m <= 2.0",
            name="step_length_realistic",
        ),
        sa.CheckConstraint(
            "ended_at IS NULL OR ended_at >= started_at",
            name="ended_after_started",
        ),
    )
    op.create_index(
        "ix_calibration_walks_zone_id",
        "calibration_walks",
        ["zone_id"],
    )
    op.create_index(
        "ix_calibration_walks_employee_id",
        "calibration_walks",
        ["employee_id"],
    )
    op.create_index(
        "ix_calibration_walks_zone_started",
        "calibration_walks",
        ["zone_id", "started_at"],
    )

    # ─── fingerprints: PDR coords + walk_id ───────────────────────────
    op.add_column(
        "fingerprints",
        sa.Column("x_rel", sa.Float(), nullable=True),
    )
    op.add_column(
        "fingerprints",
        sa.Column("y_rel", sa.Float(), nullable=True),
    )
    op.add_column(
        "fingerprints",
        sa.Column(
            "walk_id",
            sa.BigInteger(),
            sa.ForeignKey("calibration_walks.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_fingerprints_walk_id",
        "fingerprints",
        ["walk_id"],
    )
    op.create_check_constraint(
        "xy_rel_pair",
        "fingerprints",
        "(x_rel IS NULL) = (y_rel IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("xy_rel_pair", "fingerprints", type_="check")
    op.drop_index("ix_fingerprints_walk_id", table_name="fingerprints")
    op.drop_column("fingerprints", "walk_id")
    op.drop_column("fingerprints", "y_rel")
    op.drop_column("fingerprints", "x_rel")

    op.drop_index(
        "ix_calibration_walks_zone_started",
        table_name="calibration_walks",
    )
    op.drop_index(
        "ix_calibration_walks_employee_id",
        table_name="calibration_walks",
    )
    op.drop_index(
        "ix_calibration_walks_zone_id",
        table_name="calibration_walks",
    )
    op.drop_table("calibration_walks")
