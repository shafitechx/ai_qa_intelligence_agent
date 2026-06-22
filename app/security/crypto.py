"""
Symmetric encryption for credentials stored at rest in the DB.

Tier-2 connection credentials (Jira, Confluence, GitHub, Qdrant) are stored in the
`app_credential` table encrypted with Fernet (AES-128-CBC + HMAC). The encryption
key is derived — via SHA-256 → urlsafe base64 — from CREDENTIAL_ENC_KEY if set,
otherwise from SECRET_KEY. Deriving means any string works as a key (Fernet itself
requires a precise 32-byte urlsafe-base64 value), and rotating the source key
simply makes old ciphertext undecryptable (decrypt() returns "" and logs).

NOTE: the derivation source lives in .env — that one secret bootstraps all the
others, so a leaked DB dump alone is useless.
"""
import base64
import hashlib

import structlog
from cryptography.fernet import Fernet, InvalidToken

log = structlog.get_logger()

_PREFIX = "enc::v1::"   # marks a value as encrypted-by-us, so plaintext legacy rows decode cleanly


def _fernet() -> Fernet:
    from app.config import settings
    source = (getattr(settings, "credential_enc_key", "") or settings.secret_key or "change-me").encode()
    key = base64.urlsafe_b64encode(hashlib.sha256(source).digest())
    return Fernet(key)


def is_encrypted(stored: str) -> bool:
    """True if the value was produced by encrypt() (vs legacy plaintext)."""
    return bool(stored) and stored.startswith(_PREFIX)


def encrypt(plaintext: str) -> str:
    """Encrypt a value for storage. Empty stays empty."""
    if not plaintext:
        return ""
    token = _fernet().encrypt(plaintext.encode()).decode()
    return _PREFIX + token


def decrypt(stored: str) -> str:
    """Decrypt a stored value. Returns '' on failure (e.g. key rotated)."""
    if not stored:
        return ""
    if not stored.startswith(_PREFIX):
        # Legacy / pre-encryption plaintext — return as-is so nothing breaks.
        return stored
    token = stored[len(_PREFIX):]
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError) as exc:
        log.warning("crypto.decrypt_failed", error=str(exc))
        return ""
