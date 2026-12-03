"""Shared JSON format for the desktop application and the extraction command."""
import json
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from pathlib import Path

from ..domain.models import Result
from .structure import page_to_dict


def result_to_dict(result: Result) -> dict:
    """Return a JSON-compatible document with periods and the full word structure."""
    periods = []
    for period in result.periods:
        periods.append({key: value.isoformat() if isinstance(value, date)
                        else str(value) if isinstance(value, Decimal) else value
                        for key, value in asdict(period).items()})
    pages = [page_to_dict(page) for page in result.pages]
    return {
        "schema_version": 2,
        "metadata": {
            "filename": result.source_filename,
            "format": "PDF",
            "coordinate_unit": "pt",
            "coordinate_origin": "top-left",
            "coordinate_space": "unrotated",
            "page_count": len(pages),
            "total_words": sum(page["word_count"] for page in pages),
        },
        "periods": periods,
        "warnings": list(result.warnings),
        "pages": pages,
    }


def save_json(payload: dict, path: Path) -> None:
    """Create an output file without replacing any existing document."""
    encoded = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        stream.write(encoded)


def export_json(result: Result, path: Path) -> None:
    save_json(result_to_dict(result), path)
