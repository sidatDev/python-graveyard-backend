from typing import Any, Optional
import uuid

from fastapi import Request
from sqlmodel import Session

from app.models.platform_log_model import PlatformLog
from app.models.user_model import User


def get_client_ip(request: Optional[Request]) -> Optional[str]:
    if not request:
        return None
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


def get_actor_from_request(request: Optional[Request]) -> Optional[User]:
    if not request:
        return None
    return getattr(request.state, "current_user", None)


def record_platform_log(
    session: Session,
    *,
    category: str,
    action: str,
    message: str,
    actor: Optional[User] = None,
    actor_id: Optional[uuid.UUID] = None,
    actor_name: Optional[str] = None,
    actor_email: Optional[str] = None,
    target_type: Optional[str] = None,
    target_id: Optional[str] = None,
    request: Optional[Request] = None,
    metadata: Optional[dict[str, Any]] = None,
    commit: bool = True,
) -> None:
    """Persist an audit/activity entry into `platform_logs` without failing the caller."""
    resolved_actor = actor or get_actor_from_request(request)
    try:
        entry = PlatformLog(
            actor_id=resolved_actor.id if resolved_actor else actor_id,
            actor_name=resolved_actor.full_name if resolved_actor else actor_name,
            actor_email=resolved_actor.email if resolved_actor else actor_email,
            category=category,
            action=action,
            target_type=target_type,
            target_id=target_id,
            message=message,
            ip_address=get_client_ip(request),
            metadata_json=metadata,
        )
        session.add(entry)
        if commit:
            session.commit()
    except Exception:
        # Logging must never break primary business operations.
        session.rollback()
