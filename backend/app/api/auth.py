from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.authentication.security import (
    create_access_token,
    get_current_user,
    record_audit_log,
    verify_password,
)
from app.config import get_settings
from app.database.session import get_db, utcnow
from app.models import User
from app.schemas.common import DemoLoginRequest, LoginRequest, LoginResponse, ProfileUpdateRequest, UserOut

router = APIRouter(prefix="/api/auth", tags=["Authentication"])
settings = get_settings()


def _to_user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        restaurant_id=user.restaurant_id,
        outlet_id=user.outlet_id,
        preferred_language=user.preferred_language,
        phone=user.phone,
        is_active=user.is_active,
        is_demo_user=user.is_demo_user,
    )


@router.post("/login", response_model=LoginResponse)
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(User).where(User.username == payload.username.strip()))
    user = result.scalar_one_or_none()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is deactivated")

    user.last_login_at = utcnow()
    await record_audit_log(
        db,
        action="USER_LOGIN",
        resource_type="user",
        resource_id=user.id,
        actor=user,
        details={"username": user.username, "role": user.role},
    )
    await db.commit()

    return LoginResponse(
        access_token=create_access_token(user),
        mode=settings.NEUAURA_MODE,
        user=_to_user_out(user),
    )


@router.post("/demo-login", response_model=LoginResponse)
async def demo_login(payload: DemoLoginRequest, db: AsyncSession = Depends(get_db)):
    if not (settings.ALLOW_DEMO_AUTH and settings.is_demo_mode):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo authentication is disabled outside local demo mode.",
        )

    stmt = select(User).where(User.is_demo_user == True, User.is_active == True)  # noqa: E712
    if payload.username:
        stmt = stmt.where(User.username == payload.username)
    elif payload.role:
        stmt = stmt.where(User.role == payload.role)
    else:
        raise HTTPException(status_code=400, detail="Provide role or username for demo login")

    result = await db.execute(stmt)
    user = result.scalars().first()
    if not user:
        raise HTTPException(status_code=404, detail="Matching demo account not found")

    user.last_login_at = utcnow()
    await record_audit_log(
        db,
        action="DEMO_LOGIN",
        resource_type="user",
        resource_id=user.id,
        actor=user,
        details={"username": user.username, "role": user.role},
    )
    await db.commit()

    return LoginResponse(
        access_token=create_access_token(user),
        mode=settings.NEUAURA_MODE,
        user=_to_user_out(user),
    )


@router.get("/demo-accounts")
async def list_demo_accounts(db: AsyncSession = Depends(get_db)):
    if not (settings.ALLOW_DEMO_AUTH and settings.is_demo_mode):
        return {"enabled": False, "accounts": []}
    result = await db.execute(
        select(User).where(User.is_demo_user == True, User.is_active == True).order_by(User.role)  # noqa: E712
    )
    users = result.scalars().all()
    return {
        "enabled": True,
        "accounts": [
            {
                "username": u.username,
                "full_name": u.full_name,
                "role": u.role,
                "preferred_language": u.preferred_language,
            }
            for u in users
        ],
    }


@router.post("/logout")
async def logout(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await record_audit_log(
        db,
        action="USER_LOGOUT",
        resource_type="user",
        resource_id=current_user.id,
        actor=current_user,
    )
    await db.commit()
    return {"status": "logged_out"}


@router.get("/me", response_model=UserOut)
async def get_me(current_user: User = Depends(get_current_user)):
    return _to_user_out(current_user)


@router.patch("/profile", response_model=UserOut)
async def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if payload.full_name is not None:
        current_user.full_name = payload.full_name
    if payload.preferred_language is not None:
        current_user.preferred_language = payload.preferred_language
    if payload.phone is not None:
        current_user.phone = payload.phone
    await record_audit_log(
        db,
        action="PROFILE_UPDATED",
        resource_type="user",
        resource_id=current_user.id,
        actor=current_user,
    )
    await db.commit()
    await db.refresh(current_user)
    return _to_user_out(current_user)
