"""Read visual rows from the words of a PDF structure JSON.

PDF blocks and their ``lines`` are extraction units, not necessarily table rows.
Only geometry, not array order or fixed page coordinates, determines placement.
"""
from dataclasses import dataclass
from math import isfinite
from statistics import median


@dataclass(frozen=True)
class PositionedWord:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def cx(self):
        return (self.x0 + self.x1) / 2

    @property
    def cy(self):
        return (self.y0 + self.y1) / 2


@dataclass(frozen=True)
class VisualRow:
    words: tuple[PositionedWord, ...]

    @property
    def text(self):
        return " ".join(word.text for word in self.words)

    @property
    def x0(self):
        return min(word.x0 for word in self.words)

    @property
    def y0(self):
        return min(word.y0 for word in self.words)

    @property
    def y1(self):
        return max(word.y1 for word in self.words)

    @property
    def height(self):
        return median(word.y1 - word.y0 for word in self.words)


def page_number(page: dict, fallback: int) -> int:
    if "page" in page and "number" in page and page["page"] != page["number"]:
        raise ValueError("Los campos page y number de una página deben coincidir.")
    number = page.get("page", page.get("number", fallback))
    if isinstance(number, bool) or not isinstance(number, int) or number < 1:
        raise ValueError("Cada página debe tener un número entero positivo.")
    if "number" in page and (isinstance(page["number"], bool) or not isinstance(page["number"], int)):
        raise ValueError("Cada página debe tener un número entero positivo.")
    return number


def visual_rows(page: dict) -> tuple[list[VisualRow], bool]:
    """Return geometrically ordered rows and whether any coordinates were invalid."""
    blocks = page.get("blocks", [])
    if not isinstance(blocks, list):
        raise ValueError("El campo blocks debe ser una lista.")
    words, incomplete = [], False
    for block in blocks:
        if not isinstance(block, dict) or not isinstance(block.get("lines", []), list):
            raise ValueError("Cada bloque debe contener una lista de líneas.")
        for line in block.get("lines", []):
            if not isinstance(line, dict) or not isinstance(line.get("words", []), list):
                raise ValueError("Cada línea debe contener una lista de palabras.")
            for word in line.get("words", []):
                if not isinstance(word, dict) or not isinstance(word.get("text"), str):
                    raise ValueError("Cada palabra debe contener texto.")
                text = word["text"].strip()
                if not text:
                    continue
                coords = tuple(word.get(key) for key in ("x0", "y0", "x1", "y1"))
                if not all(isinstance(value, (float, int)) and not isinstance(value, bool)
                           and isfinite(value) for value in coords):
                    incomplete = True
                    continue
                x0, y0, x1, y1 = coords
                if x1 <= x0 or y1 <= y0:
                    incomplete = True
                    continue
                words.append(PositionedWord(text, *coords))
    if not words:
        return [], incomplete
    tolerance = max(1.0, median(word.y1 - word.y0 for word in words) * 0.4)
    groups = []
    for word in sorted(words, key=lambda item: (item.cy, item.x0)):
        if groups and abs(word.cy - median(item.cy for item in groups[-1])) <= tolerance:
            groups[-1].append(word)
        else:
            groups.append([word])
    return [VisualRow(tuple(sorted(group, key=lambda word: word.x0))) for group in groups], incomplete


def fallback_text(page: dict, rows: list[VisualRow]) -> str:
    if rows:
        return "\n".join(row.text for row in rows)
    if isinstance(page.get("text"), str):
        return page["text"]
    return "\n".join(
        line.get("text", "")
        for block in page.get("blocks", [])
        for line in block.get("lines", [])
        if isinstance(line.get("text", ""), str)
    )
