"""Manual entry point; the implementation is shared with the desktop app."""
from extractor_sinavid.extraction_cli import extract_pdf, main, save_json


if __name__ == "__main__":
    raise SystemExit(main())
