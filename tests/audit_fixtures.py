#!/usr/bin/env python3
import functools
import importlib.util
import os
import sys
import tempfile
import threading
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


BUDGET = 256 * 1024


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def load_audit():
    path = Path("build/audit.py").resolve(strict=True)
    spec = importlib.util.spec_from_file_location("audit_under_test", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@contextmanager
def serve(module, directory):
    handler = functools.partial(module.StaticHandler, directory=str(directory))
    with ThreadingHTTPServer(("localhost", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://localhost:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def fixture(directory, *, unnamed=False, encoder=False, padding=0):
    directory.mkdir()
    (directory / "favicon.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16">'
        '<rect width="16" height="16" fill="black"/></svg>',
        encoding="utf-8",
    )
    button_text = "" if unnamed else "Continue"
    script = ""
    if encoder:
        (directory / "encoders").mkdir()
        (directory / "encoders" / "sample.json").write_text(
            "{}", encoding="utf-8"
        )
        (directory / "load.js").write_text(
            'fetch("/encoders/sample.json").then(response => response.json());',
            encoding="utf-8",
        )
        script = '<script src="/load.js" defer></script>'

    html = (
        '<!doctype html><html lang="en" data-theme="dark">'
        '<head><meta charset="utf-8"><title>Audit fixture</title>'
        '<link rel="icon" href="/favicon.svg">'
        f"{script}</head>"
        "<body><main><h1>Audit fixture</h1>"
        f'<button id="action" type="button">{button_text}</button>'
        "</main><!--" + ("x" * padding) + "--></body></html>"
    )
    (directory / "index.html").write_bytes(html.encode("utf-8"))


def run_case(module, browser, axe, workspace, name, **options):
    directory = workspace / name
    fixture(directory, **options)
    findings = []
    blocked = []
    result = {"scheme": "dark"}

    def finding(severity, rule, **details):
        findings.append((severity, rule, details))

    with serve(module, directory) as origin:
        allowed = urlsplit(origin)

        def restrict_requests(route):
            target = urlsplit(route.request.url)
            if (
                target.scheme == allowed.scheme
                and target.netloc == allowed.netloc
            ):
                route.continue_()
            else:
                blocked.append(route.request.url)
                route.abort()

        context = browser.new_context(
            color_scheme="dark",
            service_workers="block",
            viewport={"width": 1280, "height": 800},
        )
        try:
            context.route("**/*", restrict_requests)
            context.add_init_script(path=axe)
            module.audit(
                context,
                origin + "/index.html",
                False,
                axe,
                result,
                finding,
            )
        finally:
            context.close()

    require(not blocked, f"{name}: unexpected external requests {blocked!r}")
    initial = result["initial_network"]
    rows = initial["requests"]
    require(rows, f"{name}: no recorded requests")
    require(
        any(row["url"] == origin + "/index.html" for row in rows),
        f"{name}: document request missing from {rows!r}",
    )
    for row in rows:
        target = urlsplit(row["url"])
        require(
            target.scheme == allowed.scheme and target.netloc == allowed.netloc,
            f"{name}: unexpected request {row!r}",
        )
        require(
            row.get("status") == 200
            and isinstance(row.get("bytes"), int)
            and row["bytes"] >= 0
            and "error" not in row,
            f"{name}: incomplete response {row!r}",
        )
    require(
        initial["known_encoded_bytes"] == sum(row["bytes"] for row in rows),
        f"{name}: inconsistent byte accounting {initial!r}",
    )
    require(
        result["tab_stops_observed"] == 1,
        f"{name}: expected one observed tab stop",
    )
    return result, findings


def check_clean(module, browser, axe, workspace):
    result, findings = run_case(module, browser, axe, workspace, "clean")
    initial = result["initial_network"]
    require(not findings, f"clean: unexpected findings {findings!r}")
    require(not initial["encoder_assets"], "clean: unexpected encoder assets")
    require(
        0 < initial["known_encoded_bytes"] < BUDGET,
        f"clean: unexpected transfer size {initial!r}",
    )


def check_unnamed_button(module, browser, axe, workspace):
    result, findings = run_case(
        module, browser, axe, workspace, "unnamed", unnamed=True
    )
    require(
        any(
            severity == "critical"
            and rule == "button-name"
            and "#action" in details.get("selector", [])
            for severity, rule, details in findings
        ),
        f"unnamed: missing critical axe button-name finding {findings!r}",
    )
    require(
        any(
            severity == "serious"
            and rule == "missing-accessible-name"
            and details.get("role") == "button"
            for severity, rule, details in findings
        ),
        f"unnamed: missing accessibility-tree finding {findings!r}",
    )
    require(
        all(
            rule in {"button-name", "missing-accessible-name"}
            for _, rule, _ in findings
        ),
        f"unnamed: unrelated findings {findings!r}",
    )
    require(
        not result["initial_network"]["encoder_assets"],
        "unnamed: unexpected encoder assets",
    )


def check_eager_encoder(module, browser, axe, workspace):
    result, findings = run_case(
        module, browser, axe, workspace, "encoder", encoder=True
    )
    initial = result["initial_network"]
    require(
        [(severity, rule) for severity, rule, _ in findings]
        == [("serious", "eager-encoder")],
        f"encoder: unexpected findings {findings!r}",
    )
    assets = initial["encoder_assets"]
    require(
        len(assets) == 1
        and urlsplit(assets[0]).path == "/encoders/sample.json",
        f"encoder: unexpected encoder assets {assets!r}",
    )
    require(
        any(row["url"] == assets[0] for row in initial["requests"]),
        "encoder: fetch missing from initial requests",
    )
    require(
        initial["known_encoded_bytes"] < BUDGET,
        "encoder: fixture exceeded the page budget",
    )


def check_budget(module, browser, axe, workspace):
    # Measure HTTP overhead with the same number of Content-Length digits.
    padding = BUDGET - 8192
    result, findings = run_case(
        module, browser, axe, workspace, "below-budget", padding=padding
    )
    measured = result["initial_network"]["known_encoded_bytes"]
    require(
        0 < measured < BUDGET,
        f"below-budget: unexpected transfer size {measured}",
    )
    require(not findings, f"below-budget: unexpected findings {findings!r}")

    boundary_padding = padding + BUDGET - measured
    for name, extra, expected in (
        ("at-budget", 0, []),
        ("over-budget", 1, [("serious", "initial-page-budget")]),
    ):
        result, findings = run_case(
            module,
            browser,
            axe,
            workspace,
            name,
            padding=boundary_padding + extra,
        )
        initial = result["initial_network"]
        actual = initial["known_encoded_bytes"]
        require(
            actual == BUDGET + extra,
            f"{name}: expected {BUDGET + extra} encoded bytes, got {actual}",
        )
        require(
            [(severity, rule) for severity, rule, _ in findings] == expected,
            f"{name}: unexpected findings {findings!r}",
        )
        require(not initial["encoder_assets"], f"{name}: unexpected encoder assets")


def main():
    if len(sys.argv) != 2:
        raise SystemExit(f"Usage: {Path(sys.argv[0]).name} PATH_TO_AXE_JS")
    axe = Path(sys.argv[1]).resolve(strict=True)
    if not axe.is_file():
        raise SystemExit("The axe argument must be a local JavaScript file.")

    sys.dont_write_bytecode = True
    module = load_audit()
    with tempfile.TemporaryDirectory(prefix="audit-fixtures-") as temporary:
        workspace = Path(temporary).resolve()
        environment = {
            "HOME": str(workspace),
            "TMPDIR": str(workspace),
            "TMP": str(workspace),
            "TEMP": str(workspace),
            "XDG_CACHE_HOME": str(workspace / "cache"),
            "XDG_CONFIG_HOME": str(workspace / "config"),
            "XDG_DATA_HOME": str(workspace / "data"),
        }
        previous = {key: os.environ.get(key) for key in environment}
        os.environ.update(environment)
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(
                    channel="chrome",
                    headless=True,
                    args=[
                        "--disable-background-networking",
                        "--disable-component-update",
                        "--disable-sync",
                        "--no-first-run",
                        "--no-default-browser-check",
                        "--no-proxy-server",
                        "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost",
                    ],
                )
                try:
                    check_clean(module, browser, axe, workspace)
                    check_unnamed_button(module, browser, axe, workspace)
                    check_eager_encoder(module, browser, axe, workspace)
                    check_budget(module, browser, axe, workspace)
                finally:
                    browser.close()
        finally:
            for key, value in previous.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


if __name__ == "__main__":
    main()
