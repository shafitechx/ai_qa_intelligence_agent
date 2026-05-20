from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.web.flash import clear_flash, get_flash

templates = Jinja2Templates(directory="app/web/templates")


async def render(request: Request, template: str, ctx: dict | None = None) -> HTMLResponse:
    flash_msg, flash_type = get_flash(request)
    context = {**(ctx or {}), "flash_message": flash_msg, "flash_type": flash_type}
    resp = templates.TemplateResponse(request, template, context)
    clear_flash(resp)
    return resp
