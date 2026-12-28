"""Browsers get a branded 404 and 500. API clients keep the JSON and plain text they get today."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from social.errors import install_error_pages

BROWSER = {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
MISSING = "/no-such-page-for-tests"


def test_unknown_page_gets_the_branded_404_for_browsers(client):
    resp = client.get(MISSING, headers=BROWSER)
    assert resp.status_code == 404
    assert resp.headers["content-type"].startswith("text/html")
    assert "Off the orbit" in resp.text
    assert 'content="noindex, nofollow"' in resp.text
    assert 'href="/contact"' in resp.text


def test_unknown_page_keeps_json_for_api_clients(client):
    resp = client.get(MISSING)
    assert resp.status_code == 404
    assert resp.json() == {"detail": "Not Found"}


def test_unknown_api_path_keeps_json_for_browsers(client):
    resp = client.get("/api/no-such-endpoint", headers=BROWSER)
    assert resp.status_code == 404
    assert resp.json() == {"detail": "Not Found"}


def _client_whose_route_fails(templates):
    app = FastAPI()
    install_error_pages(app, templates, "https://example.test")

    @app.get("/boom")
    def boom():
        raise RuntimeError("boom")

    return TestClient(app, raise_server_exceptions=False)


def test_server_error_gets_the_branded_page_for_browsers(client):
    import main  # imported after conftest sets the environment

    resp = _client_whose_route_fails(main.templates).get("/boom", headers=BROWSER)
    assert resp.status_code == 500
    assert resp.headers["content-type"].startswith("text/html")
    assert "Something broke" in resp.text


def test_server_error_stays_plain_text_for_api_clients(client):
    import main  # imported after conftest sets the environment

    resp = _client_whose_route_fails(main.templates).get("/boom")
    assert resp.status_code == 500
    assert resp.text == "Internal Server Error"


def test_error_page_falls_back_when_the_template_breaks():
    class BrokenTemplates:
        def TemplateResponse(self, *args, **kwargs):
            raise RuntimeError("template broke")

    resp = _client_whose_route_fails(BrokenTemplates()).get("/boom", headers=BROWSER)
    assert resp.status_code == 500
    assert resp.headers["content-type"].startswith("text/html")
    assert "Something broke" in resp.text
