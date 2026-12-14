"""Password security and authenticated-session safeguards."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from typing import Any


_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SALT_BYTES = 16
_KEY_BYTES = 64


def hash_password(password: str) -> str:
    """Hash a password with scrypt and a cryptographically random salt."""
    if not isinstance(password, str) or len(password) > 1024:
        raise ValueError("Password input is invalid.")
    salt = secrets.token_bytes(_SALT_BYTES)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_SCRYPT_N,
        r=_SCRYPT_R, p=_SCRYPT_P, dklen=_KEY_BYTES,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded_hash: str) -> bool:
    """Verify a password against the encoded scrypt parameters, salt, and digest."""
    if not isinstance(password, str) or len(password) > 1024:
        return False
    try:
        algorithm, n, r, p, salt_hex, digest_hex = encoded_hash.split("$")
        if algorithm != "scrypt":
            return False
        n_value, r_value, p_value = int(n), int(r), int(p)
        # Accept this application's supported work factor only: untrusted or
        # corrupted stored parameters must not request excessive CPU or memory.
        if (n_value, r_value, p_value) != (_SCRYPT_N, _SCRYPT_R, _SCRYPT_P):
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        if not 16 <= len(salt) <= 64 or not 32 <= len(expected) <= 128:
            return False
        actual = hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=n_value, r=r_value,
            p=p_value, dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError, MemoryError):
        return False


def set_authenticated_user(session: Any, user: dict[str, Any]) -> None:
    """Store only public user details in the Streamlit session."""
    session["user"] = {
        "id": int(user["id"]),
        "email": str(user["email"]),
        "display_name": str(user["display_name"]),
    }


def get_authenticated_user(session: Any) -> dict[str, Any] | None:
    """Return the public authenticated identity, if the session is valid."""
    user = session.get("user")
    if not isinstance(user, dict) or not isinstance(user.get("id"), int):
        return None
    if not user.get("email") or not user.get("display_name"):
        return None
    return user


def require_authenticated_user(session: Any) -> dict[str, Any]:
    """Return the current identity or raise when the request is unauthenticated."""
    user = get_authenticated_user(session)
    if user is None:
        raise PermissionError("Please log in to continue.")
    return user


def logout(session: Any) -> None:
    """Clear authentication state from the session."""
    session.pop("user", None)

