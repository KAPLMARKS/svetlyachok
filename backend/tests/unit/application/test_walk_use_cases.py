from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.application.radiomap.walks import (
    CapturePointCommand,
    CapturePointUseCase,
    FinishWalkCommand,
    FinishWalkUseCase,
    StartWalkCommand,
    StartWalkUseCase,
)
from app.domain.employees.entities import Role
from app.domain.radiomap.value_objects import RSSIVector
from app.domain.radiomap.walk_repositories import CalibrationWalkRepository
from app.domain.radiomap.walks import CalibrationWalk
from app.domain.shared.exceptions import (
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.domain.zones.entities import Zone, ZoneType
from app.domain.zones.repositories import ZoneRepository
from tests.unit.application.fakes import FakeFingerprintRepository

pytestmark = pytest.mark.unit


class _FakeZoneRepo:
    """Минимальный fake ZoneRepository для walk-тестов."""

    def __init__(self, zones: list[Zone]):
        self._zones = {z.id: z for z in zones}

    async def get_by_id(self, zone_id: int) -> Zone | None:
        return self._zones.get(zone_id)

    async def list(self, limit: int = 50, offset: int = 0) -> list[Zone]:
        return list(self._zones.values())[offset : offset + limit]

    # неиспользуемые методы протокола — заглушки
    async def add(self, *a, **kw):
        raise NotImplementedError

    async def update(self, *a, **kw):
        raise NotImplementedError

    async def delete_by_id(self, *a, **kw):
        raise NotImplementedError

    async def count(self, **kw):
        return len(self._zones)


class _FakeWalkRepo(CalibrationWalkRepository):
    """In-memory walk repository."""

    def __init__(self) -> None:
        self._storage: dict[int, CalibrationWalk] = {}
        self._next_id = 1

    async def add(self, walk: CalibrationWalk) -> CalibrationWalk:
        new_id = self._next_id
        self._next_id += 1
        saved = CalibrationWalk(
            id=new_id,
            zone_id=walk.zone_id,
            employee_id=walk.employee_id,
            started_at=walk.started_at,
            ended_at=walk.ended_at,
            step_length_m=walk.step_length_m,
        )
        self._storage[new_id] = saved
        return saved

    async def get_by_id(self, walk_id: int) -> CalibrationWalk | None:
        return self._storage.get(walk_id)

    async def finish(
        self, walk_id: int, ended_at: object
    ) -> CalibrationWalk | None:
        existing = self._storage.get(walk_id)
        if existing is None:
            return None
        assert isinstance(ended_at, datetime)
        updated = CalibrationWalk(
            id=existing.id,
            zone_id=existing.zone_id,
            employee_id=existing.employee_id,
            started_at=existing.started_at,
            ended_at=ended_at,
            step_length_m=existing.step_length_m,
        )
        self._storage[walk_id] = updated
        return updated

    async def list_for_zone(self, zone_id: int) -> list[CalibrationWalk]:
        return [w for w in self._storage.values() if w.zone_id == zone_id]

    async def latest_for_zone(self, zone_id: int) -> CalibrationWalk | None:
        items = [w for w in self._storage.values() if w.zone_id == zone_id]
        items.sort(key=lambda w: w.started_at, reverse=True)
        return items[0] if items else None


@pytest.fixture
def zone_repo() -> ZoneRepository:
    z = Zone(
        id=1,
        name="Test Zone",
        type=ZoneType.WORKPLACE,
        description=None,
        display_color=None,
    )
    return _FakeZoneRepo([z])  # type: ignore[return-value]


@pytest.fixture
def walk_repo() -> _FakeWalkRepo:
    return _FakeWalkRepo()


@pytest.fixture
def fingerprint_repo() -> FakeFingerprintRepository:
    return FakeFingerprintRepository()


# ─── Happy path ──────────────────────────────────────────────────────────────


async def test_walk_full_happy_path(
    zone_repo: ZoneRepository,
    walk_repo: _FakeWalkRepo,
    fingerprint_repo: FakeFingerprintRepository,
) -> None:
    start_uc = StartWalkUseCase(walk_repo=walk_repo, zone_repo=zone_repo)
    capture_uc = CapturePointUseCase(
        walk_repo=walk_repo, fingerprint_repo=fingerprint_repo
    )
    finish_uc = FinishWalkUseCase(walk_repo=walk_repo)

    # 1. Старт
    walk = await start_uc.execute(
        StartWalkCommand(
            zone_id=1,
            employee_id=42,
            employee_role=Role.ADMIN,
            step_length_m=0.7,
        )
    )
    assert walk.id == 1
    assert walk.zone_id == 1
    assert walk.is_finished is False

    # 2. Захват точки
    fp = await capture_uc.execute(
        CapturePointCommand(
            walk_id=walk.id,
            employee_id=42,
            employee_role=Role.ADMIN,
            rssi_vector=RSSIVector({"AA:BB:CC:DD:EE:01": -50}),
            x_rel=1.4,
            y_rel=2.1,
            captured_at=datetime.now(tz=UTC),
        )
    )
    assert fp.zone_id == 1
    assert fp.x_rel == 1.4
    assert fp.y_rel == 2.1
    assert fp.walk_id == walk.id
    assert fp.is_calibration is True

    # 3. Финиш
    finished = await finish_uc.execute(
        FinishWalkCommand(walk_id=walk.id, employee_role=Role.ADMIN)
    )
    assert finished.is_finished is True
    assert finished.ended_at is not None


# ─── Negative paths ──────────────────────────────────────────────────────────


async def test_start_walk_employee_role_forbidden(
    zone_repo: ZoneRepository, walk_repo: _FakeWalkRepo
) -> None:
    uc = StartWalkUseCase(walk_repo=walk_repo, zone_repo=zone_repo)
    with pytest.raises(ForbiddenError) as exc:
        await uc.execute(
            StartWalkCommand(
                zone_id=1, employee_id=99, employee_role=Role.EMPLOYEE
            )
        )
    assert exc.value.code == "walk_admin_only"


async def test_start_walk_unknown_zone(
    zone_repo: ZoneRepository, walk_repo: _FakeWalkRepo
) -> None:
    uc = StartWalkUseCase(walk_repo=walk_repo, zone_repo=zone_repo)
    with pytest.raises(NotFoundError) as exc:
        await uc.execute(
            StartWalkCommand(
                zone_id=999, employee_id=42, employee_role=Role.ADMIN
            )
        )
    assert exc.value.code == "zone_not_found"


async def test_capture_after_finish_rejected(
    zone_repo: ZoneRepository,
    walk_repo: _FakeWalkRepo,
    fingerprint_repo: FakeFingerprintRepository,
) -> None:
    start_uc = StartWalkUseCase(walk_repo=walk_repo, zone_repo=zone_repo)
    finish_uc = FinishWalkUseCase(walk_repo=walk_repo)
    capture_uc = CapturePointUseCase(
        walk_repo=walk_repo, fingerprint_repo=fingerprint_repo
    )

    walk = await start_uc.execute(
        StartWalkCommand(
            zone_id=1, employee_id=42, employee_role=Role.ADMIN
        )
    )
    await finish_uc.execute(
        FinishWalkCommand(walk_id=walk.id, employee_role=Role.ADMIN)
    )

    with pytest.raises(ValidationError) as exc:
        await capture_uc.execute(
            CapturePointCommand(
                walk_id=walk.id,
                employee_id=42,
                employee_role=Role.ADMIN,
                rssi_vector=RSSIVector({"AA:BB:CC:DD:EE:01": -50}),
                x_rel=0.0,
                y_rel=0.0,
                captured_at=datetime.now(tz=UTC),
            )
        )
    assert exc.value.code == "walk_already_finished"


async def test_finish_unknown_walk_not_found(walk_repo: _FakeWalkRepo) -> None:
    uc = FinishWalkUseCase(walk_repo=walk_repo)
    with pytest.raises(NotFoundError) as exc:
        await uc.execute(
            FinishWalkCommand(walk_id=999, employee_role=Role.ADMIN)
        )
    assert exc.value.code == "walk_not_found"


# ─── CalibrationWalk domain validation ───────────────────────────────────────


def test_walk_step_length_out_of_range_raises() -> None:
    with pytest.raises(ValidationError) as exc:
        CalibrationWalk(
            id=0,
            zone_id=1,
            employee_id=None,
            started_at=datetime.now(tz=UTC),
            ended_at=None,
            step_length_m=2.5,  # больше потолка
        )
    assert exc.value.code == "step_length_out_of_range"


def test_walk_ended_before_started_raises() -> None:
    started = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    with pytest.raises(ValidationError) as exc:
        CalibrationWalk(
            id=0,
            zone_id=1,
            employee_id=None,
            started_at=started,
            ended_at=datetime(2026, 1, 1, 11, 0, tzinfo=UTC),
            step_length_m=0.7,
        )
    assert exc.value.code == "ended_at_before_started_at"
