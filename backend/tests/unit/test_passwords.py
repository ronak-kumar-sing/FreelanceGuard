"""Unit tests for password hashing, verification, and rehash detection."""

import base64
import hashlib

from app.services.passwords import (
    DUMMY_HASH,
    SCRYPT_N,
    SCRYPT_P,
    SCRYPT_R,
    hash_password,
    needs_rehash,
    verify_password,
)


def test_hash_format() -> None:
    """hash_password produces scrypt$16384$8$5$<salt>$<hash> with 16B salt and 32B key."""
    stored = hash_password("correct-horse-battery-staple")
    parts = stored.split("$")
    assert len(parts) == 6
    assert parts[0] == "scrypt"
    assert parts[1] == str(SCRYPT_N)
    assert parts[2] == str(SCRYPT_R)
    assert parts[3] == str(SCRYPT_P)

    salt = base64.urlsafe_b64decode(parts[4] + "=" * (-len(parts[4]) % 4))
    key = base64.urlsafe_b64decode(parts[5] + "=" * (-len(parts[5]) % 4))
    assert len(salt) == 16
    assert len(key) == 32


def test_verify_right_and_wrong_passwords() -> None:
    """verify_password returns True for the matching password and False otherwise."""
    stored = hash_password("my-strong-passphrase-99")
    assert verify_password("my-strong-passphrase-99", stored) is True
    assert verify_password("wrong-passphrase-99", stored) is False
    assert verify_password("", stored) is False


def test_verify_malformed_stored_values_returns_false() -> None:
    """verify_password returns False on any malformed stored hash string."""
    malformed_values = [
        "",
        "not-a-hash",
        "argon2$16384$8$5$AAAA$BBBB",
        "scrypt$16384$8$5$onlyfive",
        "scrypt$16384$8$5$salt$hash$extra",
        "scrypt$notanint$8$5$AAAA$BBBB",
        "scrypt$0$8$5$AAAA$BBBB",
        "scrypt$12$8$5$AAAA$BBBB",
        "scrypt$16384$0$5$AAAA$BBBB",
        "scrypt$16384$8$0$AAAA$BBBB",
        "scrypt$-16384$8$5$AAAA$BBBB",
        "scrypt$16384$8$5$!!!$!!!",
        "scrypt$16384$8$5$$",
    ]
    for bad in malformed_values:
        assert verify_password("some-password-123", bad) is False


def test_two_hashes_of_same_password_differ() -> None:
    """Hashing the same password twice yields different hashes due to random salt."""
    h1 = hash_password("identical-passphrase-123")
    h2 = hash_password("identical-passphrase-123")
    assert h1 != h2
    assert verify_password("identical-passphrase-123", h1) is True
    assert verify_password("identical-passphrase-123", h2) is True


def test_needs_rehash() -> None:
    """needs_rehash is False for current params and True when params differ or malformed."""
    current = hash_password("passphrase-for-rehash-check")
    assert needs_rehash(current) is False

    salt = b"0123456789abcdef"
    digest = hashlib.scrypt(
        b"passphrase-for-rehash-check",
        salt=salt,
        n=4096,
        r=8,
        p=1,
        maxmem=64 * 1024 * 1024,
        dklen=32,
    )
    old_hash = (
        "scrypt$4096$8$1$"
        f"{base64.urlsafe_b64encode(salt).decode('ascii')}$"
        f"{base64.urlsafe_b64encode(digest).decode('ascii')}"
    )
    assert verify_password("passphrase-for-rehash-check", old_hash) is True
    assert needs_rehash(old_hash) is True
    assert needs_rehash("argon2id$v=19$m=19456,t=2,p=1$abc$def") is True
    assert needs_rehash("broken") is True
    assert needs_rehash(DUMMY_HASH) is False
