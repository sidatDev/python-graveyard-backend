import io
import re
from datetime import date as date_type
from difflib import SequenceMatcher
from typing import Any, Optional

import pandas as pd
from fastapi import Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.db.connection import get_session
from app.enums.grave_enums import IdentificationType
from app.models.grave_model import Grave
from app.utils.activity_logger import get_actor_from_request, record_platform_log
from app.schemas.grave_schema import (
    GraveImportCommitRequest,
    GraveImportCommitResponse,
    GraveImportDiffItem,
    GraveImportDiffResponse,
    GraveImportDiffSummary,
    GraveImportExistingSummary,
    GraveImportRowData,
)

EXCEL_COLUMNS: list[str] = [
    "grave_id",
    "old_grave_id",
    "google_map_location",
    "zone_id",
    "deceased_name",
    "deceased_surname",
    "father_or_husband_name",
    "date_of_birth",
    "date_of_death",
    "date_buried",
    "islamic_date_of_death",
    "identification_type",
    "identification_number",
    "gender",
    "reason_of_death",
    "neighbor_grave_id_1",
    "neighbor_grave_id_2",
    "native_place",
]

INT_COLUMNS = {"grave_id", "neighbor_grave_id_1", "neighbor_grave_id_2"}
DATE_COLUMNS = {"date_of_birth", "date_of_death", "date_buried"}
FUZZY_THRESHOLD = 0.85

HEADER_ALIASES: dict[str, str] = {
    "grave id": "grave_id",
    "old grave id": "old_grave_id",
    "qaber no": "old_grave_id",
    "zone": "zone_id",
    "deceased name": "deceased_name",
    "name of deceased": "deceased_name",
    "surname": "deceased_surname",
    "father/husband name": "father_or_husband_name",
    "date of birth": "date_of_birth",
    "date of death": "date_of_death",
    "deceased date of death": "date_of_death",
    "date buried": "date_buried",
    "identification type": "identification_type",
    "identification number": "identification_number",
    "deceased gender": "gender",
    "native place": "native_place",
    "deceased native place": "native_place",
    "village": "native_place",
}


def _normalize_column_name(col: Any) -> str:
    raw = str(col).strip()
    lowered = re.sub(r"\s+", " ", raw.lower())
    return HEADER_ALIASES.get(lowered, lowered if lowered in EXCEL_COLUMNS else raw)


def _norm_text(value: Any) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return re.sub(r"\s+", " ", str(value).strip().lower())


def _compact_text(value: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", _norm_text(value))


def _clean_str(value: Any) -> Optional[str]:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    return text if text else None


def _parse_optional_int(value: Any, col: str) -> tuple[Optional[int], Optional[str]]:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None, None
    s = str(value).strip()
    if not s:
        return None, None
    try:
        num = float(s)
        if not num.is_integer():
            return None, f"{col} must be a whole number (got '{s}')"
        return int(num), None
    except ValueError:
        return None, f"{col} must be an integer (got '{s}')"


def _parse_optional_date(value: Any, col: str) -> tuple[Optional[date_type], Optional[str]]:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None, None
    if isinstance(value, str) and not value.strip():
        return None, None
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return None, f"{col} has invalid date '{value}'"
    return parsed.date(), None


def _to_existing_summary(g: Grave) -> GraveImportExistingSummary:
    return GraveImportExistingSummary(
        id=g.id,
        grave_id=g.grave_id,
        old_grave_id=g.old_grave_id,
        deceased_name=g.deceased_name,
        deceased_surname=g.deceased_surname,
        date_buried=g.date_buried,
        identification_number=g.identification_number,
        native_place=g.native_place,
    )


TEMPLATE_COLUMNS: list[str] = [col for col in EXCEL_COLUMNS if col != "grave_id"]


def download_grave_import_template() -> Response:
    """Download an Excel (.xlsx) template with user-fillable `graves` columns."""
    sample = {col: "" for col in TEMPLATE_COLUMNS}
    sample.update({
        "deceased_name": "Example Deceased Name",
        "deceased_surname": "Surname",
        "father_or_husband_name": "Father Name",
        "identification_type": "cnic",
    })
    df = pd.DataFrame([sample], columns=TEMPLATE_COLUMNS)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Graves")
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="graves-import-template.xlsx"'},
    )


def _parse_excel_row(raw_row: dict[str, Any]) -> tuple[GraveImportRowData, Optional[str]]:
    errors: list[str] = []
    parsed: dict[str, Any] = {}

    for col in EXCEL_COLUMNS:
        val = raw_row.get(col)
        if col in INT_COLUMNS:
            int_val, err = _parse_optional_int(val, col)
            if err:
                errors.append(err)
            parsed[col] = int_val
        elif col in DATE_COLUMNS:
            date_val, err = _parse_optional_date(val, col)
            if err:
                errors.append(err)
            parsed[col] = date_val
        elif col == "identification_type":
            id_type_str = _clean_str(val)
            if id_type_str:
                try:
                    parsed[col] = IdentificationType(id_type_str.lower())
                except ValueError:
                    errors.append(
                        f"identification_type must be one of: cnic, passport, nicop, other (got '{id_type_str}')"
                    )
                    parsed[col] = None
            else:
                parsed[col] = None
        elif col == "gender":
            g_str = _clean_str(val)
            parsed[col] = g_str.lower() if g_str else None
        else:
            parsed[col] = _clean_str(val)

    name = parsed.get("deceased_name") or ""
    if not name:
        errors.insert(0, "deceased_name is required")
        parsed["deceased_name"] = ""

    return GraveImportRowData(**parsed), ("; ".join(errors) if errors else None)


def _read_uploaded_spreadsheet(body: bytes, filename: str = "") -> pd.DataFrame:
    """Read uploaded .xlsx (via openpyxl) or .csv bytes into a DataFrame."""
    lower_name = filename.lower()
    if body.startswith(b"\xd0\xcf\x11\xe0"):
        raise HTTPException(
            status_code=400,
            detail="Legacy .xls format is not supported. Please save the file as .xlsx (Excel Workbook).",
        )
    if lower_name.endswith(".csv") and not body.startswith(b"PK"):
        return pd.read_csv(io.BytesIO(body))
    try:
        return pd.read_excel(io.BytesIO(body), engine="openpyxl")
    except Exception:
        if not body.startswith(b"PK"):
            return pd.read_csv(io.BytesIO(body))
        raise


async def preview_grave_import_diff(
    request: Request,
    session: Session = Depends(get_session),
) -> GraveImportDiffResponse:
    """Parse an uploaded .xlsx file and compare rows against `graves` for diff/conflicts."""
    body = await request.body()
    if not body:
        raise HTTPException(status_code=400, detail="Empty file uploaded.")

    filename = request.headers.get("x-file-name", "")
    try:
        df = _read_uploaded_spreadsheet(body, filename)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not read Excel file: {exc}")

    df.columns = [_normalize_column_name(c) for c in df.columns]
    if "deceased_name" not in df.columns:
        raise HTTPException(
            status_code=400,
            detail="Missing required column 'deceased_name'. Please use the Excel template.",
        )

    existing_graves = session.exec(select(Grave)).all()
    db_by_exact: dict[tuple[str, Any], Grave] = {}
    db_by_compact: dict[tuple[str, Any], Grave] = {}
    db_by_date: dict[Any, list[Grave]] = {}
    db_by_id_num: dict[str, Grave] = {}
    db_by_grave_id: dict[int, Grave] = {}

    for g in existing_graves:
        n_norm = _norm_text(g.deceased_name)
        n_comp = _compact_text(g.deceased_name)
        db_by_exact.setdefault((n_norm, g.date_buried), g)
        db_by_compact.setdefault((n_comp, g.date_buried), g)
        db_by_date.setdefault(g.date_buried, []).append(g)
        if g.identification_number:
            db_by_id_num[_norm_text(g.identification_number)] = g
        if g.grave_id is not None:
            db_by_grave_id[g.grave_id] = g

    seen_in_file_name_date: dict[tuple[str, Any], int] = {}
    seen_in_file_id_num: dict[str, int] = {}
    items: list[GraveImportDiffItem] = []
    counts = {"new": 0, "duplicate": 0, "conflict": 0, "invalid": 0}

    for idx, row in df.iterrows():
        row_num = int(idx) + 2  # Excel row number (1-indexed + header)
        row_dict = row.to_dict()
        row_data, validation_err = _parse_excel_row(row_dict)

        if validation_err:
            counts["invalid"] += 1
            items.append(GraveImportDiffItem(
                row_number=row_num,
                status="invalid",
                reason=validation_err,
                excel_row=row_data,
            ))
            continue

        n_norm = _norm_text(row_data.deceased_name)
        n_comp = _compact_text(row_data.deceased_name)
        id_num_norm = _norm_text(row_data.identification_number)

        # 1. Intra-file duplicate checks
        if (n_comp, row_data.date_buried) in seen_in_file_name_date:
            first_row = seen_in_file_name_date[(n_comp, row_data.date_buried)]
            counts["duplicate"] += 1
            items.append(GraveImportDiffItem(
                row_number=row_num,
                status="duplicate",
                reason=f"Duplicate of Excel row {first_row} (same deceased_name & date_buried)",
                excel_row=row_data,
            ))
            continue

        if id_num_norm and id_num_norm in seen_in_file_id_num:
            first_row = seen_in_file_id_num[id_num_norm]
            counts["duplicate"] += 1
            items.append(GraveImportDiffItem(
                row_number=row_num,
                status="duplicate",
                reason=f"Duplicate identification_number from Excel row {first_row}",
                excel_row=row_data,
            ))
            continue

        seen_in_file_name_date[(n_comp, row_data.date_buried)] = row_num
        if id_num_norm:
            seen_in_file_id_num[id_num_norm] = row_num

        # 2. DB exact/compact duplicate checks
        if (n_norm, row_data.date_buried) in db_by_exact:
            match = db_by_exact[(n_norm, row_data.date_buried)]
            counts["duplicate"] += 1
            items.append(GraveImportDiffItem(
                row_number=row_num,
                status="duplicate",
                reason="Exact match (deceased_name & date_buried) already exists in database",
                excel_row=row_data,
                existing_row=_to_existing_summary(match),
            ))
            continue

        if (n_comp, row_data.date_buried) in db_by_compact:
            match = db_by_compact[(n_comp, row_data.date_buried)]
            counts["duplicate"] += 1
            items.append(GraveImportDiffItem(
                row_number=row_num,
                status="duplicate",
                reason="Normalized match (deceased_name & date_buried) already exists in database",
                excel_row=row_data,
                existing_row=_to_existing_summary(match),
            ))
            continue

        if id_num_norm and id_num_norm in db_by_id_num:
            match = db_by_id_num[id_num_norm]
            is_same_person = _compact_text(match.deceased_name) == n_comp
            status = "duplicate" if is_same_person else "conflict"
            counts[status] += 1
            items.append(GraveImportDiffItem(
                row_number=row_num,
                status=status,
                reason="identification_number already exists in database",
                excel_row=row_data,
                existing_row=_to_existing_summary(match),
            ))
            continue

        # 3. Conflict checks (same grave_id or same-date fuzzy name match)
        if row_data.grave_id is not None and row_data.grave_id in db_by_grave_id:
            match = db_by_grave_id[row_data.grave_id]
            counts["conflict"] += 1
            items.append(GraveImportDiffItem(
                row_number=row_num,
                status="conflict",
                reason=f"grave_id {row_data.grave_id} is already assigned in database",
                excel_row=row_data,
                existing_row=_to_existing_summary(match),
            ))
            continue

        fuzzy_match: Optional[Grave] = None
        best_ratio = 0.0
        for candidate in db_by_date.get(row_data.date_buried, ()):
            ratio = SequenceMatcher(None, n_norm, _norm_text(candidate.deceased_name)).ratio()
            if ratio >= FUZZY_THRESHOLD and ratio > best_ratio:
                best_ratio = ratio
                fuzzy_match = candidate

        if fuzzy_match is not None:
            counts["conflict"] += 1
            items.append(GraveImportDiffItem(
                row_number=row_num,
                status="conflict",
                reason=f"Possible duplicate on same date_buried ({int(best_ratio * 100)}% name match)",
                excel_row=row_data,
                existing_row=_to_existing_summary(fuzzy_match),
            ))
            continue

        counts["new"] += 1
        items.append(GraveImportDiffItem(
            row_number=row_num,
            status="new",
            excel_row=row_data,
        ))

    return GraveImportDiffResponse(
        summary=GraveImportDiffSummary(
            total=len(items),
            new=counts["new"],
            duplicate=counts["duplicate"],
            conflict=counts["conflict"],
            invalid=counts["invalid"],
        ),
        rows=items,
    )


def commit_grave_import(
    payload: GraveImportCommitRequest,
    request: Request,
    session: Session = Depends(get_session),
) -> GraveImportCommitResponse:
    """Insert user-confirmed rows from Diff View into `graves`."""
    if not payload.rows:
        raise HTTPException(status_code=400, detail="No rows selected for import.")

    graves = [Grave(**row.model_dump()) for row in payload.rows]
    try:
        session.add_all(graves)
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Database constraint error (e.g. duplicate identification_number): {exc.orig}",
        )

    actor = get_actor_from_request(request)
    actor_label = actor.full_name if actor else "Admin"
    record_platform_log(
        session,
        category="import",
        action="bulk_imported",
        message=f"{actor_label} imported {len(graves)} grave record(s) from Excel",
        target_type="grave",
        request=request,
        metadata={"inserted_count": len(graves)},
    )

    return GraveImportCommitResponse(inserted=len(graves))
