import os
import pymupdf
import pytesseract
from PIL import Image
from ..domain.models import Page, Word


class TesseractOCR:
    def __init__(self, language: str = "spa", dpi: int = 300):
        self.language = language
        self.dpi = dpi
        if executable := os.getenv("TESSERACT_CMD"):
            pytesseract.pytesseract.tesseract_cmd = executable

    def read(self, page: pymupdf.Page) -> Page:
        pix = page.get_pixmap(dpi=self.dpi, colorspace=pymupdf.csRGB, alpha=False)
        image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        data = pytesseract.image_to_data(image, lang=self.language,
                                        output_type=pytesseract.Output.DICT, timeout=120)
        lines = {}
        words = []
        sx, sy = page.rect.width / pix.width, page.rect.height / pix.height
        for i, value in enumerate(data["text"]):
            if not value.strip():
                continue
            key = tuple(data[k][i] for k in ("block_num", "par_num", "line_num"))
            lines.setdefault(key, []).append(value)
            x, y, w, h = (data[k][i] for k in ("left", "top", "width", "height"))
            words.append(Word(value, (x*sx, y*sy, (x+w)*sx, (y+h)*sy)))
        return Page(page.number + 1, "\n".join(" ".join(line) for line in lines.values()), tuple(words), True)
