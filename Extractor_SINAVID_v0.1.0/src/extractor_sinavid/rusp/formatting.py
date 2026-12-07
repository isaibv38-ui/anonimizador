"""Texto institucional, importes y copiado tabulado para Excel."""

from datetime import date
from decimal import Decimal, InvalidOperation
import re
import unicodedata


CONNECTORS = set("a al ante bajo con contra de del desde durante e el en entre hacia hasta la las los o para por según sin sobre tras u un una unos unas y".split())


ACRONYMS = set("APF ASF CJF CURP IMSS ISSSTE OIC RFC RUSP SABG SAT SFP SHCP UR I II III IV V VI VII VIII IX X".split())


def normalized(value):
    text = unicodedata.normalize("NFD", str(value or "").strip().casefold())
    return "".join(char for char in text if not unicodedata.combining(char))


def institutional_case(value):
    words = []
    for token in value.split():
        match = re.search(r"[\w].*[\w]|[\w]", token)
        if match:
            core = match[0]
            lower = core.lower()
            if core.upper() in ACRONYMS:
                core = core.upper()
            elif words and lower in CONNECTORS:
                core = lower
            else:
                core = re.sub(r"[^\W\d_]", lambda letter: letter[0].upper(), lower, count=1)
            token = token[:match.start()] + core + token[match.end():]
        words.append(token)
    return " ".join(words)


def amount(value):
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        number = Decimal(str(value))
        return number if number.is_finite() else None
    raw = re.sub(r"[^\d,.-]", "", str(value))
    if re.fullmatch(r"-?\d{1,3}(?:\.\d{3})+,\d{1,2}", raw):
        raw = raw.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d+,\d{1,2}", raw):
        raw = raw.replace(",", ".")
    else:
        raw = raw.replace(",", "")
    try:
        return Decimal(raw)
    except InvalidOperation:
        return None


def cells(row):
    return tuple(
        value.strftime("%d/%m/%Y") if isinstance(value, date) else "" if value is None else str(value)
        for value in row
    )


def excel_tsv(rows):
    def safe(text):
        text = re.sub(r"[\t\r\n]+", " ", text).strip()
        if text.startswith(("=", "+", "@")) or (text.startswith("-") and not re.fullmatch(r"-\d+(?:\.\d+)?", text)):
            return "'" + text
        return text

    return "\r\n".join("\t".join(map(safe, cells(row))) for row in rows)
