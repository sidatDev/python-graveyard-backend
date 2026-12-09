# app\seed-data\scripts\import_graves_with_surname.py
"""
Import non-duplicate grave records from `documents/grave_records_with_surname.xlsx`
(sheets: `All` and `Still Birth`) into the `graves` table in Supabase.

Ignores `Qaber No` (`old_grave_id = None`, `grave_id = None`) and deduplicates
against existing database rows by `(deceased_name, date_buried)` using:
1. Exact normalized match (lowercase, collapsed whitespace)
2. Compact match (alphanumeric-only lowercase)
3. Same-date fuzzy match (`SequenceMatcher >= 0.85`)
"""

import argparse
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd
from sqlmodel import Session, select


def find_project_root(start: Path) -> Path:
    """Walk upwards from `start` until `app/db/connection.py` is found."""
    current = start.resolve()
    for candidate in [current, *current.parents]:
        if (candidate / "app" / "db" / "connection.py").exists():
            return candidate
    raise RuntimeError(f"Could not locate project root from {start}")


SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = find_project_root(SCRIPT_DIR)
sys.path.insert(0, str(PROJECT_ROOT))

from app.db.connection import engine  # noqa: E402
from app.models.grave_model import Grave  # noqa: E402

DEFAULT_EXCEL_PATH = PROJECT_ROOT.parent / "documents" / "grave_records_with_surname.xlsx"
FUZZY_THRESHOLD = 0.85
BATCH_SIZE = 200
SKIP_NAME_PATTERNS = {"grave unusable due to geological reasons."}


def normalize_text(value: object) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return re.sub(r"\s+", " ", str(value).strip().lower())


def compact_text(value: object) -> str:
    return re.sub(r"[^a-z0-9]", "", normalize_text(value))


def clean_optional_str(value: object) -> str | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    return text if text else None


def load_excel_sheets(path: Path) -> pd.DataFrame:
    """Load `All` and `Still Birth` sheets into a single dataframe."""
    frames = [
        pd.read_excel(path, sheet_name=sheet)
        for sheet in ("All", "Still Birth")
    ]
    return pd.concat(frames, ignore_index=True)


def is_duplicate_in_db(
    name_norm: str,
    name_compact: str,
    date_buried,
    db_exact: set,
    db_compact: set,
    db_by_date: dict,
) -> tuple[bool, str]:
    """Return (True, reason) if the record matches an existing DB row."""
    if (name_norm, date_buried) in db_exact:
        return True, "exact"
    if (name_compact, date_buried) in db_compact:
        return True, "compact"
    for existing_name in db_by_date.get(date_buried, ()):
        if SequenceMatcher(None, name_norm, existing_name).ratio() >= FUZZY_THRESHOLD:
            return True, "fuzzy"
    return False, ""


def filter_new_graves(df: pd.DataFrame, existing_rows: list[tuple]) -> tuple[list[Grave], dict]:
    """Filter out blank, non-burial, and duplicate rows, returning Grave objects."""
    db_exact = {(normalize_text(n), d) for n, d in existing_rows}
    db_compact = {(compact_text(n), d) for n, d in existing_rows}
    db_by_date: dict = {}
    for n, d in existing_rows:
        db_by_date.setdefault(d, []).append(normalize_text(n))

    stats = {"blank": 0, "non_burial": 0, "file_dup": 0, "exact": 0, "compact": 0, "fuzzy": 0}
    seen_in_file: set = set()
    to_insert: list[Grave] = []

    for _, row in df.iterrows():
        raw_name = clean_optional_str(row.get("Name of Deceased"))
        if not raw_name:
            stats["blank"] += 1
            continue

        name_norm = normalize_text(raw_name)
        if name_norm in SKIP_NAME_PATTERNS:
            stats["non_burial"] += 1
            continue

        parsed_date = pd.to_datetime(row.get("Date Buried"), errors="coerce")
        date_buried = parsed_date.date() if pd.notna(parsed_date) else None
        name_compact = compact_text(raw_name)

        if (name_compact, date_buried) in seen_in_file:
            stats["file_dup"] += 1
            continue
        seen_in_file.add((name_compact, date_buried))

        is_dup, reason = is_duplicate_in_db(
            name_norm, name_compact, date_buried, db_exact, db_compact, db_by_date
        )
        if is_dup:
            stats[reason] += 1
            continue

        to_insert.append(
            Grave(
                grave_id=None,
                old_grave_id=None,
                deceased_name=raw_name,
                deceased_surname=clean_optional_str(row.get("Surname")),
                date_buried=date_buried,
                native_place=clean_optional_str(row.get("Village")),
            )
        )

    return to_insert, stats


def main():
    parser = argparse.ArgumentParser(description="Import non-duplicate graves with surname.")
    parser.add_argument("--excel", type=Path, default=DEFAULT_EXCEL_PATH)
    parser.add_argument("--apply", action="store_true", help="Commit changes to the database.")
    args = parser.parse_args()

    df = load_excel_sheets(args.excel)
    print(f"Loaded {len(df)} total rows from {args.excel}")

    with Session(engine) as session:
        existing_rows = session.exec(select(Grave.deceased_name, Grave.date_buried)).all()
        print(f"Existing DB rows: {len(existing_rows)}")

        to_insert, stats = filter_new_graves(df, existing_rows)
        print(f"Skipped stats: {stats}")
        print(f"New non-duplicate rows to insert: {len(to_insert)}")

        for g in to_insert[:5]:
            print(f"  sample: name={g.deceased_name!r}, surname={g.deceased_surname!r}, "
                  f"date={g.date_buried}, village={g.native_place!r}")

        if not args.apply:
            print("\nDRY RUN: No records written. Re-run with --apply to insert.")
            return

        inserted = 0
        for i in range(0, len(to_insert), BATCH_SIZE):
            batch = to_insert[i:i + BATCH_SIZE]
            session.add_all(batch)
            session.commit()
            inserted += len(batch)
            print(f"  committed {inserted}/{len(to_insert)}")

        print(f"Done. Inserted {inserted} new grave records.")


if __name__ == "__main__":
    main()
