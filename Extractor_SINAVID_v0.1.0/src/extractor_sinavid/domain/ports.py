from pathlib import Path
from typing import Protocol
from .models import Page, Period


class DocumentReader(Protocol):
    def read(self, path: Path) -> tuple[list[Page], list[str]]: ...


class HistoryParser(Protocol):
    def parse(self, pages: list[Page]) -> tuple[list[Period], list[str]]: ...
