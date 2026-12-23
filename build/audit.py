#!/usr/bin/env python3
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import sys
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from playwright.sync_api import sync_playwright


class StaticHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'")
        super().end_headers()


# Selectors describe the live DOM. Collect the original styles before the contrast stress test.
DOM = r"""() => {
  const sel = e => {
    const path = [];
    while (e && e.nodeType === 1) {
      if (e.id && document.querySelectorAll('#' + CSS.escape(e.id)).length === 1) {
        path.unshift('#' + CSS.escape(e.id)); break;
      }
      const tag = e.localName;
      let n = 1;
      for (let p = e.previousElementSibling; p; p = p.previousElementSibling)
        if (p.localName === tag) n++;
      path.unshift(tag + ':nth-of-type(' + n + ')');
      e = e.parentElement;
    }
    return path.join(' > ');
  };
  const visible = e => e.checkVisibility() && e.getClientRects().length &&
    getComputedStyle(e).visibility === 'visible';
  const style = e => {
    const s = getComputedStyle(e);
    return [s.outlineStyle,s.outlineWidth,s.outlineColor,s.boxShadow,
      s.backgroundColor,s.color,s.borderColor,s.borderWidth,s.textDecorationLine];
  };
  const controls = [...document.querySelectorAll(
    'a[href],area[href],button,input,select,textarea,summary,[tabindex],' +
    '[contenteditable=true],[role=button],[role=link],[role=checkbox],' +
    '[role=radio],[role=switch],[role=combobox],[role=slider],[role=textbox]'
  )].filter(e => visible(e) && !e.matches(':disabled') && !e.closest('[inert]'));
  const walk = q => [...document.querySelectorAll(q)].filter(visible);
  const w = document.documentElement.clientWidth;
  return {
    controls: controls.map(e => ({selector:sel(e),style:style(e),
      sequential:e.tabIndex >= 0 || (e.matches('summary') && !e.hasAttribute('tabindex')),
      radio:e.matches('input[type=radio]') && !!e.name})),
    landmarks:walk('main,nav,aside,header,footer,form[aria-label],section[aria-label],' +
      '[role=main],[role=navigation],[role=banner],[role=contentinfo],[role=region],' +
      '[role=complementary],[role=search]').map(e=>[sel(e),e.getAttribute('role')||e.localName]),
    headings:walk('h1,h2,h3,h4,h5,h6,[role=heading]').map(e=>[
      sel(e),e.getAttribute('aria-level')||e.tagName.slice(1),e.innerText.trim().slice(0,100)]),
    live:walk('[role=status],[role=alert],[role=log],[aria-live],output').map(e=>[
      sel(e),e.getAttribute('role')||e.localName,e.getAttribute('aria-live')]),
    viewport:w, scroll_width:document.documentElement.scrollWidth,
    protruding:walk('body *').filter(e=>{
      const r=e.getBoundingClientRect(); return r.right>w+1 || r.left < -1;
    }).slice(0,12).map(sel)
  };
}"""

FOCUS = r"""selectors => {
  const e=document.activeElement, s=getComputedStyle(e);
  const i=selectors.findIndex(q=>document.querySelector(q)===e);
  const r=e.getBoundingClientRect();
  return [i,[s.outlineStyle,s.outlineWidth,s.outlineColor,s.boxShadow,
    s.backgroundColor,s.color,s.borderColor,s.borderWidth,s.textDecorationLine],
    r.bottom>0 && r.top<innerHeight && r.right>0 && r.left<innerWidth,
    e.matches(':focus-visible')];
}"""


def network(session):
    rows = {}
    finished = []

    def request(event):
        key = event["requestId"]
        if key in rows and "redirectResponse" in event:
            previous = rows.pop(key)
            previous.update(status=event["redirectResponse"]["status"],
                            bytes=event["redirectResponse"].get("encodedDataLength"))
            finished.append(previous)
        rows[key] = dict(url=event["request"]["url"], kind=event.get("type"),
                         method=event["request"]["method"], bytes=None)

    def response(event):
        if event["requestId"] in rows:
            rows[event["requestId"]]["status"] = event["response"]["status"]

    def end(event):
        row = rows.pop(event["requestId"], None)
        if row:
            row["bytes"] = event.get("encodedDataLength")
            if "errorText" in event:
                row["error"] = event["errorText"]
            finished.append(row)

    session.on("Network.requestWillBeSent", request)
    session.on("Network.responseReceived", response)
    session.on("Network.loadingFinished", end)
    session.on("Network.loadingFailed", end)
    session.send("Network.enable")
    session.send("Network.setCacheDisabled", {"cacheDisabled": True})
    return lambda: [dict(r) for r in [*finished, *rows.values()]]


def audit(context, url, root_page, axe, result, finding):
    page = context.new_page()
    session = context.new_cdp_session(page)
    snapshot = network(session)
    page.on("pageerror", lambda exc: finding("serious", "page-error", detail=str(exc)))
    response = page.goto(url, wait_until="load", timeout=15000)
    if not response or response.status >= 400:
        finding("serious", "navigation", status=response.status if response else None)
    page.wait_for_load_state("networkidle", timeout=15000)
    page.wait_for_timeout(1000)
    if page.locator("html").get_attribute("data-theme") != result["scheme"]:
        finding("serious", "unexpected-theme")
    rows = snapshot()
    result["initial_network"] = {
        "window": "navigation through network idle plus 1000 ms, before keyboard input",
        "known_encoded_bytes": sum(r["bytes"] or 0 for r in rows),
        "requests": rows,
        "encoder_assets": [r["url"] for r in rows if "/encoders/" in urlsplit(r["url"]).path],
    }
    initial = result["initial_network"]
    if initial["encoder_assets"]:
        finding("serious", "eager-encoder")
    if initial["known_encoded_bytes"] > 256 * 1024:
        finding("serious", "initial-page-budget")
    for row in rows:
        if row.get("status") != 200 or row["bytes"] is None or "error" in row:
            finding("serious", "incomplete-response", url=row["url"])
    dom = page.evaluate(DOM)
    controls = dom.pop("controls")
    result["document"] = dom
    if dom["scroll_width"] > dom["viewport"] + 1:
        finding("moderate", "horizontal-overflow", selectors=dom["protruding"])

    # Chromium's computed accessible names include native labels and text alternatives.
    ax = session.send("Accessibility.getFullAXTree")["nodes"]
    roles = {"button", "link", "checkbox", "radio", "switch", "textbox", "combobox",
             "slider", "spinbutton", "searchbox", "listbox", "DisclosureTriangle"}
    for node in ax:
        if (node.get("ignored") or node.get("role", {}).get("value") not in roles
                or node.get("name", {}).get("value", "").strip()):
            continue
        backend = node.get("backendDOMNodeId")
        selector = None
        if backend:
            obj = session.send("DOM.resolveNode", {"backendNodeId": backend})["object"]
            selector = session.send("Runtime.callFunctionOn", {
                "objectId": obj["objectId"], "returnByValue": True,
                "functionDeclaration": """function(){
                  const p=[]; for(let e=this;e && e.localName;e=e.parentElement){
                    p.unshift(e.localName+':nth-child('+
                      (1+[...e.parentNode.children].indexOf(e))+')');
                  } return p.join(' > ');
                }""",
            })["result"].get("value")
        finding("serious", "missing-accessible-name", selector=selector,
                role=node["role"]["value"])

    report = page.evaluate("""async () => {
          const r=await window.axe.run(document);
          return {violations:r.violations.map(v=>({id:v.id,impact:v.impact,
            nodes:v.nodes.map(n=>({target:n.target,impact:n.impact,detail:n.failureSummary}))})),
            contrast_incomplete:r.incomplete.filter(v=>v.id==='color-contrast')
              .flatMap(v=>v.nodes.map(n=>({target:n.target,detail:n.failureSummary}))),
            contrast_pass:r.passes.filter(v=>v.id==='color-contrast')
              .reduce((sum,v)=>sum+v.nodes.length,0)};
        }""")
    for v in report.pop("violations"):
        for node in v["nodes"]:
            finding(node["impact"] or v["impact"] or "review", v["id"],
                    selector=node["target"], detail=node["detail"])
    result["contrast"] = report
    # Gradients leave some axe checks unresolved. Also test a solid backdrop
    # with the least favorable RGB channels of the current ambient gradient.
    if report["contrast_incomplete"]:
        stress = page.evaluate("""async () => {
          const body = document.body;
          const original = body.style.cssText;
          try {
            body.style.background = document.documentElement.dataset.theme === 'light'
              ? '#eaf4ee' : '#0b1b15';
            const r = await axe.run(document, {runOnly:['color-contrast']});
            return {violations:r.violations.flatMap(v=>v.nodes.map(n=>n.target)),
              unresolved:r.incomplete.flatMap(v=>v.nodes.map(n=>n.target)),
              passed:r.passes.reduce((sum,v)=>sum+v.nodes.length,0)};
          } finally {
            body.style.cssText = original;
          }
        }""")
        result["solid_backdrop"] = stress
        for selector in stress["violations"]:
            finding("serious", "solid-backdrop-contrast", selector=selector)
    selectors = [c["selector"] for c in controls]
    seen = set()
    for _ in range(2 * len(controls) + 8):
        page.keyboard.press("Tab")
        i, style, onscreen, focus_visible = page.evaluate(FOCUS, selectors)
        if i < 0:
            continue
        if i in seen:
            break
        seen.add(i)
        c = controls[i]
        if not onscreen:
            page.wait_for_timeout(250)
            i, style, onscreen, focus_visible = page.evaluate(FOCUS, selectors)
        if not onscreen or (style == c["style"] and style[0] == "none"):
            finding("review", "keyboard-focus-indicator", selector=c["selector"],
                    intersects_viewport=onscreen, focus_visible=focus_visible)
    for i, c in enumerate(controls):
        if c["sequential"] and not c["radio"] and i not in seen:
            finding("review", "unreached-by-tab", selector=c["selector"])
    result["tab_stops_observed"] = len(seen)

    if root_page:
        summaries = page.locator("#signal-panel details > summary:first-of-type")
        result["signal_summaries"] = summaries.count()
        if not summaries.count():
            finding("review", "signal-panel-summaries-absent")
        for summary in summaries.all():
            if not summary.is_visible():
                continue
            details = summary.locator("..")
            selector = summary.evaluate("""e => [...document.querySelectorAll(
              '#signal-panel details > summary:first-of-type')].indexOf(e)""")
            summary.focus()
            for key in ("Enter", "Space"):
                before = details.evaluate("e=>e.open")
                summary.press(key)
                if details.evaluate("e=>e.open") == before:
                    finding("serious", "summary-keyboard-toggle", summary_index=selector, key=key)
                else:
                    summary.press(key)


def run(root, axe):
    failed = False
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", args=[
            "--disable-background-networking", "--no-proxy-server",
            "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
        ])
        for path in ("", "docs/", "explore.html"):
            for width in (320, 1440):
                for scheme in ("dark", "light"):
                    result = dict(page=urljoin(root, path), width=width, scheme=scheme,
                                  findings=[], blocked=[])
                    context = browser.new_context(viewport={"width": width, "height": 900},
                                                  color_scheme=scheme, service_workers="block",
                                                  accept_downloads=False)

                    def finding(severity, rule, **data):
                        result["findings"].append(dict(severity=severity, rule=rule, **data))

                    def route(handler):
                        req = handler.request
                        if req.method == "GET" and req.url.startswith(root):
                            handler.continue_()
                        else:
                            result["blocked"].append({"url": req.url, "method": req.method})
                            handler.abort()

                    try:
                        context.route("**/*", route)
                        context.route_web_socket("**/*", lambda ws: (finding("serious", "unexpected-socket"), ws.close()))
                        context.add_init_script(path=axe)
                        audit(context, result["page"], not path, axe, result, finding)
                        result["initial_network"]["measurement"] = (
                            "Chromium encoded lengths on a cold loopback load. "
                            "Transport headers, compression and latency on the origin connection "
                            "are not represented reliably."
                        )
                    except Exception as exc:
                        finding("serious", "audit-incomplete", detail=str(exc))
                    finally:
                        context.close()
                    if result["blocked"]:
                        finding("serious", "blocked-network-request")
                    failed |= any(f["severity"] in ("serious", "critical")
                                  for f in result["findings"])
                    print(json.dumps(result, ensure_ascii=True), flush=True)
        browser.close()
    return int(failed)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python build/audit.py PATH_TO_AXE_MIN_JS")
    axe = Path(sys.argv[1]).resolve(strict=True)
    dist = Path(__file__).resolve().parents[1] / "dist"
    if not (dist / "explore.html").is_file() or any(f.is_symlink() for f in dist.rglob("*")):
        raise SystemExit("Build a complete static site with WITH_PLAYGROUND=1 first")
    handler = partial(StaticHandler, directory=str(dist))
    with ThreadingHTTPServer(("localhost", 0), handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            sys.exit(run(f"http://localhost:{server.server_port}/", axe))
        finally:
            server.shutdown()