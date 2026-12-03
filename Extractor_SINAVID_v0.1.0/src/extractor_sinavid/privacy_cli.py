"""Command line interface for JSON masking and encrypted recovery."""
from __future__ import annotations

import argparse
from contextlib import suppress
import getpass
import json
import sys
from pathlib import Path

from .nlp import DEFAULT_SPACY_MODEL, load_nlp
from .privacy import Anonimizador, create_recovery, restore_document


def _json_bytes(document) -> bytes:
    return (json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _read_json(path: Path):
    def reject_constant(value):
        raise ValueError(f"El JSON contiene un número no válido: {value}.")

    return json.loads(path.read_text(encoding="utf-8-sig"), parse_constant=reject_constant)


def _check_paths(inputs: list[Path], outputs: list[Path]) -> None:
    resolved = [path.resolve() for path in outputs]
    if len(set(resolved)) != len(resolved):
        raise ValueError("Las rutas de salida deben ser diferentes.")
    if set(resolved) & {path.resolve() for path in inputs}:
        raise ValueError("La salida debe ser distinta de los archivos de entrada.")
    for path in outputs:
        if path.exists():
            raise FileExistsError(f"La salida ya existe: {path}. Elige otra ruta.")
        if not path.parent.is_dir():
            raise FileNotFoundError(f"No existe la carpeta de salida: {path.parent}.")


def _write_new(files: list[tuple[Path, bytes]]) -> None:
    """Reserve all destinations exclusively; clean up only files we created."""
    handles = []
    created = []
    try:
        for path, content in files:
            handle = path.open("xb")
            created.append(path)
            handles.append((handle, content))
        for handle, content in handles:
            handle.write(content)
            handle.flush()
        for handle, _ in handles:
            handle.close()
    except BaseException:
        for handle, _ in handles:
            with suppress(OSError):
                handle.close()
        for path in created:
            with suppress(OSError):
                path.unlink(missing_ok=True)
        raise


def _password(*, confirm: bool) -> str:
    # Never accept passwords in argv or print/store them in logs.
    password = getpass.getpass("Contraseña de recuperación: ")
    if not password:
        raise ValueError("La contraseña no puede estar vacía.")
    if confirm and password != getpass.getpass("Repite la contraseña: "):
        raise ValueError("Las contraseñas no coinciden.")
    return password


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Enmascara un JSON localmente y, opcionalmente, permite recuperarlo con contraseña."
    )
    parser.add_argument("source", nargs="?", type=Path, help="JSON de entrada")
    parser.add_argument("--output", type=Path, help="JSON de salida; debe ser un archivo nuevo")
    parser.add_argument("--solo-reglas", action="store_true", help="No cargar spaCy")
    parser.add_argument("--modelo", default=DEFAULT_SPACY_MODEL, help="Modelo de spaCy (predeterminado: %(default)s)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--reversible", action="store_true", help="Crear un archivo de recuperación cifrado")
    mode.add_argument("--restaurar", type=Path, metavar="RECUPERACION", help="Restaurar el JSON usando este archivo cifrado")
    parser.add_argument("--recuperacion", type=Path, help="Ruta del archivo cifrado que se creará con --reversible")
    args = parser.parse_args(argv)
    if args.recuperacion is not None and not args.reversible:
        parser.error("--recuperacion requiere --reversible")

    try:
        source = args.source or Path(input("Ruta JSON: ").strip().strip('"'))
        suffix = "_restaurado.json" if args.restaurar is not None else "_anonimizado.json"
        output = args.output or source.with_name(source.stem + suffix)
        if args.restaurar is not None:
            _check_paths([source, args.restaurar], [output])
            masked = _read_json(source)
            recovery = args.restaurar.read_bytes()
            original = restore_document(masked, recovery, _password(confirm=False))
            _write_new([(output, _json_bytes(original))])
            print(f"JSON restaurado: {output}")
            return 0

        recovery_path = args.recuperacion or output.with_suffix(".recuperacion.enc")
        destinations = [output, recovery_path] if args.reversible else [output]
        _check_paths([source], destinations)
        original = _read_json(source)
        nlp = None if args.solo_reglas else load_nlp(args.modelo)
        service = Anonimizador(nlp)
        masked = service.walk(original)
        files = [(output, _json_bytes(masked))]
        if args.reversible:
            recovery = create_recovery(original, masked, _password(confirm=True))
            files.append((recovery_path, recovery))
        _write_new(files)
        print(f"JSON enmascarado: {output}\nCoincidencias enmascaradas: {service.count}. Revisa el resultado antes de compartir.")
        if args.reversible:
            print(f"Recuperación cifrada: {recovery_path}\nConserva ese archivo y la contraseña para restaurar el JSON.")
        return 0
    except (OSError, ValueError, RuntimeError, EOFError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
