
import json
import argparse
from pathlib import Path

import pymupdf


def extract_words(page, force_ocr=False, tessdata=None):
    """Extrae palabras nativas o reconocidas mediante OCR."""

    words = page.get_text("words")
    method = "native"

    # Activar OCR si hay poco texto o se solicita expresamente.
    total_chars = sum(len(word[4]) for word in words)

    if total_chars < 30 or force_ocr:

        textpage = page.get_textpage_ocr(
            language="spa",
            dpi=300,
            full=True,
            tessdata=tessdata
        )

        words = page.get_text(
            "words",
            textpage=textpage
        )

        method = "ocr"

    return words, method


def get_bbox(words):
    """Calcula el rectángulo que contiene las palabras."""

    return {
        "x0": min(w["x0"] for w in words),
        "y0": min(w["y0"] for w in words),
        "x1": max(w["x1"] for w in words),
        "y1": max(w["y1"] for w in words)
    }


def extract_page(page, force_ocr=False, tessdata=None):
    """Organiza una página en bloques, líneas y palabras."""

    words, method = extract_words(
        page,
        force_ocr,
        tessdata
    )

    blocks = {}

    for word in words:

        x0, y0, x1, y1, text, block, line, index = word

        word_data = {
            "word": index,
            "text": text,
            "x0": round(x0, 3),
            "y0": round(y0, 3),
            "x1": round(x1, 3),
            "y1": round(y1, 3),
            "width": round(x1 - x0, 3),
            "height": round(y1 - y0, 3)
        }

        if block not in blocks:
            blocks[block] = {}

        if line not in blocks[block]:
            blocks[block][line] = []

        blocks[block][line].append(word_data)

    result_blocks = []

    for block_number, lines in sorted(blocks.items()):

        result_lines = []
        block_words = []

        for line_number, line_words in sorted(lines.items()):

            line_words.sort(key=lambda w: w["word"])

            line_data = {
                "line": line_number,
                "text": " ".join(
                    w["text"] for w in line_words
                ),
                "bbox": get_bbox(line_words),
                "word_count": len(line_words),
                "words": line_words
            }

            result_lines.append(line_data)
            block_words.extend(line_words)

        block_data = {
            "block": block_number,
            "bbox": get_bbox(block_words),
            "line_count": len(result_lines),
            "word_count": len(block_words),
            "text": "\n".join(
                line["text"] for line in result_lines
            ),
            "lines": result_lines
        }

        result_blocks.append(block_data)

    return {
        "page": page.number + 1,
        "width": page.cropbox.width,
        "height": page.cropbox.height,
        "rotation": page.rotation,
        "method": method,
        "block_count": len(result_blocks),
        "word_count": len(words),
        "blocks": result_blocks
    }


def extract_pdf(path, force_ocr=False, tessdata=None):
    """Extrae la estructura completa del PDF."""

    with pymupdf.open(path) as document:

        result = {
            "metadata": {
                "filename": path.name,
                "format": "PDF",
                "coordinate_unit": "pt",
                "coordinate_origin": "top-left",
                "coordinate_space": "unrotated",
                "page_count": len(document)
            },
            "pages": []
        }

        for page in document:

            print(
                f"Procesando página "
                f"{page.number + 1}/{len(document)}"
            )

            page_data = extract_page(
                page,
                force_ocr,
                tessdata
            )

            result["pages"].append(page_data)

        result["metadata"]["total_words"] = sum(
            page["word_count"]
            for page in result["pages"]
        )

    return result


def save_json(data, output):
    """Guarda el resultado en JSON."""

    output.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with output.open("w", encoding="utf-8") as file:

        json.dump(
            data,
            file,
            ensure_ascii=False,
            indent=4
        )


def main():

    parser = argparse.ArgumentParser(
        description="Extraer estructura de PDF SINAVID"
    )

    parser.add_argument(
        "pdf",
        nargs="?",
        type=Path
    )

    parser.add_argument(
        "--output",
        type=Path
    )

    parser.add_argument(
        "--ocr",
        action="store_true"
    )

    parser.add_argument(
        "--tessdata",
        type=str
    )

    args = parser.parse_args()

    path = args.pdf or Path(
        input("Ruta PDF SINAVID: ").strip('"')
    )

    if not path.is_file():
        print("El archivo no existe.")
        return

    output = args.output or path.with_name(
        f"{path.stem}_estructura.json"
    )

    try:

        result = extract_pdf(
            path,
            force_ocr=args.ocr,
            tessdata=args.tessdata
        )

        save_json(result, output)

    except Exception as error:
        print(f"Error de extracción: {error}")
        return

    print("\nEXTRACCIÓN FINALIZADA")
    print("-" * 50)

    print(
        "Páginas:",
        result["metadata"]["page_count"]
    )

    print(
        "Palabras:",
        result["metadata"]["total_words"]
    )

    print("JSON:", output.resolve())


if __name__ == "__main__":
    main()
