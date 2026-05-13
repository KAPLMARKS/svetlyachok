from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.domain.radiomap.walks import CalibrationWalk
from app.domain.shared.exceptions import ValidationError

pytestmark = pytest.mark.unit


def _now() -> datetime:
    return datetime.now(tz=UTC)


def test_walk_basic_construction() -> None:
    walk = CalibrationWalk(
        id=1,
        zone_id=10,
        employee_id=5,
        started_at=_now(),
        ended_at=None,
        step_length_m=0.7,
    )
    assert walk.is_finished is False
    assert walk.step_length_m == 0.7


def test_walk_is_finished_when_ended_at_set() -> None:
    started = _now()
    walk = CalibrationWalk(
        id=1,
        zone_id=10,
        employee_id=5,
        started_at=started,
        ended_at=started + timedelta(minutes=1),
        step_length_m=0.7,
    )
    assert walk.is_finished is True


def test_walk_naive_started_at_rejected() -> None:
    with pytest.raises(ValidationError) as exc:
        CalibrationWalk(
            id=1,
            zone_id=10,
            employee_id=None,
            started_at=datetime(2026, 1, 1, 0, 0, 0),  # naive
            ended_at=None,
            step_length_m=0.7,
        )
    assert exc.value.code == "started_at_must_be_timezone_aware"


def test_walk_ended_before_started_rejected() -> None:
    started = _now()
    with pytest.raises(ValidationError) as exc:
        CalibrationWalk(
            id=1,
            zone_id=10,
            employee_id=None,
            started_at=started,
            ended_at=started - timedelta(seconds=1),
            step_length_m=0.7,
        )
    assert exc.value.code == "ended_at_before_started_at"


@pytest.mark.parametrize("invalid_step", [0.0, -0.5, 2.5, 100.0])
def test_walk_step_length_out_of_range_rejected(invalid_step: float) -> None:
    with pytest.raises(ValidationError) as exc:
        CalibrationWalk(
            id=1,
            zone_id=10,
            employee_id=None,
            started_at=_now(),
            ended_at=None,
            step_length_m=invalid_step,
        )
    assert exc.value.code == "step_length_out_of_range"


@pytest.mark.parametrize("valid_step", [0.5, 0.7, 1.0, 1.5, 2.0])
def test_walk_step_length_valid(valid_step: float) -> None:
    walk = CalibrationWalk(
        id=1,
        zone_id=10,
        employee_id=None,
        started_at=_now(),
        ended_at=None,
        step_length_m=valid_step,
    )
    assert walk.step_length_m == valid_step


def test_walk_frozen_dataclass() -> None:
    walk = CalibrationWalk(
        id=1,
        zone_id=10,
        employee_id=None,
        started_at=_now(),
        ended_at=None,
        step_length_m=0.7,
    )
    with pytest.raises(Exception):
        walk.zone_id = 99  # type: ignore[misc]
