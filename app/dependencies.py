from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import User
from app.repository import UserRepository
from app.core.security import decode_access_token
from app.service import ResourceService, CalendarService, BookingService, \
    AuthService


async def get_current_user(
        token: str,
        session: AsyncSession,
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    try:
        payload = decode_access_token(token)
        user_id = int(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
        raise credentials_exception

    user_repository = UserRepository(session)
    user = await user_repository.get_by_id(user_id)

    if user is None:
        raise credentials_exception

    return user


bearer_scheme = HTTPBearer()


async def get_authenticated_user(
        credentials: Annotated[
            HTTPAuthorizationCredentials,
            Depends(bearer_scheme),
        ],
        session: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    return await get_current_user(credentials.credentials, session)


SessionDep = Annotated[AsyncSession, Depends(get_db)]

CurrentUser = Annotated[User, Depends(get_authenticated_user)]


async def get_admin_user(
        current_user: CurrentUser,
) -> User:
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required",
        )

    return current_user


AdminUser = Annotated[User, Depends(get_admin_user)]


async def get_resource_service(
        session: SessionDep,
) -> ResourceService:
    return ResourceService(session)


ResourceServiceDep = Annotated[
    ResourceService,
    Depends(get_resource_service),
]


def get_calendar_service(request: Request) -> CalendarService:
    return request.app.state.calendar_service


async def get_booking_service(
        session: SessionDep,
        request: Request,
) -> BookingService:
    return BookingService(
        session=session,
        calendar_service=request.app.state.calendar_service,
    )


BookingServiceDep = Annotated[
    BookingService,
    Depends(get_booking_service),
]


async def get_auth_service(
        session: SessionDep,
) -> AuthService:
    return AuthService(session)


AuthServiceDep = Annotated[
    AuthService,
    Depends(get_auth_service),
]
