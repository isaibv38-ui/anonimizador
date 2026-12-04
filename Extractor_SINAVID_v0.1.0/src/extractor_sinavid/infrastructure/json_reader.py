"""Read the JSON produced by the PDF extractor, without requiring the PDF."""
from __future__ import annotations

import json
import math
from pathlib import Path

from ..domain.models import Page, Word


def load_document(path: Path) -> dict:
    def invalid_number(value):
        raise ValueError(f"Número no válido en el JSON: {value}.")

    document = json.loads(Path(path).read_text(encoding="utf-8-sig"), parse_constant=invalid_number)
    validate_document(document)
    return document


def validate_document(document: dict) -> None:
    if not isinstance(document, dict) or not isinstance(document.get("pages"), list):
        raise ValueError("Se esperaba un JSON de extracción PDF con una lista 'pages'.")
    if not isinstance(document.get("metadata", {}), dict):
        raise ValueError("El campo 'metadata' debe ser un objeto.")
    if not all(isinstance(page, dict) for page in document["pages"]):
        raise ValueError("Cada elemento de 'pages' debe ser un objeto.")


def _number(value, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"Coordenada o dimensión no válida: {label}.")
    return float(value)


def pages_from_document(document: dict) -> list[Page]:
    """Adapt the original and v2 word schemas to the desktop's Page model."""
    validate_document(document)
    pages = []
    for page_index, source in enumerate(document["pages"], start=1):
        number = source.get("page", source.get("number", page_index))
        if isinstance(number, bool) or not isinstance(number, int) or number < 1:
            raise ValueError("El número de página debe ser un entero positivo.")
        if "number" in source and (isinstance(source["number"], bool) or source["number"] != number):
            raise ValueError("Los campos 'page' y 'number' deben identificar la misma página.")
        blocks = source.get("blocks", [])
        if not isinstance(blocks, list):
            raise ValueError(f"Página {number}: 'blocks' debe ser una lista.")
        words, text_lines = [], []
        for bi, block in enumerate(blocks):
            if not isinstance(block, dict) or not isinstance(block.get("lines", []), list):
                raise ValueError(f"Página {number}: bloque no válido.")
            for li, line in enumerate(block.get("lines", [])):
                if not isinstance(line, dict) or not isinstance(line.get("words", []), list):
                    raise ValueError(f"Página {number}: línea no válida.")
                line_words = []
                for wi, word in enumerate(line.get("words", [])):
                    if not isinstance(word, dict) or not isinstance(word.get("text"), str):
                        raise ValueError(f"Página {number}: palabra no válida.")
                    bbox = tuple(_number(word.get(key), key) for key in ("x0", "y0", "x1", "y1"))
                    if bbox[2] < bbox[0] or bbox[3] < bbox[1]:
                        raise ValueError(f"Página {number}: coordenadas de palabra invertidas.")
                    words.append(Word(word["text"], bbox, bi, li, wi))
                    line_words.append(word["text"])
                text_lines.append(" ".join(line_words) if line_words else str(line.get("text", "")))
        text = source.get("text")
        if not isinstance(text, str):
            text = "\n".join(text_lines)
        width = _number(source.get("width", 0), "width")
        height = _number(source.get("height", 0), "height")
        rotation = source.get("rotation", 0)
        if isinstance(rotation, bool) or rotation not in (0, 90, 180, 270):
            raise ValueError(f"Página {number}: rotación no válida.")
        pages.append(Page(number, text, tuple(words),
                          bool(source.get("used_ocr", source.get("method") == "ocr")),
                          width, height, rotation))
    return pages
