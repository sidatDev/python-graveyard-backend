from fastapi import APIRouter, Depends

from app.controllers.platform_log_controller import (
    get_platform_log_summary,
    get_platform_logs,
)
from app.utils.auth_dependency import get_current_user

router = APIRouter(prefix="/logs", tags=["platform-logs"])

router.get(
    "/",
    dependencies=[Depends(get_current_user)],
)(get_platform_logs)

router.get(
    "/summary",
    dependencies=[Depends(get_current_user)],
)(get_platform_log_summary)
