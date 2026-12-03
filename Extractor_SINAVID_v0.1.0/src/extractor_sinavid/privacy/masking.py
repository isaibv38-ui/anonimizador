"""Mask JSON values while retaining PDF word coordinates and text lengths.

Detection is heuristic: rules and optional spaCy entities require human review.
The recognizers intentionally preserve the original script's detection scope.
"""

import re
import unicodedata


PATTERNS = {
    "CURP": r"(?<!\w)[A-Z]{4}\d{6}[HM][A-Z]{5}[A-Z0-9]\d(?!\w)",
    "RFC": r"(?<!\w)[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}(?!\w)",
    "CORREO": r"[\w.+-]+@[\w.-]+\.[A-Z]{2,}",
    "CLABE": r"(?<!\d)\d{18}(?!\d)",
    "NSS": r"(?<!\d)\d{11}(?!\d)",
}

LABELS = {
    "nombre": "NOMBRE",
    "nombre completo": "NOMBRE",
    "nombre del trabajador": "NOMBRE",
    "apellido paterno": "NOMBRE",
    "apellido materno": "NOMBRE",
    "apellidos": "NOMBRE",
    "curp": "CURP",
    "rfc": "RFC",
    "nss": "NSS",
    "numero de seguridad social": "NSS",
    "correo": "CORREO",
    "correo electronico": "CORREO",
    "email": "CORREO",
    "telefono": "TELEFONO",
    "celular": "TELEFONO",
    "domicilio": "DOMICILIO",
    "direccion": "DOMICILIO",
    "fecha de nacimiento": "NACIMIENTO",
    "numero de empleado": "EMPLEADO",
    "clave de trabajador": "EMPLEADO",
    "clabe": "CLABE",
    "filename": "ARCHIVO",
    "nombre de archivo": "ARCHIVO",
    "nombre del archivo": "ARCHIVO",
}


def norm(text: str) -> str:
    """Normalize a JSON key or a printed field label for matching."""
    folded = "".join(
        char
        for char in unicodedata.normalize("NFKD", text.lower())
        if not unicodedata.combining(char)
    )
    return " ".join(folded.replace("_", " ").split())


def _has_words(obj) -> bool:
    """Empty word arrays must not erase a separately supplied text value."""
    if not isinstance(obj, dict):
        return False
    words = obj.get("words")
    return (
        isinstance(words, list)
        and bool(words)
        and all(isinstance(word, dict) and isinstance(word.get("text"), str) for word in words)
    )


def _has_lines(obj) -> bool:
    if not isinstance(obj, dict):
        return False
    lines = obj.get("lines")
    return isinstance(lines, list) and bool(lines) and all(_has_words(line) for line in lines)


class Anonimizador:
    """Return a new masked JSON value; never mutate the supplied document.

    ``nlp`` may be a spaCy pipeline or ``None`` for rules only. ``count`` counts
    non-overlapping detected regions in the processed text representations,
    not unique people or all occurrences of a value throughout the document.
    """

    def __init__(self, nlp=None):
        self.nlp = nlp
        self.count = 0

    def spans(self, text: str) -> list[tuple[int, int, str]]:
        spans = []
        for kind, pattern in PATTERNS.items():
            spans.extend(
                (match.start(), match.end(), kind)
                for match in re.finditer(pattern, text, re.IGNORECASE)
            )
        for match in re.finditer(
            r"(?im)(?:^|[;\n])\s*([^:\n;]{1,65}):[ \t]*([^\n;]+)", text
        ):
            kind = LABELS.get(norm(match[1]))
            if kind:
                spans.append((match.start(2), match.end(2), kind))
        if self.nlp is not None:
            for entity in self.nlp(text).ents:
                if entity.label_ in {"PER", "PERSON"}:
                    spans.append((entity.start_char, entity.end_char, "NOMBRE"))
        return spans

    def mask(self, text: str, spans=None) -> str:
        """Mask in place, merging duplicate/overlapping recognizer matches."""
        matches = self.spans(text) if spans is None else spans
        merged: list[tuple[int, int]] = []
        for start, end, _ in sorted(matches):
            if not 0 <= start < end <= len(text):
                continue
            if merged and start < merged[-1][1]:
                merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
            else:
                merged.append((start, end))
        chars = list(text)
        for start, end in merged:
            self.count += 1
            for index in range(start, end):
                if not chars[index].isspace():
                    chars[index] = "X"
        return "".join(chars)

    def line(self, obj: dict) -> dict:
        words = obj["words"]
        parts = [word["text"] for word in words]
        masked = self.mask(" ".join(parts))
        result = {
            key: self.walk(value, key)
            for key, value in obj.items()
            if key not in {"text", "words"}
        }
        result["words"] = []
        offset = 0
        for word, part in zip(words, parts):
            item = {key: self.walk(value, key) for key, value in word.items() if key != "text"}
            item["text"] = masked[offset : offset + len(part)]
            offset += len(part) + 1
            result["words"].append(item)
        result["text"] = masked
        return result

    def walk(self, obj, key: str = ""):
        if isinstance(obj, dict):
            if _has_words(obj):
                return self.line(obj)
            if _has_lines(obj):
                result = {
                    item_key: self.walk(value, item_key)
                    for item_key, value in obj.items()
                    if item_key not in {"text", "lines"}
                }
                result["lines"] = [self.line(line) for line in obj["lines"]]
                result["text"] = "\n".join(line["text"] for line in result["lines"])
                return result
            blocks = obj.get("blocks")
            if isinstance(blocks, list) and blocks and all(_has_lines(block) for block in blocks):
                result = {
                    item_key: self.walk(value, item_key)
                    for item_key, value in obj.items()
                    if item_key not in {"text", "blocks"}
                }
                result["blocks"] = [self.walk(block) for block in blocks]
                result["text"] = "\n".join(block["text"] for block in result["blocks"])
                return result
            return {item_key: self.walk(value, item_key) for item_key, value in obj.items()}
        if isinstance(obj, list):
            return [self.walk(value, key) for value in obj]
        if norm(key) in LABELS and isinstance(obj, (str, int, float)) and not isinstance(obj, bool):
            text = str(obj)
            return self.mask(text, [(0, len(text), "CAMPO")])
        if isinstance(obj, str):
            return self.mask(obj)
        return obj
