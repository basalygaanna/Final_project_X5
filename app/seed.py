import asyncio

from app.core.security import hash_password
from app.database import SessionFactory, engine
from app.models.user import User
from app.repositories.user import UserRepository

INITIAL_USERS = [
    {
        "username": "alice",
        "password": "alice-secret",
        "role": "user",
    },
    {
        "username": "bob",
        "password": "bob-secret",
        "role": "user",
    },
    {
        "username": "admin",
        "password": "admin-secret",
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
                    print(
                        f"Пользователь {user_data['username']} уже существует"
                    )
                    continue

                user = User(
                    username=user_data["username"],
                    password_hash=hash_password(user_data["password"]),
                    role=user_data["role"],
                )

                await repository.create(user)

                print(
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