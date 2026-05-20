import json
from typing import Optional

from fastapi import Request
from fastapi.responses import Response

_COOKIE = "qa_flash"


def set_flash(response: Response, message: str, category: str = "info") -> None:
    value = json.dumps({"message": message, "category": category})
    response.set_cookie(_COOKIE, value, max_age=30, httponly=False, samesite="lax")


def get_flash(request: Request) -> tuple[Optional[str], Optional[str]]:
    raw = request.cookies.get(_COOKIE)
    if not raw:
        return None, None
    try:
        data = json.loads(raw)
        return data.get("message"), data.get("category", "info")
    except Exception:
        return None, None


def clear_flash(response: Response) -> None:
    response.delete_cookie(_COOKIE)
