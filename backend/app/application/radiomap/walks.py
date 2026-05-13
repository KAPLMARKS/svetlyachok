from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from app.core.logging import get_logger
from app.domain.employees.entities import Role
from app.domain.radiomap.entities import Fingerprint
from app.domain.radiomap.repositories import FingerprintRepository
from app.domain.radiomap.value_objects import RSSIVector
from app.domain.radiomap.walk_repositories import CalibrationWalkRepository
from app.domain.radiomap.walks import CalibrationWalk
from app.domain.shared.exceptions import ForbiddenError, NotFoundError, ValidationError
from app.domain.zones.repositories import ZoneRepository

log = get_logger(__name__)


# ─── Start ────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class StartWalkCommand:
    zone_id: int
    employee_id: int
    employee_role: Role
    step_length_m: float = 0.7


class StartWalkUseCase:
    def __init__(
        self,
        walk_repo: CalibrationWalkRepository,
        zone_repo: ZoneRepository,
    ) -> None:
        self._walk_repo = walk_repo
        self._zone_repo = zone_repo

    async def execute(self, cmd: StartWalkCommand) -> CalibrationWalk:
        if cmd.employee_role is not Role.ADMIN:
            raise ForbiddenError(
                code="walk_admin_only",
                message="Запускать PDR-walk может только администратор.",
            )

        zone = await self._zone_repo.get_by_id(cmd.zone_id)
        if zone is None:
            raise NotFoundError(
                code="zone_not_found",
                message=f"Зона id={cmd.zone_id} не найдена",
            )

        walk = CalibrationWalk(
            id=0,
            zone_id=cmd.zone_id,
            employee_id=cmd.employee_id,
            started_at=datetime.now(tz=UTC),
            ended_at=None,
            step_length_m=cmd.step_length_m,
        )
        saved = await self._walk_repo.add(walk)
        log.info(
            "[walk.start] done",
            walk_id=saved.id,
            zone_id=saved.zone_id,
            employee_id=cmd.employee_id,
            step_length_m=saved.step_length_m,
        )
        return saved


# ─── Capture Point ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class CapturePointCommand:
    walk_id: int
    employee_id: int
    employee_role: Role
    rssi_vector: RSSIVector
    x_rel: float
    y_rel: float
    captured_at: datetime
    device_id: str | None = None


class CapturePointUseCase:
    def __init__(
        self,
        walk_repo: CalibrationWalkRepository,
        fingerprint_repo: FingerprintRepository,
    ) -> None:
        self._walk_repo = walk_repo
        self._fingerprint_repo = fingerprint_repo

    async def execute(self, cmd: CapturePointCommand) -> Fingerprint:
        if cmd.employee_role is not Role.ADMIN:
            raise ForbiddenError(
                code="walk_admin_only",
                message="Снимать точки PDR-walk'а может только администратор.",
            )

        walk = await self._walk_repo.get_by_id(cmd.walk_id)
        if walk is None:
            raise NotFoundError(
                code="walk_not_found",
                message=f"Walk id={cmd.walk_id} не найден",
            )
        if walk.is_finished:
            raise ValidationError(
                code="walk_already_finished",
                message=f"Walk id={cmd.walk_id} уже завершён, точки не принимаются.",
            )

        fp = Fingerprint(
            id=0,
            employee_id=cmd.employee_id,
            zone_id=walk.zone_id,
            is_calibration=True,
            captured_at=cmd.captured_at,
            device_id=cmd.device_id,
            rssi_vector=cmd.rssi_vector,
            sample_count=1,
            x_rel=cmd.x_rel,
            y_rel=cmd.y_rel,
            walk_id=walk.id,
        )
        saved = await self._fingerprint_repo.add(fp)
        log.info(
            "[walk.capture_point] done",
            walk_id=walk.id,
            fingerprint_id=saved.id,
            x_rel=cmd.x_rel,
            y_rel=cmd.y_rel,
            ap_count=len(cmd.rssi_vector),
        )
        return saved


# ─── Finish ───────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class FinishWalkCommand:
    walk_id: int
    employee_role: Role


class FinishWalkUseCase:
    def __init__(self, walk_repo: CalibrationWalkRepository) -> None:
        self._walk_repo = walk_repo

    async def execute(self, cmd: FinishWalkCommand) -> CalibrationWalk:
        if cmd.employee_role is not Role.ADMIN:
            raise ForbiddenError(
                code="walk_admin_only",
                message="Закрывать PDR-walk может только администратор.",
            )

        finished = await self._walk_repo.finish(cmd.walk_id, datetime.now(tz=UTC))
        if finished is None:
            raise NotFoundError(
                code="walk_not_found",
                message=f"Walk id={cmd.walk_id} не найден",
            )
        log.info("[walk.finish] done", walk_id=cmd.walk_id)
        return finished
