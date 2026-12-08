"""CSV export of the three reconciliation tables, with spreadsheet-safe text."""
import csv
from contextlib import suppress
from pathlib import Path
from datetime import date
from decimal import Decimal

from .models import HEADERS, ISSUE_HEADERS, EVIDENCE_HEADERS

TABLES = {"rows": HEADERS, "issues": ISSUE_HEADERS, "evidence": EVIDENCE_HEADERS}


def display(row):
    return tuple("" if v is None else v.strftime("%d/%m/%Y") if isinstance(v, date) else str(v) for v in row)


def safe(value):
    if isinstance(value, (int, float, Decimal)):
        return str(value)
    text = display((value,))[0]
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text


def export_table(result, table, path, reviews=None):
    headers = TABLES[table] + (("revision_manual",) if table == "issues" else ())
    reviews = reviews or {}
    path = Path(path)
    created = False
    try:
        with path.open("x", encoding="utf-8-sig", newline="") as stream:
            created = True
            writer = csv.writer(stream)
            writer.writerow(headers)
            for index, row in enumerate(getattr(result, table)):
                if table == "issues":
                    row = (*row, reviews.get(index, ""))
                writer.writerow(tuple(safe(v) for v in row))
    except BaseException:
        if created:
            with suppress(OSError):
                path.unlink(missing_ok=True)
        raise
