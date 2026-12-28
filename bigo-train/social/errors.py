"""Branded pages for errors a visitor sees in a browser.

A request that asks for HTML gets the error page. API clients, static files and every other
request keep the JSON or plain-text response FastAPI and Starlette already send.
"""
import html
import logging

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)

# status -> (browser title, headline, message). Sentence case, no exclamation marks.
COPY = {
    404: ("Page not found", "Off the orbit",
          "We cannot find that page. Check the address, or head back to the home page."),
    500: ("Server error", "Something broke",
          "The server could not finish this page. Try again in a minute. If it keeps happening, contact us."),
}


def _wants_html(request: Request) -> bool:
    path = request.url.path
    if path.startswith(("/api/", "/static/")):
        return False
    return "text/html" in request.headers.get("accept", "")


def _fallback(status: int) -> HTMLResponse:
    """Used only when the branded template cannot render: fixed markup, no data, no template."""
    title, headline, message = COPY[status]
    body = (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="robots" content="noindex, nofollow">'
        f"<title>{html.escape(title)} | X3·STAR</title></head><body>"
        f"<main><h1>{html.escape(headline)}</h1><p>{html.escape(message)}</p>"
        '<p><a href="/">Back to home</a></p></main></body></html>'
    )
    return HTMLResponse(body, status_code=status, headers={"Cache-Control": "no-cache"})


def install_error_pages(app: FastAPI, templates: Jinja2Templates, site_url: str) -> None:
    """Send browser 404s and 500s to the branded error page; leave every other response alone."""

    def page(request: Request, status: int) -> Response:
        title, headline, message = COPY[status]
        try:
            response = templates.TemplateResponse(request, "error.html", {
                "code": status,
                "headline": headline,
                "message": message,
                "page_title": f"{title} | X3·STAR",
                "description": message,
                "canonical": site_url + "/",
                "site_url": site_url,
                "noindex": True,
            }, status_code=status)
        except Exception:
            logger.exception("Error page template failed; sending the plain fallback")
            return _fallback(status)
        response.headers["Cache-Control"] = "no-cache"
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> Response:
        if exc.status_code == 404 and _wants_html(request):
            return page(request, 404)
        return await http_exception_handler(request, exc)

    @app.exception_handler(Exception)
    async def server_error(request: Request, exc: Exception) -> Response:
        if _wants_html(request):
            return page(request, 500)
        return PlainTextResponse("Internal Server Error", status_code=500)
