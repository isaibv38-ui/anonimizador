import os
import pymupdf
from PIL import Image
from ..domain.models import Page, Word


class TesseractOCR:
    def __init__(self, language: str = "spa", dpi: int = 300,
                 tessdata: str | None = None):
        self.language = language
        self.dpi = dpi
        self.tessdata = tessdata
        if tessdata is not None and '"' in str(tessdata):
            raise ValueError("La ruta tessdata no debe contener comillas.")

    def read(self, page: pymupdf.Page) -> Page:
        # Digital PDFs remain readable even if the OCR dependency is absent.
        import pytesseract

        if executable := os.getenv("TESSERACT_CMD"):
            pytesseract.pytesseract.tesseract_cmd = executable
        pix = page.get_pixmap(dpi=self.dpi, colorspace=pymupdf.csRGB, alpha=False)
        image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        config = f'--tessdata-dir "{self.tessdata}"' if self.tessdata else ""
        data = pytesseract.image_to_data(image, lang=self.language,
                                        config=config, output_type=pytesseract.Output.DICT,
                                        timeout=120)
        lines = {}
        block_ids = {}
        words = []
        sx, sy = page.rect.width / pix.width, page.rect.height / pix.height
        for i, value in enumerate(data["text"]):
            if not value.strip():
                continue
            key = tuple(data[k][i] for k in ("block_num", "par_num", "line_num"))
            block = block_ids.setdefault(key[:2], len(block_ids))
            index = len(lines.get(key, []))
            lines.setdefault(key, []).append(value)
            x, y, w, h = (data[k][i] for k in ("left", "top", "width", "height"))
            # Rendered images follow rotation; native text uses unrotated points.
            rect = pymupdf.Rect(x*sx, y*sy, (x+w)*sx, (y+h)*sy) * page.derotation_matrix
            words.append(Word(value, tuple(rect), block, int(key[2]) - 1, index))
        return Page(page.number + 1, "\n".join(" ".join(line) for line in lines.values()),
                    tuple(words), True, page.cropbox.width, page.cropbox.height, page.rotation)
