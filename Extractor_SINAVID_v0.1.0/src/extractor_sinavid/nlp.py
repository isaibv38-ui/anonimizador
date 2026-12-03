"""One model setting and actionable errors for optional local name recognition."""
from __future__ import annotations

DEFAULT_SPACY_MODEL = "es_core_news_md"


def load_nlp(model: str = DEFAULT_SPACY_MODEL):
    """Load a trained pipeline without downloading anything implicitly."""
    try:
        import spacy
    except ImportError as exc:
        raise RuntimeError(
            'Falta spaCy. Instala: python -m pip install -e ".[nlp]". '
            "Para usar únicamente reglas, agrega --solo-reglas."
        ) from exc
    try:
        return spacy.load(model)
    except OSError as exc:
        raise RuntimeError(
            f"No se pudo cargar el modelo {model!r}. Instálalo en el mismo entorno: "
            f"python -m spacy download {model}. También puedes usar --solo-reglas."
        ) from exc
