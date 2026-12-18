#!/usr/bin/env python3
"""Render a built dashboard at 390, 768 and 1280 px and report PASS or FAIL per viewport.

Usage: check_dashboard_layout.py dashboard/rstack.html | --selftest
Opens each route in headless Chrome and fails on: page errors, page or body overflow,
elements past the viewport edge, clipped buttons, touch targets under 42 px (width <= 1000),
and text under 11 px. Exit 0 = PASS, 1 = FAIL, 2 = could not run (no playwright or Chrome).
"""
import functools
import http.server
import json
import socketserver
import sys
import threading
from pathlib import Path

VIEWPORTS = [("390", 390, 844), ("768", 768, 1024), ("1280", 1280, 800)]
STATIC_ROUTES = ["#home:", "#ideas:", "#reports:", "#lab:devices", "#lab:resources", "#lab:raw",
                 "#provenance:analyses", "#provenance:runs", "#provenance:decisions"]
SLACK = 2  # px of sub-pixel tolerance

JS_AUDIT = """
() => {
  const vw = window.innerWidth;
  const bad = [];
  const sel = ".phead, .phead *, .page > *, .bm-pcard, .xb-head, .xb-jstrip, .xb-plot, .xb-plot-ctrl, .xb-plot-actions, .rdrawer-tabs, .ov-row, .idea-card, .wr-card, .callout, .ddm";
  for (const el of document.querySelectorAll(sel)) {
    if (!el.offsetParent && getComputedStyle(el).position !== "fixed") continue;
    if (el.closest(".dbhead.tabs")) continue;
    const r = el.getBoundingClientRect();
    if (r.width && r.height && (r.right > vw + 2 || r.left < -2))
      bad.push(`past edge: .${(el.className || el.tagName).toString().slice(0, 40)} [${Math.round(r.left)},${Math.round(r.right)}]`);
  }
  for (const el of document.querySelectorAll("button, .btn, .chip, .rdrawer-btn, .rdrawer-tab, .tab, .vtab, .bm-pill, .todo.clk, .frow")) {
    if (!el.offsetParent || el.classList.contains("cb")) continue;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    const name = `.${(el.className || el.tagName).toString().slice(0, 40)}`;
    if (!el.classList.contains("crumb") && !el.classList.contains("xb-sweep-name") && !el.closest(".dbhead.tabs") && el.scrollWidth > el.clientWidth + 4)
      bad.push(`clipped: ${name} ${el.scrollWidth}>${el.clientWidth}`);
    if (vw <= 1000 && !el.classList.contains("rc-resize") && !el.classList.contains("fo") && r.height < 42)
      bad.push(`touch target: ${name} h=${Math.round(r.height)}`);
  }
  for (const el of document.querySelectorAll("body *:not(svg):not(svg *)")) {
    if (!el.offsetParent || el.children.length || !(el.innerText || "").trim()) continue;
    const fs = parseFloat(getComputedStyle(el).fontSize);
    if (fs && fs < 11) bad.push(`font ${fs}px: .${(el.className || el.tagName).toString().slice(0, 40)}`);
  }
  return {
    docOverflow: document.documentElement.scrollWidth - vw,
    bodyOverflow: document.body.scrollWidth - vw,
    bad,
  };
}
"""


def verdict(audit: dict) -> list[str]:
    """Failure messages for one audited page state; empty means it passes."""
    out = list(audit["bad"])
    for key in ("docOverflow", "bodyOverflow"):
        if audit[key] > SLACK:
            out.append(f"{key} {audit[key]}px")
    return out


def _serve(root: Path):
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    handler = functools.partial(Quiet, directory=str(root))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def run(html: Path) -> int:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("cannot run: playwright is not installed")
        return 2
    html = html.resolve()
    root = html.parent.parent if html.parent.name == "dashboard" else html.parent
    httpd = _serve(root)
    url = f"http://127.0.0.1:{httpd.server_address[1]}/{html.relative_to(root).as_posix()}"
    failures: dict[str, list[str]] = {}
    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch()
            except Exception:
                browser = p.chromium.launch(channel="chrome")
            for name, vw, vh in VIEWPORTS:
                errs: list[str] = failures.setdefault(name, [])
                page = browser.new_page(viewport={"width": vw, "height": vh})
                page.on("pageerror", lambda e, errs=errs: errs.append(f"pageerror: {e}"))
                page.goto(url + "#home:", wait_until="networkidle")
                info = page.evaluate("""() => ({
                  rep: (D.reports || []).find(r => (r.procedures || []).length)?.name || (D.reports || [])[0]?.name || '',
                  dev: (D.devices || [])[0]?.id || ''})""")
                routes = list(STATIC_ROUTES)
                if info["rep"]:
                    routes += [f"#report:{info['rep']}:{t}" for t in ("summary", "canvas", "results")]
                if info["dev"]:
                    routes.append(f"#device:{info['dev']}")
                for route in routes:
                    page.goto(url + route, wait_until="networkidle")
                    page.wait_for_timeout(150)
                    errs += [f"{route}: {m}" for m in verdict(page.evaluate(JS_AUDIT))]
                    if route == "#lab:devices":
                        for step in (".bm-pill", ".xcell"):
                            if page.locator(step).count():
                                page.locator(step).first.click()
                                page.wait_for_timeout(150)
                        if page.evaluate("document.body.classList.contains('no-right')"):
                            page.locator("#tgR").click()
                        for tab in ("plot", "tasks", "needs"):
                            btn = page.locator(f'[data-rtab="{tab}"]')
                            if btn.count():
                                btn.click()
                                page.wait_for_timeout(150)
                                errs += [f"{route} right/{tab}: {m}" for m in verdict(page.evaluate(JS_AUDIT))]
                page.close()
            browser.close()
    except Exception as exc:  # browser missing or crashed: not a layout verdict
        print(f"cannot run: {exc}")
        return 2
    finally:
        httpd.shutdown()
    for name, errs in failures.items():
        uniq = sorted(set(errs))
        print(f"{name}px: {'FAIL' if uniq else 'PASS'}")
        for m in uniq[:12]:
            print(f"  {m}")
    return 1 if any(failures.values()) else 0


def selftest() -> None:
    ok = {"docOverflow": 0, "bodyOverflow": 1, "bad": []}
    assert verdict(ok) == []
    assert verdict({**ok, "docOverflow": 12}) == ["docOverflow 12px"]
    assert verdict({**ok, "bad": ["clipped: .btn 90>80"]}) == ["clipped: .btn 90>80"]
    print("selftest ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest()
    elif len(sys.argv) == 2:
        sys.exit(run(Path(sys.argv[1])))
    else:
        sys.exit(__doc__)
