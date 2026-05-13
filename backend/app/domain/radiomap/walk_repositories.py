from __future__ import annotations

from builtins import list as List
from typing import Protocol

from app.domain.radiomap.walks import CalibrationWalk


class CalibrationWalkRepository(Protocol):
    """Хранилище сессий PDR-калибровки."""

    async def add(self, walk: CalibrationWalk) -> CalibrationWalk:
        """Создаёт walk с `started_at` уже задано. Возвращает с заполненным id."""
        ...

    async def get_by_id(self, walk_id: int) -> CalibrationWalk | None:
        ...

    async def finish(self, walk_id: int, ended_at: object) -> CalibrationWalk | None:
        """Закрывает walk: ended_at = переданное время. None если не найден."""
        ...

    async def list_for_zone(self, zone_id: int) -> List[CalibrationWalk]:
        """Все walk'и зоны (для рендера или истории), сортировка started_at DESC."""
        ...

    async def latest_for_zone(self, zone_id: int) -> CalibrationWalk | None:
        """Последний (по started_at) walk зоны — то, что отображается на радиокарте."""
        ...
