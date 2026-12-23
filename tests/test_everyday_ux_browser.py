"""Responsive navigation smoke tests using the shipped HTML and assets."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import os
import threading

import pytest

from eaaf_work.web_assets import page as render_page

pytestmark = pytest.mark.skipif(os.getenv("EAAF_BROWSER_TESTS") != "1", reason="Browser tests run in CI")


@pytest.fixture
def ux_server():
    assets = Path(__file__).resolve().parents[1] / "chat"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            path = urlsplit(self.path).path
            pages = {"/": "home.html", "/applications/general": "index.html",
                     "/profile": "profile.html", "/settings": "settings.html"}
            if path in pages:
                body = render_page(assets, pages[path], {}).body
                content_type = "text/html; charset=utf-8"
            elif path.startswith("/assets/") and Path(path).name == path.removeprefix("/assets/") and (assets / Path(path).name).is_file():
                import mimetypes
                body = (assets / Path(path).name).read_bytes()
                content_type = mimetypes.guess_type(path)[0] or "application/octet-stream"
            else:
                body = b'{"mode":"key","models":[],"knowledge":false,"semantic":false}'
                content_type = "application/json"
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("width", [320, 390, 1440])
def test_everyday_navigation_fits_and_remains_accessible(ux_server, width):
    from playwright.sync_api import sync_playwright, expect

    with sync_playwright() as runtime:
        executable = os.getenv("EAAF_BROWSER_EXECUTABLE")
        browser = runtime.chromium.launch(**({"executable_path": executable} if executable else {}))
        page = browser.new_page(viewport={"width": width, "height": 844})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(ux_server)
        expect(page.locator(".dashboard-intro")).to_be_visible()
        if os.getenv("EAAF_UX_SCREENSHOTS"):
            page.screenshot(path=str(Path(os.environ["EAAF_UX_SCREENSHOTS"]) / f"home-{width}.png"))
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.goto(ux_server + "/applications/general")
        if os.getenv("EAAF_UX_SCREENSHOTS"):
            page.screenshot(path=str(Path(os.environ["EAAF_UX_SCREENSHOTS"]) / f"assistant-{width}.png"))
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if width <= 760:
            bar = page.locator(".everyday-mobile-bar")
            expect(bar.get_by_role("link", name="Home", exact=True)).to_be_visible()
            expect(bar.get_by_role("link", name="Settings", exact=True)).to_be_visible()
            expect(bar.get_by_role("link", name="My profile", exact=True)).to_be_visible()
            menu = bar.get_by_role("button", name="Open menu")
            menu.click()
            expect(page.locator(".sidebar")).to_be_visible()
            page.keyboard.press("Escape")
            expect(menu).to_have_attribute("aria-expanded", "false")
            page.get_by_label("Language / Langue").select_option("fr")
            expect(bar.get_by_role("link", name="Mon profil")).to_be_visible()
        assert not errors
        browser.close()
