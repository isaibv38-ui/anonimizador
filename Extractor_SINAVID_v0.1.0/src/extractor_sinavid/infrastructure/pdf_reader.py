from pathlib import Path
from dataclasses import replace
import pymupdf
from ..domain.models import Page, Word
from .ocr import TesseractOCR


class PdfReader:
    def __init__(self, ocr: TesseractOCR | None = None, min_chars: int = 40,
                 *, force_ocr: bool = False, tessdata: str | None = None):
        if min_chars < 0:
            raise ValueError("El umbral de OCR no puede ser negativo.")
        self.ocr = ocr if ocr is not None else TesseractOCR(tessdata=tessdata)
        self.min_chars = min_chars
        self.force_ocr = force_ocr

    def read(self, path: Path) -> tuple[list[Page], list[str]]:
        if not path.is_file() or path.suffix.lower() != ".pdf":
            raise ValueError("Seleccione un archivo PDF existente.")
        pages, warnings = [], []
        with pymupdf.open(path) as doc:
            if doc.needs_pass:
                raise ValueError("El PDF requiere una contrasena.")
            for page in doc:
                text = page.get_text(sort=True)
                words = tuple(Word(w[4], tuple(w[:4]), w[5], w[6], w[7])
                              for w in page.get_text("words", sort=True))
                native = Page(page.number + 1, text, words, width=page.cropbox.width,
                              height=page.cropbox.height, rotation=page.rotation)
                if self.force_ocr or sum(c.isalnum() for c in text) < self.min_chars:
                    try:
                        recognized = self.ocr.read(page)
                        if recognized.text.strip():
                            pages.append(replace(recognized, number=native.number,
                                                 width=native.width, height=native.height,
                                                 rotation=native.rotation))
                            continue
                        warnings.append(f"Pagina {native.number}: OCR sin texto.")
                    except Exception as exc:
                        warnings.append(f"Pagina {native.number}: OCR no disponible o fallido ({type(exc).__name__}).")
                pages.append(native)
        return pages, warnings
