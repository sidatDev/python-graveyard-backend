from fastapi import APIRouter, Depends

from app.controllers.grave_controller import (
    get_graves,
    search_graves,
    find_grave,
    get_public_grave_search_suggestions,
    get_graves_with_informers,
    search_graves_with_informers,
    get_grave_search_suggestions,
    get_grave_summary_counts,
    get_dashboard_stats,
    export_graves_with_informers_csv,
    get_grave_with_informer,
    create_grave_with_informer,
    update_grave_with_informer,
    delete_grave,
    erase_grave,
    get_deleted_graves_with_informers,
    restore_grave,
    permanent_delete_grave,
)
from app.controllers.grave_import_controller import (
    download_grave_import_template,
    preview_grave_import_diff,
    commit_grave_import,
)
from app.schemas.grave_schema import (
    GraveRead,
    GravePaginatedRead,
    GraveWithInformerRead,
    GraveWithInformerPaginatedRead,
    GraveInformerDetailRead,
    DeletedGraveWithInformerRead,
    GraveImportDiffResponse,
    GraveImportCommitResponse,
)
from app.utils.auth_dependency import get_current_user

router = APIRouter(prefix="/graves", tags=["graves"])

# ============================================================
# PUBLIC - no login required. Anything registered here is
# reachable by anyone, so keep this list intentionally short.
# ============================================================

router.get("/search", response_model=GravePaginatedRead)(search_graves)
router.get("/find", response_model=GravePaginatedRead)(find_grave)
router.get("/suggestions", response_model=list[str])(get_public_grave_search_suggestions)

# Public reservation submission form - intentionally open, no login.
router.post(
    "/with-informer", response_model=GraveInformerDetailRead, status_code=201
)(create_grave_with_informer)

# Public grave detail page uses this. KNOWN ISSUE (flagged, deferred by
# request): this currently also returns full informer PII (CNIC, phone,
# address) to anyone, not just the name/relationship the public page
# actually displays. Revisit before this goes live.
router.get(
    "/{grave_id}/with-informer", response_model=GraveInformerDetailRead
)(get_grave_with_informer)


# ============================================================
# ADMIN - requires a valid login cookie (see auth_dependency.py).
# Every route below returns 401 without a valid `token` cookie.
# ============================================================

router.get(
    "/", response_model=list[GraveRead], dependencies=[Depends(get_current_user)]
)(get_graves)

router.get(
    "/deleted",
    response_model=list[DeletedGraveWithInformerRead],
    dependencies=[Depends(get_current_user)],
)(get_deleted_graves_with_informers)

router.get(
    "/with-informers",
    response_model=list[GraveWithInformerRead],
    dependencies=[Depends(get_current_user)],
)(get_graves_with_informers)

router.get(
    "/with-informers/search",
    response_model=GraveWithInformerPaginatedRead,
    dependencies=[Depends(get_current_user)],
)(search_graves_with_informers)

router.get(
    "/with-informers/suggestions",
    response_model=list[str],
    dependencies=[Depends(get_current_user)],
)(get_grave_search_suggestions)

router.get(
    "/dashboard/stats",
    dependencies=[Depends(get_current_user)],
)(get_dashboard_stats)

router.get(
    "/with-informers/summary",
    response_model=dict[str, int],
    dependencies=[Depends(get_current_user)],
)(get_grave_summary_counts)

router.get(
    "/with-informers/export",
    dependencies=[Depends(get_current_user)],
)(export_graves_with_informers_csv)

router.get(
    "/import/template",
    dependencies=[Depends(get_current_user)],
)(download_grave_import_template)

router.post(
    "/import/diff",
    response_model=GraveImportDiffResponse,
    dependencies=[Depends(get_current_user)],
)(preview_grave_import_diff)

router.post(
    "/import/commit",
    response_model=GraveImportCommitResponse,
    dependencies=[Depends(get_current_user)],
)(commit_grave_import)

router.patch(
    "/{grave_id}/with-informer",
    response_model=GraveInformerDetailRead,
    dependencies=[Depends(get_current_user)],
)(update_grave_with_informer)

router.post(
    "/{grave_id}/erase", dependencies=[Depends(get_current_user)]
)(erase_grave)

router.post(
    "/{grave_id}/restore", dependencies=[Depends(get_current_user)]
)(restore_grave)

router.delete(
    "/{grave_id}/permanent", dependencies=[Depends(get_current_user)]
)(permanent_delete_grave)

router.delete(
    "/{grave_id}", dependencies=[Depends(get_current_user)]
)(delete_grave)