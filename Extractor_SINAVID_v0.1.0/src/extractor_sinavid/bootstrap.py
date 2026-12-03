from .application.extract import ExtractHistory
from .infrastructure.pdf_reader import PdfReader
from .sinavid.parser import SinavidParser


def build_extractor() -> ExtractHistory:
    return ExtractHistory(PdfReader(), SinavidParser())
