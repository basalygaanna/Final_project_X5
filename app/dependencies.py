from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_access_token
from app.database import get_db
from app.models.user import User
from app.repositories.equipment import EquipmentRepository
from app.repositories.user import UserRepository
from app.services.authentication import AuthService
from app.services.booking import BookingService
from app.services.calendar import CalendarService
from app.services.equipment import EquipmentService
from app.services.resource import ResourceService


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
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError) as exc:
        raise credentials_exception from exc

    user_repository = UserRepository(session)
    user = await user_repository.get_by_id(user_id)

    if user is None:
        raise credentials_exception

    return user


bearer_scheme = HTTPBearer(auto_error=False)


async def get_authenticated_user(
        credentials: Annotated[
            HTTPAuthorizationCredentials,
            Depends(bearer_scheme),
        ],
        session: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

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


def get_equipment_service(
    session: SessionDep,
) -> EquipmentService:
    repository = EquipmentRepository(session)
    return EquipmentService(session, repository)


EquipmentServiceDep = Annotated[
    EquipmentService,
    Depends(get_equipment_service),
]