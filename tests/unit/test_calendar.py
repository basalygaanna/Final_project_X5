
from datetime import date

import httpx
import pytest

from app.services.calendar import CalendarService


@pytest.mark.asyncio
async def test_calendar_retries_three_times_on_server_error(monkeypatch):
    requests_count = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal requests_count
        requests_count += 1
        return httpx.Response(500)

    async def skip_sleep(delay: float) -> None:
        pass

    monkeypatch.setattr(
        "app.services.calendar.asyncio.sleep",
        skip_sleep,
    )

    transport = httpx.MockTransport(handler)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://calendar.test",
    ) as client:
        service = CalendarService(client)

        is_working, is_stale = await service.is_working_day(
            date(2026, 12, 28)
        )

    assert requests_count == 3
    assert is_working is True
    assert is_stale is True


@pytest.mark.asyncio
async def test_calendar_does_not_retry_client_error(monkeypatch):
    requests_count = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal requests_count
        requests_count += 1
        return httpx.Response(400)

    transport = httpx.MockTransport(handler)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://calendar.test",
    ) as client:
        service = CalendarService(client)

        is_working, is_stale = await service.is_working_day(
            date(2026, 12, 28)
        )

    assert requests_count == 1
    assert is_working is True
    assert is_stale is True


@pytest.mark.asyncio
async def test_calendar_does_not_retry_invalid_response():
    requests_count = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal requests_count
        requests_count += 1
        return httpx.Response(200, text="invalid")

    transport = httpx.MockTransport(handler)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://calendar.test",
    ) as client:
        service = CalendarService(client)

        is_working, is_stale = await service.is_working_day(
            date(2026, 12, 28)
        )

    assert requests_count == 1
    assert is_working is True
    assert is_stale is True


@pytest.mark.asyncio
async def test_calendar_caches_successful_response():
    requests_count = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal requests_count
        requests_count += 1
        return httpx.Response(200, text="0")

    transport = httpx.MockTransport(handler)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://calendar.test",
    ) as client:
        service = CalendarService(client)

        first_result = await service.is_working_day(
            date(2026, 12, 28)
        )
        second_result = await service.is_working_day(
            date(2026, 12, 28)
        )

    assert first_result == (True, False)
    assert second_result == (True, False)
    assert requests_count == 1
