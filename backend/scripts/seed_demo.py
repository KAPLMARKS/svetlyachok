from __future__ import annotations

import asyncio
import random
import sys
from datetime import UTC, datetime, time, timedelta
from urllib.parse import urlparse

from sqlalchemy import select

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.infrastructure.auth import BcryptPasswordHasher
from app.infrastructure.db.orm import (
    AttendanceLog,
    AttendanceStatus,
    CalibrationWalk,
    Employee,
    Fingerprint,
    Role,
    Zone,
    ZoneType,
)
from app.infrastructure.db.session import (
    dispose_engine,
    get_sessionmaker,
    init_engine,
)

log = get_logger(__name__)


# ============================================================================
# Конфигурация демо-датасета
# ============================================================================

# Воспроизводимость генерации шумов RSSI.
_RANDOM_SEED = 42

# 11 BSSID, имитирующих типовую корпоративную инфраструктуру.
# Префикс AA:BB:CC отражает «синтетический производитель»; третий и
# четвёртый октет — условный hardware-номер; последний — индекс точки.
BSSIDS: list[str] = [f"AA:BB:CC:{i:02X}:00:01" for i in range(1, 12)]
# Псевдонимы для удобства таблиц сигналов ниже.
AP01, AP02, AP03, AP04, AP05, AP06, AP07, AP08, AP09, AP10, AP11 = BSSIDS

MISSING = -100  # Условный «не виден» в формате `wifi_scan`.

# Зоны: имя, тип, описание, цвет (для UI), список AP с типичным RSSI.
# Подобраны так, чтобы Workplace А «принадлежал» AP01/AP05 (TP-Link),
# Workplace Б — AP02/AP06 (TP-Link), Meeting — AP03/AP07 (Mikrotik),
# Corridor — AP04 (Mikrotik central) + слабая видимость всех остальных.
ZONES_SPEC: list[dict] = [
    {
        "name": "Рабочее место А",
        "type": ZoneType.WORKPLACE,
        "description": "Одиночный стол у окна, 6 м².",
        "display_color": "#4A90E2",
        # Mean RSSI per BSSID для этой зоны
        "mean_rssi": {
            AP01: -42, AP02: -85, AP03: -78, AP04: -65, AP05: -50,
            AP06: -90, AP07: -82, AP08: -75, AP09: -82, AP10: -88, AP11: -78,
        },
        # Координаты периметра walk'а (метры от точки старта), 6 точек
        "perimeter": [(0.0, 0.0), (2.0, 0.0), (2.0, 2.5), (1.0, 3.0), (0.0, 2.5), (-0.2, 1.2)],
        "step_length_m": 0.7,
    },
    {
        "name": "Рабочее место Б",
        "type": ZoneType.WORKPLACE,
        "description": "Одиночный стол у двери, 6 м².",
        "display_color": "#4A90E2",
        "mean_rssi": {
            AP01: -82, AP02: -45, AP03: -75, AP04: -67, AP05: -88,
            AP06: -52, AP07: -80, AP08: -78, AP09: -73, AP10: -85, AP11: -77,
        },
        "perimeter": [(0.0, 0.0), (2.2, -0.1), (2.4, 2.7), (1.1, 3.0), (-0.1, 2.7), (-0.2, 1.0)],
        "step_length_m": 0.7,
    },
    {
        "name": "Переговорная",
        "type": ZoneType.MEETING_ROOM,
        "description": "Переговорная комната на 4 посадочных места, 12 м².",
        "display_color": "#F5A623",
        "mean_rssi": {
            AP01: -78, AP02: -75, AP03: -42, AP04: -62, AP05: -82,
            AP06: -80, AP07: -50, AP08: -85, AP09: -82, AP10: -87, AP11: -76,
        },
        "perimeter": [(0.0, 0.0), (3.5, 0.0), (3.5, 3.0), (2.0, 3.5), (0.5, 3.3), (-0.1, 1.5)],
        "step_length_m": 0.7,
    },
    {
        "name": "Коридор",
        "type": ZoneType.CORRIDOR,
        "description": "Транзитный коридор между зонами, 60 м².",
        "display_color": "#9B9B9B",
        # В коридоре нет одной доминирующей точки — у нескольких сопоставимый
        # сигнал. Это намеренно делает задачу для Cell of Origin плохой.
        "mean_rssi": {
            AP01: -65, AP02: -65, AP03: -60, AP04: -45, AP05: -70,
            AP06: -70, AP07: -65, AP08: -72, AP09: -70, AP10: -78, AP11: -55,
        },
        "perimeter": [(0.0, 0.0), (8.0, 0.0), (8.0, 1.5), (5.0, 1.6), (2.0, 1.5), (0.0, 1.5)],
        "step_length_m": 0.65,
    },
]

# Сколько калибровочных точек на зону. В сумме 6+6+6+6 = 24.
POINTS_PER_ZONE = 6

# Реалистичный сигма шума RSSI (dBm). Соответствует типичной σ
# логнормального shadowing в офисе.
NOISE_SIGMA = 3.0


# Пароли dev-уровня (см. backend/README.md → «Аутентификация»).
_DEV_ADMIN_PASSWORD = "admin12345"  # noqa: S105
_DEV_EMPLOYEE_PASSWORD = "employee12345"  # noqa: S105


def _build_employees_spec(hasher: BcryptPasswordHasher) -> list[dict]:
    """Список сотрудников с уже посоленными bcrypt-хешами."""
    return [
        {
            "email": "admin@svetlyachok.dev",
            "full_name": "Иванов Иван Иванович",
            "role": Role.ADMIN,
            "hashed_password": hasher.hash(_DEV_ADMIN_PASSWORD),
            "is_active": True,
            "schedule_start": None,
            "schedule_end": None,
        },
        {
            "email": "petrova@svetlyachok.dev",
            "full_name": "Петрова Анна Сергеевна",
            "role": Role.EMPLOYEE,
            "hashed_password": hasher.hash(_DEV_EMPLOYEE_PASSWORD),
            "is_active": True,
            "schedule_start": time(9, 0),
            "schedule_end": time(18, 0),
        },
        {
            "email": "sidorov@svetlyachok.dev",
            "full_name": "Сидоров Михаил Алексеевич",
            "role": Role.EMPLOYEE,
            "hashed_password": hasher.hash(_DEV_EMPLOYEE_PASSWORD),
            "is_active": True,
            "schedule_start": time(10, 0),
            "schedule_end": time(19, 0),
        },
        {
            "email": "kuznetsova@svetlyachok.dev",
            "full_name": "Кузнецова Ольга Дмитриевна",
            "role": Role.EMPLOYEE,
            "hashed_password": hasher.hash(_DEV_EMPLOYEE_PASSWORD),
            "is_active": True,
            "schedule_start": time(9, 0),
            "schedule_end": time(18, 0),
        },
    ]


# ============================================================================
# Идемпотентные операции
# ============================================================================


async def _upsert_zones() -> dict[str, int]:
    """Возвращает map: zone_name -> zone_id."""
    sessionmaker = get_sessionmaker()
    name_to_id: dict[str, int] = {}
    inserted = 0
    skipped = 0
    async with sessionmaker() as session, session.begin():
        for spec in ZONES_SPEC:
            existing = await session.scalar(
                select(Zone).where(Zone.name == spec["name"])
            )
            if existing is not None:
                name_to_id[spec["name"]] = existing.id
                skipped += 1
                continue
            zone = Zone(
                name=spec["name"],
                type=spec["type"],
                description=spec["description"],
                display_color=spec["display_color"],
            )
            session.add(zone)
            await session.flush()
            name_to_id[spec["name"]] = zone.id
            inserted += 1
    log.info("[seed_demo.zones]", inserted=inserted, skipped=skipped)
    return name_to_id


async def _upsert_employees(hasher: BcryptPasswordHasher) -> dict[str, int]:
    """Возвращает map: email -> employee_id."""
    sessionmaker = get_sessionmaker()
    email_to_id: dict[str, int] = {}
    inserted = 0
    skipped = 0
    async with sessionmaker() as session, session.begin():
        for spec in _build_employees_spec(hasher):
            existing = await session.scalar(
                select(Employee).where(Employee.email == spec["email"])
            )
            if existing is not None:
                email_to_id[spec["email"]] = existing.id
                skipped += 1
                continue
            emp = Employee(**spec)
            session.add(emp)
            await session.flush()
            email_to_id[spec["email"]] = emp.id
            inserted += 1
    log.info("[seed_demo.employees]", inserted=inserted, skipped=skipped)
    return email_to_id


async def _seed_walks_and_fingerprints(
    zone_ids: dict[str, int],
    admin_id: int,
) -> tuple[int, int]:
    """Создаёт по одному walk'у на зону с точками калибровки.

    Идемпотентность: если в зоне уже есть хотя бы один walk — пропускаем
    эту зону целиком.
    """
    sessionmaker = get_sessionmaker()
    rnd = random.Random(_RANDOM_SEED)
    walks_inserted = 0
    fps_inserted = 0
    base_time = datetime.now(tz=UTC) - timedelta(days=2)

    async with sessionmaker() as session, session.begin():
        for zone_idx, spec in enumerate(ZONES_SPEC):
            zone_id = zone_ids[spec["name"]]

            existing_walk = await session.scalar(
                select(CalibrationWalk.id).where(CalibrationWalk.zone_id == zone_id)
            )
            if existing_walk is not None:
                continue

            walk_started = base_time + timedelta(minutes=zone_idx * 20)
            walk = CalibrationWalk(
                zone_id=zone_id,
                employee_id=admin_id,
                started_at=walk_started,
                ended_at=walk_started + timedelta(minutes=3),
                step_length_m=spec["step_length_m"],
            )
            session.add(walk)
            await session.flush()
            walks_inserted += 1

            # Берём N=POINTS_PER_ZONE точек из периметра (равномерная
            # выборка или повтор с подобранным шумом, если periметр короче).
            perimeter = spec["perimeter"]
            for point_idx in range(POINTS_PER_ZONE):
                x_rel, y_rel = perimeter[point_idx % len(perimeter)]
                # Малое случайное смещение, имитирующее погрешность PDR.
                x_rel += rnd.gauss(0.0, 0.15)
                y_rel += rnd.gauss(0.0, 0.15)

                # RSSI-вектор: к среднему по этой зоне добавляем шум.
                rssi_vector: dict[str, int] = {}
                for bssid, mean in spec["mean_rssi"].items():
                    noisy = mean + rnd.gauss(0.0, NOISE_SIGMA)
                    # Не показываем BSSID, если сигнал слабее -95 dBm —
                    # имитирует реальный wifi_scan, который такие AP
                    # вообще не возвращает.
                    if noisy < -95:
                        continue
                    rssi_vector[bssid] = int(round(noisy))

                fp = Fingerprint(
                    employee_id=admin_id,
                    zone_id=zone_id,
                    is_calibration=True,
                    captured_at=walk_started + timedelta(seconds=15 * (point_idx + 1)),
                    device_id="demo-seed",
                    rssi_vector=rssi_vector,
                    sample_count=3,
                    x_rel=float(x_rel),
                    y_rel=float(y_rel),
                    walk_id=walk.id,
                )
                session.add(fp)
                fps_inserted += 1

    log.info(
        "[seed_demo.walks_fingerprints]",
        walks=walks_inserted,
        fingerprints=fps_inserted,
    )
    return walks_inserted, fps_inserted


async def _seed_attendance_logs(
    zone_ids: dict[str, int],
    email_to_id: dict[str, int],
) -> int:
    """Создаёт несколько свежих сессий присутствия для дашборда.

    Идемпотентность: если уже есть открытая сессия для сотрудника —
    пропускаем создание новой.
    """
    sessionmaker = get_sessionmaker()
    now = datetime.now(tz=UTC)
    inserted = 0

    plan: list[tuple[str, str, timedelta]] = [
        # (employee email, zone name, минут назад)
        ("petrova@svetlyachok.dev", "Рабочее место А", timedelta(hours=2, minutes=30)),
        ("sidorov@svetlyachok.dev", "Переговорная", timedelta(hours=0, minutes=45)),
        ("kuznetsova@svetlyachok.dev", "Рабочее место Б", timedelta(hours=4)),
    ]

    async with sessionmaker() as session, session.begin():
        for email, zone_name, ago in plan:
            emp_id = email_to_id.get(email)
            zone_id = zone_ids.get(zone_name)
            if emp_id is None or zone_id is None:
                continue

            open_existing = await session.scalar(
                select(AttendanceLog.id).where(
                    AttendanceLog.employee_id == emp_id,
                    AttendanceLog.ended_at.is_(None),
                )
            )
            if open_existing is not None:
                continue

            started = now - ago
            session.add(
                AttendanceLog(
                    employee_id=emp_id,
                    zone_id=zone_id,
                    started_at=started,
                    last_seen_at=now - timedelta(minutes=1),
                    ended_at=None,
                    duration_seconds=None,
                    status=AttendanceStatus.PRESENT,
                )
            )
            inserted += 1

        # Несколько уже закрытых сессий — для графиков «работа за день».
        closed_plan: list[tuple[str, str, timedelta, timedelta]] = [
            ("petrova@svetlyachok.dev", "Переговорная", timedelta(hours=4), timedelta(hours=3, minutes=15)),
            ("sidorov@svetlyachok.dev", "Рабочее место А", timedelta(hours=3), timedelta(hours=1, minutes=10)),
        ]
        for email, zone_name, started_ago, duration in closed_plan:
            emp_id = email_to_id.get(email)
            zone_id = zone_ids.get(zone_name)
            if emp_id is None or zone_id is None:
                continue
            started = now - started_ago
            ended = started + duration
            # Не создаём дубликат той же сессии (по emp+started_at).
            existing = await session.scalar(
                select(AttendanceLog.id).where(
                    AttendanceLog.employee_id == emp_id,
                    AttendanceLog.started_at == started,
                )
            )
            if existing is not None:
                continue
            session.add(
                AttendanceLog(
                    employee_id=emp_id,
                    zone_id=zone_id,
                    started_at=started,
                    last_seen_at=ended,
                    ended_at=ended,
                    duration_seconds=int(duration.total_seconds()),
                    status=AttendanceStatus.PRESENT,
                )
            )
            inserted += 1

    log.info("[seed_demo.attendance_logs]", inserted=inserted)
    return inserted


# ============================================================================
# Entry point
# ============================================================================


async def main() -> int:
    settings = get_settings()
    configure_logging(settings)

    db_host = urlparse(settings.database_url.unicode_string()).hostname or "unknown"
    log.info("[seed_demo] start", environment=settings.environment, database_host=db_host)

    init_engine(settings)
    hasher = BcryptPasswordHasher()

    try:
        zone_ids = await _upsert_zones()
        email_to_id = await _upsert_employees(hasher)
        admin_id = email_to_id["admin@svetlyachok.dev"]
        await _seed_walks_and_fingerprints(zone_ids, admin_id)
        await _seed_attendance_logs(zone_ids, email_to_id)
    except Exception:
        log.error("[seed_demo] failed", exc_info=True)
        await dispose_engine()
        return 1

    await dispose_engine()
    log.info("[seed_demo] complete")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
