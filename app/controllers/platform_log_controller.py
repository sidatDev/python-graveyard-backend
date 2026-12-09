from datetime import date as date_type, datetime, time, timedelta
from typing import Optional

from fastapi import Depends, HTTPException
from sqlalchemy import case, func, or_
from sqlmodel import Session, select

from app.db.connection import get_session
from app.models.platform_log_model import PlatformLog

DELETION_ACTIONS = ("erased", "deleted", "permanently_deleted")


def _parse_date(value: str, param_name: str) -> date_type:
    try:
        return date_type.fromisoformat(value.strip())
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"{param_name} must be a valid YYYY-MM-DD date",
        )


def get_platform_logs(
    category: Optional[str] = None,
    action: Optional[str] = None,
    deletions_only: bool = False,
    search: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
    session: Session = Depends(get_session),
) -> dict:
    """Return paginated, human-readable platform activity logs."""
    if page < 1:
        raise HTTPException(status_code=400, detail="page must be >= 1")
    if page_size < 1 or page_size > 100:
        raise HTTPException(status_code=400, detail="page_size must be between 1 and 100")

    conditions = []
    if category and category.strip():
        conditions.append(PlatformLog.category == category.strip())
    if action and action.strip():
        conditions.append(PlatformLog.action == action.strip())
    if deletions_only:
        conditions.append(PlatformLog.action.in_(DELETION_ACTIONS))
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        conditions.append(
            or_(
                PlatformLog.message.ilike(pattern),
                PlatformLog.actor_name.ilike(pattern),
                PlatformLog.actor_email.ilike(pattern),
                PlatformLog.action.ilike(pattern),
            )
        )
    if date_from and date_from.strip():
        start_dt = datetime.combine(_parse_date(date_from, "date_from"), time.min)
        conditions.append(PlatformLog.created_at >= start_dt)
    if date_to and date_to.strip():
        end_dt = datetime.combine(
            _parse_date(date_to, "date_to") + timedelta(days=1),
            time.min,
        )
        conditions.append(PlatformLog.created_at < end_dt)

    count_stmt = select(func.count(PlatformLog.id))
    if conditions:
        count_stmt = count_stmt.where(*conditions)
    total = session.exec(count_stmt).one()

    stmt = select(PlatformLog)
    if conditions:
        stmt = stmt.where(*conditions)
    rows = session.exec(
        stmt.order_by(PlatformLog.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    total_pages = (total + page_size - 1) // page_size if total else 0

    return {
        "items": [
            {
                "id": str(row.id),
                "actor_name": row.actor_name,
                "actor_email": row.actor_email,
                "category": row.category,
                "action": row.action,
                "target_type": row.target_type,
                "target_id": row.target_id,
                "message": row.message,
                "ip_address": row.ip_address,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


def get_platform_log_summary(session: Session = Depends(get_session)) -> dict[str, int]:
    """Return aggregate counts per category/type for Platform Logs tabs."""
    row = session.exec(
        select(
            func.count(PlatformLog.id),
            func.count(case((PlatformLog.category == "auth", 1))),
            func.count(case((PlatformLog.action.in_(DELETION_ACTIONS), 1))),
            func.count(case((PlatformLog.category.in_(("graves", "import")), 1))),
            func.count(case((PlatformLog.category == "users", 1))),
            func.count(case((PlatformLog.category == "roles", 1))),
        )
    ).one()

    return {
        "all": row[0],
        "auth": row[1],
        "deletions": row[2],
        "graves": row[3],
        "users": row[4],
        "roles": row[5],
    }
