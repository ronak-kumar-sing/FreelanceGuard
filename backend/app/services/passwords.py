"""Pure password hashing and verification utilities using standard-library scrypt."""

import base64
import hashlib
import hmac
import re
import secrets
from typing import Final

SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 5
SCRYPT_SALT_BYTES: Final = 16
SCRYPT_KEY_BYTES: Final = 32
SCRYPT_MAXMEM: Final = 64 * 1024 * 1024

_B64URL_RE: Final = re.compile(r"^[A-Za-z0-9_-]+={0,2}$")


def _b64url_encode(data: bytes) -> str:
    """Encode raw bytes using URL-safe base64."""
    return base64.urlsafe_b64encode(data).decode("ascii")


def _b64url_decode(text: str) -> bytes | None:
    """Decode URL-safe base64 text, returning None on invalid input."""
    if not _B64URL_RE.fullmatch(text):
        return None
    padded = text + "=" * (-len(text) % 4)
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii"))
    except ValueError:
        return None


def _parse_scrypt_hash(stored: str) -> tuple[int, int, int, bytes, bytes] | None:
    """Parse a stored scrypt hash string into (n, r, p, salt, digest) or None."""
    if not isinstance(stored, str):
        return None
    parts = stored.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return None
    if any(not part.isdigit() for part in parts[1:4]):
        return None
    try:
        n = int(parts[1])
        r = int(parts[2])
        p = int(parts[3])
    except ValueError:
        return None
    if n < 2 or (n & (n - 1)) != 0 or r <= 0 or p <= 0:
        return None
    salt = _b64url_decode(parts[4])
    digest = _b64url_decode(parts[5])
    if salt is None or digest is None or not salt or not digest:
        return None
    return n, r, p, salt, digest


def hash_password(password: str) -> str:
    """Hash a password with scrypt and a random 16-byte salt."""
    salt = secrets.token_bytes(SCRYPT_SALT_BYTES)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        maxmem=SCRYPT_MAXMEM,
        dklen=SCRYPT_KEY_BYTES,
    )
    return (
        f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64url_encode(salt)}${_b64url_encode(digest)}"
    )


def verify_password(password: str, stored: str) -> bool:
    """Verify a password against a stored scrypt hash in constant time."""
    if not isinstance(password, str):
        return False
    parsed = _parse_scrypt_hash(stored)
    if parsed is None:
        return False
    n, r, p, salt, expected = parsed
    try:
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            maxmem=SCRYPT_MAXMEM,
            dklen=len(expected),
        )
    except (ValueError, OverflowError):
        return False
    return hmac.compare_digest(derived, expected)


def needs_rehash(stored: str) -> bool:
    """Return True if the stored hash uses different parameters than the current ones."""
    parsed = _parse_scrypt_hash(stored)
    if parsed is None:
        return True
    n, r, p, salt, digest = parsed
    return (
        n != SCRYPT_N
        or r != SCRYPT_R
        or p != SCRYPT_P
        or len(salt) != SCRYPT_SALT_BYTES
        or len(digest) != SCRYPT_KEY_BYTES
    )


DUMMY_HASH: Final[str] = hash_password("dummy-password-for-timing-equalisation")
