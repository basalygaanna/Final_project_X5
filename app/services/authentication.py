from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token, verify_password
from app.exceptions import InvalidCredentialsError
from app.repositories.user import UserRepository


class AuthService:
    def __init__(self, session: AsyncSession):
        self.user_repository = UserRepository(session)

    async def login(self, username: str, password: str) -> str | None:
        user = await self.user_repository.get_by_username(username)

        if user is None:
            raise InvalidCredentialsError(
                "Неверное имя пользователя или пароль"
            )

        if not verify_password(password, user.password_hash):
            raise InvalidCredentialsError(
                "Неверное имя пользователя или пароль"
            )

        return create_access_token(
            user_id=user.id,
            role=user.role,
        )
