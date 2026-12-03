"""Optional manual check; unittest discovery does not load or require a model."""
import argparse
import sys

from extractor_sinavid.nlp import DEFAULT_SPACY_MODEL, load_nlp


def main(argv=None):
    parser = argparse.ArgumentParser(description="Prueba manual del modelo de nombres")
    parser.add_argument("--modelo", default=DEFAULT_SPACY_MODEL)
    args = parser.parse_args(argv)
    try:
        nlp = load_nlp(args.modelo)
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    text = "Juan Pérez García trabaja en la Secretaría de Hacienda y Crédito Público en la Ciudad de México."
    for entity in nlp(text).ents:
        print(f"{entity.text} -> {entity.label_}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
