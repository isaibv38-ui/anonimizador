"""Authenticated recovery of a JSON document, with no file-system side effects.

The recovery file contains the complete original JSON encrypted using Fernet.
A random 16-byte salt and fixed Scrypt parameters derive its key from a password.
The encrypted payload also binds recovery to the corresponding masked JSON.
It restores JSON values and types, not original whitespace or a source PDF.
"""

import base64
import binascii
import hashlib
import hmac
import json
import os

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt


_HEADER = b"SINAVID-RECOVERY-1"
_SALT_SIZE = 16


def _canonical(document) -> bytes:
    try:
        return json.dumps(
            document,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError) as exc:
        raise ValueError("El documento debe contener valores JSON válidos.") from exc


def _key(password: str, salt: bytes) -> bytes:
    if not isinstance(password, str) or not password:
        raise ValueError("La contraseña de recuperación no puede estar vacía.")
    # Fixed parameters cannot be increased by an untrusted recovery-file header.
    kdf = Scrypt(salt=salt, length=32, n=2**15, r=8, p=1)
    return base64.urlsafe_b64encode(kdf.derive(password.encode("utf-8")))


def create_recovery(original, masked, password: str) -> bytes:
    """Encrypt the original JSON and bind it to the masked document.

    Keep the returned bytes and the password separately from shared masked data.
    No values are written to disk or logged by this function.
    """
    digest = hashlib.sha256(_canonical(masked)).hexdigest()
    payload = _canonical({"schema_version": 1, "masked_sha256": digest, "original": original})
    salt = os.urandom(_SALT_SIZE)
    token = Fernet(_key(password, salt)).encrypt(payload)
    return b"\n".join((_HEADER, base64.urlsafe_b64encode(salt), token))


def restore_document(masked, recovery: bytes, password: str):
    """Restore JSON only if password, recovery data and masked document agree."""
    if not isinstance(recovery, bytes):
        raise ValueError("El archivo de recuperación debe leerse como bytes.")
    try:
        header, encoded_salt, token = recovery.split(b"\n", 2)
        salt = base64.b64decode(encoded_salt, altchars=b"-_", validate=True)
        if header != _HEADER or len(salt) != _SALT_SIZE or not token:
            raise ValueError
    except (ValueError, binascii.Error) as exc:
        raise ValueError("Formato de recuperación inválido o no compatible.") from exc
    try:
        plaintext = Fernet(_key(password, salt)).decrypt(token)
    except InvalidToken as exc:
        raise ValueError("Contraseña incorrecta o archivo de recuperación alterado.") from exc
    try:
        payload = json.loads(plaintext)
    except (ValueError, UnicodeError) as exc:
        raise ValueError("Contenido de recuperación inválido.") from exc
    if (
        not isinstance(payload, dict)
        or payload.get("schema_version") != 1
        or not isinstance(payload.get("masked_sha256"), str)
        or "original" not in payload
    ):
        raise ValueError("Contenido de recuperación inválido.")
    expected = payload["masked_sha256"]
    actual = hashlib.sha256(_canonical(masked)).hexdigest()
    if not hmac.compare_digest(expected, actual):
        raise ValueError("El archivo de recuperación no corresponde a este JSON enmascarado.")
    return payload["original"]
