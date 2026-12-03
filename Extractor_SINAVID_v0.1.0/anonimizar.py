"""Compatibility entry point; implementation lives in extractor_sinavid.privacy."""
from extractor_sinavid.privacy import Anonimizador
from extractor_sinavid.privacy_cli import main

__all__ = ["Anonimizador", "main"]


if __name__ == "__main__":
    raise SystemExit(main())
