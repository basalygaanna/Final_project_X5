"""
Фикстуры приёмочных тестов.

Тесты работают с вашим сервисом как с чёрным ящиком — только по HTTP.
Ни один тест не импортирует ваш код, поэтому внутреннее устройство сервиса
может быть любым, лишь бы контракт соблюдался.

Запуск:
    BASE_URL=http://localhost:8000/api/v1 \
    CALENDAR_STUB_URL=http://localhost:9000 \
    pytest tests/acceptance -v
"""

from __future__ import annotations

import os
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import settings

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000/api/v1")
CALENDAR_STUB_URL = os.environ.get("CALENDAR_STUB_URL", "http://localhost:9000")

# Пользователи, которые должны быть созданы (см. задание, раздел «Данные»).
USERS = {
    "alice": "alice-secret",
    "bob": "bob-secret",
    "admin": "admin-secret",
}

MSK = timezone(timedelta(hours=3))


# --------------------------------------------------------------------------
# HTTP-клиенты
# --------------------------------------------------------------------------


@pytest_asyncio.fixture
async def anon() -> httpx.AsyncClient:
    """Клиент без авторизации."""
    async with httpx.AsyncClient(base_url=BASE_URL, timeout=20.0) as client:
        yield client


async def _token(client: httpx.AsyncClient, username: str) -> str:
    response = await client.post(
        "/auth/token",
        json={"username": username, "password": USERS[username]},
    )
    assert response.status_code == 200, (
        f"POST /auth/token для {username} вернул {response.status_code}. "
        "Проверьте, что сид создаёт пользователей из задания."
    )
    return response.json()["access_token"]


@pytest_asyncio.fixture
async def alice(anon: httpx.AsyncClient) -> httpx.AsyncClient:
    """Обычный пользователь."""
    token = await _token(anon, "alice")
    async with httpx.AsyncClient(
        base_url=BASE_URL,
        timeout=20.0,
        headers={"Authorization": f"Bearer {token}"},
    ) as client:
        yield client


@pytest_asyncio.fixture
async def bob(anon: httpx.AsyncClient) -> httpx.AsyncClient:
    """Второй обычный пользователь — нужен для проверок доступа."""
    token = await _token(anon, "bob")
    async with httpx.AsyncClient(
        base_url=BASE_URL,
        timeout=20.0,
        headers={"Authorization": f"Bearer {token}"},
    ) as client:
        yield client


@pytest_asyncio.fixture
async def admin(anon: httpx.AsyncClient) -> httpx.AsyncClient:
    """Администратор — может создавать переговорки."""
    token = await _token(anon, "admin")
    async with httpx.AsyncClient(
        base_url=BASE_URL,
        timeout=20.0,
        headers={"Authorization": f"Bearer {token}"},
    ) as client:
        yield client


# --------------------------------------------------------------------------
# Данные
# --------------------------------------------------------------------------


@pytest_asyncio.fixture
async def resource(admin: httpx.AsyncClient) -> dict[str, Any]:
    """Свежая активная переговорка. Каждый тест получает свою."""
    response = await admin.post(
        "/resources",
        json={"name": f"Room-{uuid4().hex[:8]}", "capacity": 6},
    )
    assert response.status_code == 201, (
        f"POST /resources вернул {response.status_code}, ожидался 201. "
        f"Тело: {response.text[:300]}"
    )
    return response.json()


@pytest_asyncio.fixture
async def inactive_resource(admin: httpx.AsyncClient) -> dict[str, Any]:
    """Деактивированная переговорка."""
    response = await admin.post(
        "/resources",
        json={
            "name": f"Room-off-{uuid4().hex[:8]}",
            "capacity": 4,
            "is_active": False,
        },
    )
    assert response.status_code == 201
    return response.json()


def next_working_day(offset_days: int = 7) -> date:
    """
    Ближайший будний день не раньше чем через offset_days.

    Заглушка календаря считает рабочими днями пн-пт, поэтому тестам достаточно
    пропустить выходные.
    """
    day = date.today() + timedelta(days=offset_days)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def slot(
    resource_id: int,
    hour: int = 10,
    minutes: int = 60,
    day: date | None = None,
) -> dict[str, Any]:
    """Корректное тело запроса на создание брони."""
    day = day or next_working_day()
    starts = datetime.combine(day, time(hour, 0), tzinfo=MSK)
    ends = starts + timedelta(minutes=minutes)
    return {
        "resource_id": resource_id,
        "starts_at": starts.isoformat(),
        "ends_at": ends.isoformat(),
        "comment": "acceptance",
    }


@pytest.fixture
def booking_payload(resource: dict[str, Any]) -> dict[str, Any]:
    return slot(resource["id"])


def idem() -> dict[str, str]:
    """Свежий заголовок идемпотентности."""
    return {"Idempotency-Key": str(uuid4())}


# --------------------------------------------------------------------------
# Управление заглушкой производственного календаря
# --------------------------------------------------------------------------


@pytest_asyncio.fixture
async def calendar():
    """
    Управляет режимом заглушки календаря.

    Использование:
        await calendar("fail")   — заглушка отвечает 500
        await calendar("slow")   — заглушка отвечает через 30 секунд
        await calendar("ok")     — нормальный режим

    После теста режим автоматически возвращается в ok.
    """
    async with httpx.AsyncClient(base_url=CALENDAR_STUB_URL, timeout=10.0) as client:

        async def set_mode(mode: str) -> None:
            response = await client.post("/control/mode", json={"mode": mode})
            assert response.status_code == 200, (
                "Заглушка календаря недоступна. Поднимите её командой из задания "
                "и убедитесь, что сервис ходит именно в неё (CALENDAR_BASE_URL)."
            )

        try:
            yield set_mode
        finally:
            await client.post("/control/mode", json={"mode": "ok"})


# --------------------------------------------------------------------------
# Вспомогательное
# --------------------------------------------------------------------------


def assert_error_shape(body: dict[str, Any], expected_code: str | None = None) -> None:
    """Проверяет, что тело ошибки соответствует ErrorResponse из контракта."""
    assert "error" in body, f"В теле ошибки нет ключа error: {body}"
    error = body["error"]
    for field in ("code", "message", "details", "request_id"):
        assert field in error, f"В error нет поля {field}: {error}"
    assert isinstance(error["details"], list), "details должен быть массивом"
    assert isinstance(error["request_id"], str) and error["request_id"], (
        "request_id должен быть непустой строкой"
    )
    if expected_code is not None:
        assert error["code"] == expected_code, (
            f"Ожидался code={expected_code}, получен {error['code']}"
        )

@pytest_asyncio.fixture(autouse=True)
async def cleanup_test_data():
    """Удаляет созданные тестом данные и восстанавливает связи оборудования."""

    engine = create_async_engine(
        settings.DATABASE_URL,
        pool_pre_ping=True,
    )

    async def get_ids(conn, table: str) -> set[int]:
        result = await conn.execute(text(f"SELECT id FROM {table}"))
        return set(result.scalars().all())

    try:
        # Сохраняем исходное состояние базы перед тестом.
        async with engine.connect() as conn:
            initial_resource_ids = await get_ids(conn, "resources")
            initial_equipment_ids = await get_ids(conn, "equipment")
            initial_booking_ids = await get_ids(conn, "bookings")
            initial_idempotency_ids = await get_ids(
                conn, "idempotency_records"
            )

            result = await conn.execute(
                text("""
                    SELECT resource_id, equipment_id
                    FROM resource_equipment
                """)
            )
            initial_equipment_links = set(result.all())

        yield

    finally:
        try:
            async with engine.begin() as conn:
                # Определяем записи, появившиеся во время теста.
                current_resource_ids = await get_ids(conn, "resources")
                current_equipment_ids = await get_ids(conn, "equipment")
                current_booking_ids = await get_ids(conn, "bookings")
                current_idempotency_ids = await get_ids(
                    conn, "idempotency_records"
                )

                new_resource_ids = (
                    current_resource_ids - initial_resource_ids
                )
                new_equipment_ids = (
                    current_equipment_ids - initial_equipment_ids
                )
                new_booking_ids = (
                    current_booking_ids - initial_booking_ids
                )
                new_idempotency_ids = (
                    current_idempotency_ids - initial_idempotency_ids
                )

                # Удаляем слоты новых переговорок и новых бронирований.
                for resource_id in new_resource_ids:
                    await conn.execute(
                        text("""
                            DELETE FROM time_slots
                            WHERE resource_id = :resource_id
                        """),
                        {"resource_id": resource_id},
                    )

                for booking_id in new_booking_ids:
                    await conn.execute(
                        text("""
                            DELETE FROM time_slots
                            WHERE booking_id = :booking_id
                        """),
                        {"booking_id": booking_id},
                    )

                # Удаляем только созданные тестом бронирования.
                for booking_id in new_booking_ids:
                    await conn.execute(
                        text("""
                            DELETE FROM bookings
                            WHERE id = :booking_id
                        """),
                        {"booking_id": booking_id},
                    )

                # Удаляем только созданные тестом ключи идемпотентности.
                for record_id in new_idempotency_ids:
                    await conn.execute(
                        text("""
                            DELETE FROM idempotency_records
                            WHERE id = :record_id
                        """),
                        {"record_id": record_id},
                    )

                # Восстанавливаем связи оборудования у исходных переговорок.
                for resource_id in initial_resource_ids:
                    await conn.execute(
                        text("""
                            DELETE FROM resource_equipment
                            WHERE resource_id = :resource_id
                        """),
                        {"resource_id": resource_id},
                    )

                for resource_id, equipment_id in initial_equipment_links:
                    await conn.execute(
                        text("""
                            INSERT INTO resource_equipment
                                (resource_id, equipment_id)
                            VALUES (:resource_id, :equipment_id)
                            ON CONFLICT DO NOTHING
                        """),
                        {
                            "resource_id": resource_id,
                            "equipment_id": equipment_id,
                        },
                    )

                # Удаляем созданные тестом переговорки.
                for resource_id in new_resource_ids:
                    await conn.execute(
                        text("""
                            DELETE FROM resources
                            WHERE id = :resource_id
                        """),
                        {"resource_id": resource_id},
                    )

                # Удаляем созданное тестом оборудование.
                for equipment_id in new_equipment_ids:
                    await conn.execute(
                        text("""
                            DELETE FROM equipment
                            WHERE id = :equipment_id
                        """),
                        {"equipment_id": equipment_id},
                    )

        finally:
            await engine.dispose()