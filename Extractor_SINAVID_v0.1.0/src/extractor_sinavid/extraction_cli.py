"""Command-line access to the same extraction and JSON export used by the GUI."""
import argparse
import sys
from pathlib import Path

from .application.extract import ExtractHistory
from .infrastructure.export import export_json, result_to_dict, save_json
from .infrastructure.pdf_reader import PdfReader
from .sinavid.parser import SinavidParser


def extract_pdf(path: Path, force_ocr: bool = False, tessdata: str | None = None) -> dict:
    """Public helper returning the common JSON-compatible schema."""
    extractor = ExtractHistory(PdfReader(force_ocr=force_ocr, tessdata=tessdata), SinavidParser())
    return result_to_dict(extractor.run(path))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extraer estructura y periodos de PDF SINAVID")
    parser.add_argument("pdf", nargs="?", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--ocr", action="store_true", help="Intentar OCR en todas las paginas")
    parser.add_argument("--tessdata", help="Carpeta que contiene spa.traineddata")
    parser.add_argument("--texto", action="store_true", help="Imprimir el texto completo extraido")
    args = parser.parse_args(argv)
    try:
        path = args.pdf or Path(input("Ruta PDF SINAVID: ").strip().strip('"'))
        output = args.output or path.with_name(f"{path.stem}_estructura.json")
        if path.resolve() == output.resolve():
            raise ValueError("La salida debe ser distinta del PDF original.")
        if output.exists():
            raise FileExistsError("La salida ya existe; elija otro nombre con --output.")
        extractor = ExtractHistory(PdfReader(force_ocr=args.ocr, tessdata=args.tessdata), SinavidParser())
        result = extractor.run(path)
        export_json(result, output)
    except (OSError, ValueError, RuntimeError, EOFError) as error:
        print(f"Error de extraccion: {error}", file=sys.stderr)
        return 1
    if args.texto:
        for page in result.pages:
            print(f"--- Pagina {page.number} | OCR: {page.used_ocr} ---\n{page.text}")
    print(f"Paginas: {len(result.pages)} | Palabras: {sum(len(p.words) for p in result.pages)}")
    print(f"JSON: {output.resolve()}")
    for warning in result.warnings:
        print(f"Advertencia: {warning}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
