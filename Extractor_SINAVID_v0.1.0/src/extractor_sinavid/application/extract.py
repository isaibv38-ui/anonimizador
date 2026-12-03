from pathlib import Path
from ..domain.models import Result
from ..domain.ports import DocumentReader, HistoryParser


class ExtractHistory:
    def __init__(self, reader: DocumentReader, parser: HistoryParser):
        self.reader = reader
        self.parser = parser

    def run(self, path: Path) -> Result:
        pages, read_warnings = self.reader.read(path)
        periods, parse_warnings = self.parser.parse(pages)
        return Result(pages, periods, read_warnings + parse_warnings, source_filename=path.name)
