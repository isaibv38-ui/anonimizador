"""Command-line access to the same extraction and JSON export used by the GUI."""
import argparse
import sys
from pathlib import Path
import pandas as pd

from .application.extract import ExtractHistory
from .infrastructure.export import export_json, result_to_dict, save_json
from .infrastructure.pdf_reader import PdfReader
from .sinavid.parser import SinavidParser
from .sinavid.table import TABLE_COLUMNS, display_rows, export_table_csv, periods_to_frame


def extract_pdf(path: Path, force_ocr: bool = False, tessdata: str | None = None) -> dict:
    """Public helper returning the common JSON-compatible schema."""
    extractor = ExtractHistory(PdfReader(force_ocr=force_ocr, tessdata=tessdata), SinavidParser())
    return result_to_dict(extractor.run(path))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extraer historial SINAVID desde un PDF o su JSON de palabras")
    parser.add_argument("pdf", nargs="?", type=Path, help="PDF SINAVID o JSON de su extracción")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--ocr", action="store_true", help="Intentar OCR en todas las paginas")
    parser.add_argument("--tessdata", help="Carpeta que contiene spa.traineddata")
    parser.add_argument("--texto", action="store_true", help="Imprimir el texto completo extraido")
    parser.add_argument("--tabla", type=Path, metavar="CSV", help="Exportar institución, pagaduría, inicio, término y sueldo a CSV")
    parser.add_argument("--mostrar-tabla", action="store_true", help="Imprimir explícitamente la tabla en consola")
    args = parser.parse_args(argv)
    try:
        path = args.pdf or Path(input("Ruta PDF o JSON SINAVID: ").strip().strip('"'))
        if path.suffix.lower() == ".json" and (args.ocr or args.tessdata):
            raise ValueError("--ocr y --tessdata se aplican a entradas PDF; el JSON ya contiene la extracción.")
        suffix = "_historial.json" if path.suffix.lower() == ".json" else "_estructura.json"
        output = args.output or path.with_name(f"{path.stem}{suffix}")
        destinations = [output] + ([args.tabla] if args.tabla is not None else [])
        resolved = [destination.resolve() for destination in destinations]
        if path.resolve() in resolved or len(set(resolved)) != len(resolved):
            raise ValueError("Las salidas deben ser diferentes entre sí y distintas del archivo original.")
        if any(destination.exists() for destination in destinations):
            raise FileExistsError("Una salida ya existe; elija nombres nuevos con --output o --tabla.")
        extractor = ExtractHistory(PdfReader(force_ocr=args.ocr, tessdata=args.tessdata), SinavidParser())
        result = extractor.run(path)
        frame = periods_to_frame(result.periods, result.warnings)
        export_json(result, output)
        if args.tabla is not None:
            export_table_csv(frame, args.tabla)
    except (OSError, ValueError, RuntimeError, EOFError) as error:
        print(f"Error de extraccion: {error}", file=sys.stderr)
        return 1
    if args.texto:
        for page in result.pages:
            print(f"--- Pagina {page.number} | OCR: {page.used_ocr} ---\n{page.text}")
    print(f"Paginas: {len(result.pages)} | Palabras: {sum(len(p.words) for p in result.pages)}")
    print(f"Filas del historial: {len(frame)}")
    print(f"JSON: {output.resolve()}")
    if args.tabla is not None:
        print(f"Tabla CSV: {args.tabla.resolve()}")
    if args.mostrar_tabla:
        print(pd.DataFrame(display_rows(frame), columns=TABLE_COLUMNS).to_string(index=False))
    for warning in result.warnings:
        print(f"Advertencia: {warning}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
