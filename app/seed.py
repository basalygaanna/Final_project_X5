import asyncio
import logging

from app.database import SessionFactory, engine
from app.models.user import User
from app.repositories.user import UserRepository

logger = logging.getLogger(__name__)

INITIAL_USERS = [
    {
        "username": "alice",
        "password_hash": "$argon2id$v=19$m=65536,t=3,p=4$NigyF75iYCtAYgvh2A+ahw$rEcALa2jkrcEpHo6dsIjgycvcBCcI7RyvjmDNFFbUQ8",
        "role": "user",
    },
    {
        "username": "bob",
        "password_hash": "$argon2id$v=19$m=65536,t=3,p=4$LowKLq6xBwWgPQaiFwyzJA$iXCtCSpPqIqXl1gIF8TtJsSP2xGBWCOH9pL44mFu2nw",
        "role": "user",
    },
    {
        "username": "admin",
        "password_hash": "$argon2id$v=19$m=65536,t=3,p=4$Jyi7CJOItu2woBTvbY1rHw$YEn3OBkYWQeuGH2k6rhdSL+6itVNeKkIbtiMxjHGWnE",
        "role": "admin",
    },
]


async def create_initial_users():
    async with SessionFactory() as session:
        repository = UserRepository(session)

        try:
            for user_data in INITIAL_USERS:
                existing_user = await repository.get_by_username(
                    user_data["username"]
                )

                if existing_user is not None:
                    logger.info(
                        f"Пользователь {user_data['username']} уже существует"
                    )
                    continue

                user = User(
                    username=user_data["username"],
                    password_hash=user_data["password_hash"],
                    role=user_data["role"],
                )

                await repository.create(user)

                logger.info(
                    f"Создан пользователь {user_data['username']}"
                )

            await session.commit()

        except Exception:
            await session.rollback()
            raise


async def main():
    try:
        await create_initial_users()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())