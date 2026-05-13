from __future__ import annotations

from builtins import list as List
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.domain.radiomap.walk_repositories import CalibrationWalkRepository
from app.domain.radiomap.walks import CalibrationWalk
from app.infrastructure.db.orm.walks import CalibrationWalk as CalibrationWalkORM

log = get_logger(__name__)


class SqlAlchemyCalibrationWalkRepository(CalibrationWalkRepository):
    """Async-репозиторий PDR-walk'ов."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, walk: CalibrationWalk) -> CalibrationWalk:
        log.debug("[walks.repo.add] start", zone_id=walk.zone_id)
        orm = CalibrationWalkORM(
            zone_id=walk.zone_id,
            employee_id=walk.employee_id,
            started_at=walk.started_at,
            ended_at=walk.ended_at,
            step_length_m=walk.step_length_m,
        )
        self._session.add(orm)
        await self._session.flush()
        await self._session.refresh(orm)
        result = self._to_domain(orm)
        log.info("[walks.repo.add] done", walk_id=result.id, zone_id=result.zone_id)
        return result

    async def get_by_id(self, walk_id: int) -> CalibrationWalk | None:
        stmt = select(CalibrationWalkORM).where(CalibrationWalkORM.id == walk_id)
        orm = (await self._session.execute(stmt)).scalar_one_or_none()
        return self._to_domain(orm) if orm is not None else None

    async def finish(
        self, walk_id: int, ended_at: object
    ) -> CalibrationWalk | None:
        if not isinstance(ended_at, datetime):
            raise TypeError("ended_at must be datetime")
        stmt = select(CalibrationWalkORM).where(CalibrationWalkORM.id == walk_id)
        orm = (await self._session.execute(stmt)).scalar_one_or_none()
        if orm is None:
            return None
        orm.ended_at = ended_at
        await self._session.flush()
        await self._session.refresh(orm)
        log.info("[walks.repo.finish] done", walk_id=walk_id)
        return self._to_domain(orm)

    async def list_for_zone(self, zone_id: int) -> List[CalibrationWalk]:
        stmt = (
            select(CalibrationWalkORM)
            .where(CalibrationWalkORM.zone_id == zone_id)
            .order_by(CalibrationWalkORM.started_at.desc())
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [self._to_domain(orm) for orm in rows]

    async def latest_for_zone(self, zone_id: int) -> CalibrationWalk | None:
        stmt = (
            select(CalibrationWalkORM)
            .where(CalibrationWalkORM.zone_id == zone_id)
            .order_by(CalibrationWalkORM.started_at.desc())
            .limit(1)
        )
        orm = (await self._session.execute(stmt)).scalar_one_or_none()
        return self._to_domain(orm) if orm is not None else None

    @staticmethod
    def _to_domain(orm: CalibrationWalkORM) -> CalibrationWalk:
        return CalibrationWalk(
            id=orm.id,
            zone_id=orm.zone_id,
            employee_id=orm.employee_id,
            started_at=orm.started_at,
            ended_at=orm.ended_at,
            step_length_m=orm.step_length_m,
        )
