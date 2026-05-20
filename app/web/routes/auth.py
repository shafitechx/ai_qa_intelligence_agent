from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from app.config import settings
from app.web.auth import create_session, destroy_session, get_session_user
from app.web.flash import clear_flash, get_flash, set_flash
from app.web.templates_config import render

router = APIRouter()


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request) -> HTMLResponse:
    token = request.cookies.get("qa_session", "")
    if get_session_user(token):
        return RedirectResponse("/", status_code=302)
    return await render(request, "auth/login.html")


@router.post("/login")
async def login(request: Request, password: str = Form(...)) -> Response:
    if password == settings.admin_password:
        token = create_session()
        resp = RedirectResponse("/", status_code=302)
        resp.set_cookie("qa_session", token, httponly=True, samesite="lax", max_age=86400 * 7)
        return resp
    resp = RedirectResponse("/login", status_code=302)
    set_flash(resp, "Invalid password. Please try again.", "error")
    return resp


@router.post("/logout")
async def logout(request: Request) -> Response:
    token = request.cookies.get("qa_session", "")
    destroy_session(token)
    resp = RedirectResponse("/login", status_code=302)
    resp.delete_cookie("qa_session")
    return resp
