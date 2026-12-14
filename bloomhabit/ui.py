"""Small presentation helpers that do not depend on Streamlit."""

from typing import Any

from bloomhabit.security import get_authenticated_user


def dashboard_greeting(session: Any) -> str | None:
    """Build the dashboard greeting from the authenticated session profile."""
    user = get_authenticated_user(session)
    if user is None:
        return None
    return f"Hello, {user['display_name']}! 👋"

