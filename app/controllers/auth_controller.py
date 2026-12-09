# app\controllers\auth_controller.py
from fastapi import HTTPException, Depends, Request
from sqlmodel import Session, select

from app.db.connection import get_session
from app.models.user_model import User
from app.schemas.user_schema import LoginRequest, TokenResponse
from app.utils.activity_logger import record_platform_log
from app.utils.jwt_handler import (
    JWT_EXPIRE_MINUTES,
    JWT_REMEMBER_ME_EXPIRE_MINUTES,
    create_access_token,
)


def login_user(
    credentials: LoginRequest,
    request: Request,
    session: Session = Depends(get_session),
) -> TokenResponse:
    user = session.exec(select(User).where(User.email == credentials.email)).first()

    if not user or user.password != credentials.password:
        record_platform_log(
            session,
            category="auth",
            action="login_failed",
            message=f"Failed login attempt for {credentials.email} (invalid credentials)",
            actor_email=credentials.email,
            target_type="session",
            request=request,
        )
        raise HTTPException(status_code=401, detail="Invalid email or password")

    if not user.is_active:
        record_platform_log(
            session,
            category="auth",
            action="login_failed",
            message=f"Blocked login attempt for {user.full_name} ({user.email}) — account is inactive",
            actor=user,
            target_type="session",
            request=request,
        )
        raise HTTPException(status_code=403, detail="Account is inactive")

    expires_minutes = (
        JWT_REMEMBER_ME_EXPIRE_MINUTES if credentials.remember_me else JWT_EXPIRE_MINUTES
    )
    token = create_access_token({"sub": str(user.id)}, expires_minutes=expires_minutes)
    record_platform_log(
        session,
        category="auth",
        action="login_success",
        message=f"{user.full_name} logged in successfully",
        actor=user,
        target_type="session",
        target_id=str(user.id),
        request=request,
    )

    return TokenResponse(access_token=token, user=user)