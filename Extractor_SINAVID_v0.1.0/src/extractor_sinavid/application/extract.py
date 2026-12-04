from pathlib import Path
from ..domain.models import Result
from ..domain.ports import DocumentReader, HistoryParser
from ..infrastructure.export import result_to_dict
from ..infrastructure.json_reader import load_document, pages_from_document, validate_document


class ExtractHistory:
    def __init__(self, reader: DocumentReader, parser: HistoryParser):
        self.reader = reader
        self.parser = parser

    def run(self, path: Path) -> Result:
        path = Path(path)
        if path.suffix.lower() == ".json":
            return self.from_json(load_document(path))
        pages, read_warnings = self.reader.read(path)
        # The same JSON word structure is interpreted for PDF and JSON inputs.
        document = result_to_dict(Result(pages=pages, warnings=read_warnings, source_filename=path.name))
        periods, parse_warnings = self.parser.parse_json(document)
        return Result(pages, periods, read_warnings + parse_warnings, source_filename=path.name)

    def from_json(self, document: dict) -> Result:
        validate_document(document)
        pages = pages_from_document(document)
        periods, parse_warnings = self.parser.parse_json(document)
        read_warnings = document.get("warnings", [])
        if not isinstance(read_warnings, list) or not all(isinstance(warning, str) for warning in read_warnings):
            raise ValueError("El campo 'warnings' debe ser una lista de textos.")
        filename = document.get("metadata", {}).get("filename", "")
        if not isinstance(filename, str):
            raise ValueError("El nombre de archivo en 'metadata' debe ser texto.")
        return Result(pages, periods, list(dict.fromkeys(read_warnings + parse_warnings)), source_filename=filename)
