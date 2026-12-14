"""User registration and login operations."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from bloomhabit.database import database_connection
from bloomhabit.security import hash_password, verify_password

_EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
# Make unknown-account logins perform one scrypt verification too, reducing
# account enumeration through response-time differences.
_DUMMY_PASSWORD_HASH = hash_password("bloomhabit-login-timing-placeholder")


class AuthError(ValueError):
    """A safe, user-facing authentication or registration error."""


def normalize_email(email: str) -> str:
    return email.strip().casefold()


def register_user(
    email: str, password: str, display_name: str,
    database_path: str | Path | None = None,
) -> dict[str, int | str]:
    """Create an account and return only non-sensitive public profile fields."""
    normalized_email = normalize_email(email)
    display_name = display_name.strip()
    if not _EMAIL_PATTERN.fullmatch(normalized_email):
        raise AuthError("Enter a valid email address.")
    if len(password) < 8:
        raise AuthError("Use a password with at least 8 characters.")
    if len(password) > 1024:
        raise AuthError("Choose a password of 1,024 characters or fewer.")
    if not display_name:
        raise AuthError("Enter your name.")

    try:
        with database_connection(database_path) as connection:
            cursor = connection.execute(
                "INSERT INTO users (email, password_hash, display_name) VALUES (?, ?, ?)",
                (normalized_email, hash_password(password), display_name),
            )
            return {"id": cursor.lastrowid, "email": normalized_email,
                    "display_name": display_name}
    except sqlite3.IntegrityError as error:
        if "users.email" in str(error).lower() or "unique constraint" in str(error).lower():
            raise AuthError("An account with that email already exists.") from None
        raise AuthError("We couldn't create your account. Please try again.") from None


def login_user(
    email: str, password: str, database_path: str | Path | None = None,
) -> dict[str, int | str] | None:
    """Authenticate credentials, returning only public profile fields."""
    normalized_email = normalize_email(email)
    with database_connection(database_path) as connection:
        row = connection.execute(
            "SELECT id, email, password_hash, display_name FROM users WHERE email = ?",
            (normalized_email,),
        ).fetchone()
    if row is None:
        verify_password(password, _DUMMY_PASSWORD_HASH)
        return None
    if not verify_password(password, row["password_hash"]):
        return None
    return {"id": row["id"], "email": row["email"],
            "display_name": row["display_name"]}

