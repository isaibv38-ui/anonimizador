import json
from dataclasses import asdict
from pathlib import Path
from ..domain.models import Result


def export_json(result: Result, path: Path) -> None:
    payload = {"schema_version": 1, "periods": [asdict(p) for p in result.periods],
               "warnings": result.warnings,
               "pages": [{"number": p.number, "used_ocr": p.used_ocr} for p in result.pages]}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
