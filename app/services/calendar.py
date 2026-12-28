import asyncio
import random
import time
from datetime import date

import httpx


class CalendarService:
    def __init__(
            self,
            client: httpx.AsyncClient,
            cache_ttl: int = 86400
    ):
        self.client = client
        self.cache_ttl = cache_ttl
        self.cache: dict[str, tuple[bool, float]] = {}

    async def is_working_day(self, day: date) -> tuple[bool, bool]:
        date_key = day.strftime("%Y%m%d")

        cached = self.cache.get(date_key)

        if cached is not None:
            is_working, cached_at = cached

            if time.monotonic() - cached_at < self.cache_ttl:
                return is_working, False

        for attempt in range(3):
            try:
                response = await self.client.get(f"/{date_key}")
                response.raise_for_status()

                result = response.text.strip()

                if result not in ("0", "1"):
                    raise ValueError("Некорректный ответ календаря")

                is_working = result == "0"

                self.cache[date_key] = (
                    is_working,
                    time.monotonic(),
                )

                return is_working, False

            except (
                    httpx.TimeoutException,
                    httpx.NetworkError,
                    httpx.HTTPStatusError,
            ) as exc:
                if (
                        isinstance(exc, httpx.HTTPStatusError)
                        and exc.response.status_code < 500
                ):
                    break

                if attempt < 2:
                    delay = (0.2 * (2 ** attempt) + random.uniform(0, 0.1 * (
                            2 ** attempt)))
                    await asyncio.sleep(delay)

            except ValueError:
                break

        is_working = day.weekday() < 5
        return is_working, True
