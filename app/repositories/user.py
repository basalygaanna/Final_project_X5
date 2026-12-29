from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User


class UserRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, user: User) -> None:
        self.session.add(user)
        await self.session.flush()

    async def get_by_username(self, username: str) -> User | None:
        result = await self.session.scalars(
            select(User).where(User.username == username)
        )
        return result.one_or_none()

    async def get_by_id(self, user_id: int) -> User | None:
        return await self.session.get(User, user_id)
