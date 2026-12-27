from fastapi import APIRouter
from app.schemas import TokenRequest, TokenResponse
from app.dependencies import AuthServiceDep

router = APIRouter(
    prefix="/api/v1/auth",
    tags=["authentication"],
)


@router.post("/token", response_model=TokenResponse)
async def login(
    form_data: TokenRequest,
    auth_service: AuthServiceDep,
):
    token = await auth_service.login(
        username=form_data.username,
        password=form_data.password,
    )

    return TokenResponse(access_token=token)
