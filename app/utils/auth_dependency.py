import uuid

import jwt
from fastapi import Request, HTTPException, Depends
from sqlmodel import Session

from app.db.connection import get_session
from app.models.user_model import User
from app.utils.jwt_handler import decode_access_token


def get_current_user(request: Request, session: Session = Depends(get_session)) -> User:
    """
    FastAPI dependency that verifies the `token` cookie set on login
    (see app/admin/login/page.tsx - document.cookie = `token=...`) and
    returns the matching User row.

    Use it either as a per-route dependency:
        router.get("/", ..., dependencies=[Depends(get_current_user)])(handler)
    or as a function parameter if the handler needs the user object itself:
        def handler(current_user: User = Depends(get_current_user)): ...

    Raises:
        401 - cookie missing, malformed, expired, or references a user
              that no longer exists.
        403 - the user account has been deactivated.
    """
    token = request.cookies.get("token")
    if not token:
        auth_header = request.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")

    try:
        payload = decode_access_token(token)
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Session expired, please log in again")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid authentication token")

    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid authentication token")

    try:
        user_uuid = uuid.UUID(user_id)
    except (ValueError, TypeError):
        raise HTTPException(status_code=401, detail="Invalid authentication token")

    user = session.get(User, user_uuid)
    if not user:
        raise HTTPException(status_code=401, detail="User no longer exists")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is inactive")

    request.state.current_user = user
    return user