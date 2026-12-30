"""Authenticated encryption for evidence files (AES-256-GCM)."""

import base64
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings

_NONCE_BYTES = 12


class DecryptionFailed(Exception):
    pass


def _cipher() -> AESGCM:
    return AESGCM(base64.b64decode(get_settings().evidence_key.get_secret_value()))


def encrypt(data: bytes, name: str) -> bytes:
    """`name` is bound to the ciphertext so stored files cannot be swapped."""
    nonce = os.urandom(_NONCE_BYTES)
    return nonce + _cipher().encrypt(nonce, data, name.encode())


def decrypt(blob: bytes, name: str) -> bytes:
    try:
        return _cipher().decrypt(blob[:_NONCE_BYTES], blob[_NONCE_BYTES:], name.encode())
    except (InvalidTag, ValueError) as exc:
        raise DecryptionFailed(name) from exc
