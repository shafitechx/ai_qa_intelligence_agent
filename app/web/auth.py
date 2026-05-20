import secrets
from typing import Optional

# In-memory sessions — reset on server restart (fine for single-server internal tool)
_sessions: dict[str, str] = {}  # token -> username


def create_session(username: str = "admin") -> str:
    token = secrets.token_urlsafe(32)
    _sessions[token] = username
    return token


def destroy_session(token: str) -> None:
    _sessions.pop(token, None)


def get_session_user(token: str) -> Optional[str]:
    return _sessions.get(token)
