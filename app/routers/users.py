from fastapi import APIRouter

from app.dependencies import CurrentUser


router = APIRouter(
    prefix="/api/v1/users",
    tags=["users"],
)


@router.get("/me")
async def get_me(current_user: CurrentUser):
    return {
        "id": current_user.id,
        "username": current_user.username,
        "role": current_user.role,
    }