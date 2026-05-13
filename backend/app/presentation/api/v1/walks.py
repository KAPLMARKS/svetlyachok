from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.radiomap.walks import (
    CapturePointCommand,
    CapturePointUseCase,
    FinishWalkCommand,
    FinishWalkUseCase,
    StartWalkCommand,
    StartWalkUseCase,
)
from app.core.logging import get_logger
from app.domain.employees.entities import Employee, Role
from app.domain.radiomap.value_objects import RSSIVector
from app.domain.shared.exceptions import NotFoundError
from app.infrastructure.db.orm.radiomap import Fingerprint as FingerprintORM
from app.infrastructure.db.session import get_session
from app.presentation.dependencies import (
    get_capture_point_use_case,
    get_current_user,
    get_finish_walk_use_case,
    get_start_walk_use_case,
    invalidate_position_classifier_cache,
    require_role,
)
from app.presentation.schemas.walks import (
    CapturePointRequest,
    StartWalkRequest,
    WalkPointResponse,
    WalkResponse,
    WalkWithPointsResponse,
)

log = get_logger(__name__)

router = APIRouter(prefix="/calibration/walks", tags=["calibration-walks"])


def _to_response(walk) -> WalkResponse:  # type: ignore[no-untyped-def]
    return WalkResponse(
        id=walk.id,
        zone_id=walk.zone_id,
        employee_id=walk.employee_id,
        started_at=walk.started_at,
        ended_at=walk.ended_at,
        step_length_m=walk.step_length_m,
        is_finished=walk.is_finished,
    )


@router.post(
    "",
    response_model=WalkResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Запустить PDR walk на зоне",
)
async def start_walk(
    payload: StartWalkRequest,
    current_user: Employee = Depends(get_current_user),
    _admin: Employee = Depends(require_role(Role.ADMIN)),
    use_case: StartWalkUseCase = Depends(get_start_walk_use_case),
) -> WalkResponse:
    walk = await use_case.execute(
        StartWalkCommand(
            zone_id=payload.zone_id,
            employee_id=current_user.id,
            employee_role=current_user.role,
            step_length_m=payload.step_length_m,
        )
    )
    return _to_response(walk)


@router.post(
    "/{walk_id}/points",
    response_model=WalkPointResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Снять fingerprint в текущей точке walk'а",
)
async def capture_point(
    walk_id: int,
    payload: CapturePointRequest,
    current_user: Employee = Depends(get_current_user),
    _admin: Employee = Depends(require_role(Role.ADMIN)),
    use_case: CapturePointUseCase = Depends(get_capture_point_use_case),
) -> WalkPointResponse:
    fp = await use_case.execute(
        CapturePointCommand(
            walk_id=walk_id,
            employee_id=current_user.id,
            employee_role=current_user.role,
            rssi_vector=RSSIVector(payload.rssi_vector),
            x_rel=payload.x_rel,
            y_rel=payload.y_rel,
            captured_at=payload.captured_at,
            device_id=payload.device_id,
        )
    )
    # Калибровочный набор изменился → singleton классификатора инвалидируем,
    # как и в обычном /calibration/points.
    invalidate_position_classifier_cache()
    assert fp.zone_id is not None
    assert fp.x_rel is not None and fp.y_rel is not None and fp.walk_id is not None
    return WalkPointResponse(
        id=fp.id,
        walk_id=fp.walk_id,
        zone_id=fp.zone_id,
        captured_at=fp.captured_at,
        x_rel=fp.x_rel,
        y_rel=fp.y_rel,
    )


@router.post(
    "/{walk_id}/finish",
    response_model=WalkResponse,
    status_code=status.HTTP_200_OK,
    summary="Закрыть walk",
)
async def finish_walk(
    walk_id: int,
    current_user: Employee = Depends(get_current_user),
    _admin: Employee = Depends(require_role(Role.ADMIN)),
    use_case: FinishWalkUseCase = Depends(get_finish_walk_use_case),
) -> WalkResponse:
    walk = await use_case.execute(
        FinishWalkCommand(walk_id=walk_id, employee_role=current_user.role)
    )
    return _to_response(walk)


@router.get(
    "/{walk_id}",
    response_model=WalkWithPointsResponse,
    summary="Walk + его точки для рендера полигона",
)
async def get_walk_with_points(
    walk_id: int,
    _admin: Employee = Depends(require_role(Role.ADMIN)),
    session: AsyncSession = Depends(get_session),
) -> WalkWithPointsResponse:
    from app.infrastructure.db.orm.walks import (
        CalibrationWalk as CalibrationWalkORM,
    )

    walk_orm = (
        await session.execute(
            select(CalibrationWalkORM).where(CalibrationWalkORM.id == walk_id)
        )
    ).scalar_one_or_none()
    if walk_orm is None:
        raise NotFoundError(
            code="walk_not_found", message=f"Walk id={walk_id} не найден"
        )

    pts_stmt = (
        select(FingerprintORM)
        .where(
            and_(
                FingerprintORM.walk_id == walk_id,
                FingerprintORM.x_rel.is_not(None),
            )
        )
        .order_by(FingerprintORM.captured_at.asc())
    )
    pt_rows = (await session.execute(pts_stmt)).scalars().all()

    return WalkWithPointsResponse(
        walk=WalkResponse(
            id=walk_orm.id,
            zone_id=walk_orm.zone_id,
            employee_id=walk_orm.employee_id,
            started_at=walk_orm.started_at,
            ended_at=walk_orm.ended_at,
            step_length_m=walk_orm.step_length_m,
            is_finished=walk_orm.ended_at is not None,
        ),
        points=[
            WalkPointResponse(
                id=p.id,
                walk_id=walk_id,
                zone_id=p.zone_id or 0,
                captured_at=p.captured_at,
                x_rel=p.x_rel or 0.0,
                y_rel=p.y_rel or 0.0,
            )
            for p in pt_rows
        ],
    )


@router.get(
    "",
    response_model=list[WalkResponse],
    summary="Список walk'ов (опционально по зоне)",
)
async def list_walks(
    zone_id: int | None = Query(default=None, gt=0),
    _admin: Employee = Depends(require_role(Role.ADMIN)),
    session: AsyncSession = Depends(get_session),
) -> list[WalkResponse]:
    from app.infrastructure.db.orm.walks import (
        CalibrationWalk as CalibrationWalkORM,
    )

    stmt = select(CalibrationWalkORM).order_by(
        CalibrationWalkORM.started_at.desc()
    )
    if zone_id is not None:
        stmt = stmt.where(CalibrationWalkORM.zone_id == zone_id)
    rows = (await session.execute(stmt)).scalars().all()
    return [
        WalkResponse(
            id=w.id,
            zone_id=w.zone_id,
            employee_id=w.employee_id,
            started_at=w.started_at,
            ended_at=w.ended_at,
            step_length_m=w.step_length_m,
            is_finished=w.ended_at is not None,
        )
        for w in rows
    ]
