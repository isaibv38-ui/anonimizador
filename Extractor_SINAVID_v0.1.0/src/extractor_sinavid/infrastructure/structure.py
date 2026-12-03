"""Build the same blocks, lines and words for native text and OCR results."""
from collections import defaultdict

from ..domain.models import Page, Word


def _word_to_dict(word: Word) -> dict:
    x0, y0, x1, y1 = word.bbox
    return {
        "word": word.index,
        "text": word.text,
        "x0": round(x0, 3), "y0": round(y0, 3),
        "x1": round(x1, 3), "y1": round(y1, 3),
        "width": round(x1 - x0, 3), "height": round(y1 - y0, 3),
    }


def _bbox(words: list[dict]) -> dict:
    return {"x0": min(w["x0"] for w in words), "y0": min(w["y0"] for w in words),
            "x1": max(w["x1"] for w in words), "y1": max(w["y1"] for w in words)}


def page_to_dict(page: Page) -> dict:
    grouped = defaultdict(lambda: defaultdict(list))
    for word in page.words:
        grouped[word.block][word.line].append(word)
    blocks = []
    for block_id, grouped_lines in sorted(grouped.items()):
        lines, block_words = [], []
        for line_id, line_words in sorted(grouped_lines.items()):
            words = [_word_to_dict(word) for word in sorted(line_words, key=lambda w: w.index)]
            lines.append({"line": line_id, "text": " ".join(w["text"] for w in words),
                          "bbox": _bbox(words), "word_count": len(words), "words": words})
            block_words.extend(words)
        blocks.append({"block": block_id, "bbox": _bbox(block_words),
                       "line_count": len(lines), "word_count": len(block_words),
                       "text": "\n".join(line["text"] for line in lines), "lines": lines})
    return {
        # Retain schema 1 fields and the manual export's page/method fields.
        "number": page.number, "page": page.number, "used_ocr": page.used_ocr,
        "method": "ocr" if page.used_ocr else "native",
        "width": page.width, "height": page.height, "rotation": page.rotation,
        "text": "\n".join(block["text"] for block in blocks) if blocks else page.text,
        "block_count": len(blocks), "word_count": len(page.words), "blocks": blocks,
    }
