from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class Word:
    text: str
    bbox: tuple[float, float, float, float]
    block: int = 0
    line: int = 0
    index: int = 0


@dataclass(frozen=True)
class Page:
    number: int
    text: str
    words: tuple[Word, ...] = ()
    used_ocr: bool = False
    width: float = 0.0
    height: float = 0.0
    rotation: int = 0


@dataclass(frozen=True)
class Period:
    institution: str
    start_date: date
    end_date: date | None
    source_page: int
    raw_text: str
    base_salary: Decimal | None = None
    payroll_unit: str | None = None


@dataclass
class Result:
    pages: list[Page] = field(default_factory=list)
    periods: list[Period] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    source_filename: str = ""
