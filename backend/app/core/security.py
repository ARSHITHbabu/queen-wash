"""Password hashing, session tokens, API keys and field encryption."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from app.core.clock import utcnow
from app.core.config import get_settings

_hasher = PasswordHasher()  # Argon2id with library defaults (OWASP-compliant)
_ALGO = "HS256"


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def validate_password_strength(password: str) -> list[str]:
    problems = []
    if len(password) < 8:
        problems.append("at least 8 characters")
    if password.isdigit() or password.isalpha():
        problems.append("a mix of letters and numbers")
    return problems


def create_session_token(user_id: int, session_id: str, expires_at: datetime) -> str:
    s = get_settings()
    payload = {"sub": str(user_id), "sid": session_id, "exp": expires_at, "iat": utcnow(), "typ": "session"}
    return jwt.encode(payload, s.secret_key, algorithm=_ALGO)


def decode_session_token(token: str) -> dict | None:
    try:
        data = jwt.decode(token, get_settings().secret_key, algorithms=[_ALGO])
    except jwt.PyJWTError:
        return None
    return data if data.get("typ") == "session" else None


def session_expiry() -> datetime:
    return utcnow() + timedelta(hours=get_settings().session_hours)


def new_id(nbytes: int = 16) -> str:
    return secrets.token_urlsafe(nbytes)


def generate_api_key() -> str:
    return "qwk_" + secrets.token_urlsafe(32)


def hash_api_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def _fernet() -> Fernet:
    s = get_settings()
    if s.encryption_key:
        return Fernet(s.encryption_key.encode())
    derived = hashlib.sha256(("qw-field-encryption:" + s.secret_key).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(derived))


def encrypt_field(value: str | None) -> str | None:
    if not value:
        return None
    return _fernet().encrypt(value.encode()).decode()


def decrypt_field(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken:
        return None


def mask_secret_url(url: str | None) -> str | None:
    """rtsp://user:pass@host/path -> rtsp://***@host/path"""
    if not url:
        return None
    if "@" in url and "://" in url:
        scheme, rest = url.split("://", 1)
        return f"{scheme}://***@{rest.split('@', 1)[1]}"
    return url
