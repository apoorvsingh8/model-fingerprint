"""Run against the built guide with Playwright and Chrome."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def check(browser, root, width, scheme):
    page = browser.new_page(viewport={"width": width, "height": 900}, color_scheme=scheme)
    pending = []

    def intercept(route):
        url = route.request.url
        if not url.startswith(root):
            route.abort()
        elif url == root + "reference.json":
            pending.append(route)
        else:
            route.continue_()

    try:
        page.route("**/*", intercept)
        page.goto(root + "docs/")
        page.locator("#filter").focus()
        page.keyboard.press("Tab")
        link = page.locator('#coverage a[href="../reference.json"]')
        expect(link).to_be_focused()
        expect(link).to_be_in_viewport()
        if len(pending) != 1:
            raise AssertionError("Expected one pending reference request")
        pending.pop().continue_()
        expect(page.locator("#directory details").first).to_be_visible()
        expect(link).to_be_focused()
        expect(link).to_be_in_viewport()
        print("PASS", width, scheme)
    finally:
        page.close()


if __name__ == "__main__":
    dist = Path(__file__).resolve().parents[1] / "dist"
    with ThreadingHTTPServer(("localhost", 0), partial(Handler, directory=str(dist))) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel="chrome")
                for width in (320, 1440):
                    for scheme in ("light", "dark"):
                        check(browser, f"http://localhost:{server.server_port}/", width, scheme)
                browser.close()
        finally:
            server.shutdown()
