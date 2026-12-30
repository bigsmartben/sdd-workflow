"""Run the localized reference application and its prototype in native Chrome.

The user-facing product here is a local executable sample. This walkthrough
checks observable differences. It never records a design or acceptance decision.
"""

import hashlib
import json
import re
import secrets
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright

PROTOTYPE = Path(__file__).with_name("orders.html").read_text(encoding="utf-8")
PRODUCT = re.sub(
    r"// Fixture boundary.*?// End fixture",
    """
    document.querySelector('time').textContent = new Date().toTimeString().slice(0, 8)
    async function exportRows(selected) {
      const response = await fetch('/export', {method: 'POST', body: JSON.stringify(selected)})
      if (!response.ok) throw Error(response.status)
      return response.text()
    }
    """,
    PROTOTYPE,
    flags=re.S,
)
CSV = b"order_id,amount\nA103,270\nA105,180"
PRICES = {"A103": 270, "A105": 180, "A106": 360}
VIEWS = [(390, 844), (1280, 800)]


class Export(BaseHTTPRequestHandler):
    """A test session can access active orders only. One transient outage per run."""

    def do_GET(self):
        if self.path != "/":
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(self.server.page.encode())

    def do_POST(self):
        ids = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if (
            self.path != "/export"
            or self.headers.get("Cookie") != f"session={self.server.session}"
            or not ids
            or not set(ids) <= PRICES.keys()
        ):
            return self.send_error(403)
        if self.server.offline:
            self.server.offline = False
            return self.send_error(503)
        self.send_response(200)
        self.send_header("Content-Type", "text/csv")
        self.end_headers()
        self.wfile.write(
            ("order_id,amount\n" + "\n".join(f"{k},{PRICES[k]}" for k in ids)).encode()
        )


def exercise(browser, address, size, output=None, *, session=None):
    name = "product" if session else "prototype"
    observed = {}
    width, height = size
    page = browser.new_page(locale="zh-CN", viewport={"width": width, "height": height})
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.set_default_timeout(3000)
    try:
        if session:
            endpoint = address + "export"
            observed["anonymous"] = page.request.post(endpoint, data=["A103"]).status
            observed["self_assigned"] = page.request.post(
                endpoint, data=["A103"], headers={"Cookie": "role=exporter"}
            ).status
            page.context.add_cookies(
                [dict(name="session", value=session, url=address, httpOnly=True)]
            )
            observed["mixed_archived"] = page.request.post(
                endpoint, data=["A103", "A104"]
            ).status
            assert all(status == 403 for status in observed.values())
            responses = []
            page.on(
                "response",
                lambda res: (
                    responses.append(res.status) if res.url == endpoint else None
                ),
            )
        page.goto(address)
        assert page.locator("[data-spec-ref]").count() == 2
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (
            "clipped"
        )
        buttons = page.get_by_role("button", include_hidden=True)
        assert buttons.count() == 1, "unexpected action"
        button = page.get_by_role("button", name="导出订单")
        assert button.is_visible(), "hidden action"
        expect(button).to_be_disabled()
        boxes = page.get_by_role("checkbox")
        expect(boxes.nth(1)).to_be_disabled()
        assert page.get_by_text("已归档，无法导出").is_visible(), "permission"
        page.keyboard.press("Tab")
        page.keyboard.press("Space")
        boxes.nth(2).check()
        button.click()
        expect(page.get_by_role("status"), "missing error").to_have_text(
            "导出失败，已保留选择", timeout=1800
        )
        retry = page.get_by_role("button", name="重试")
        expect(retry).to_be_focused()
        assert boxes.nth(0).is_checked() and boxes.nth(2).is_checked(), "lost selection"
        if output is not None:
            # Only the characters of the clock may vary. Check its format and
            # retain the raw image before normalizing those digits for comparison.
            clock = page.locator("time")
            expect(clock).to_have_text(re.compile(r"^\d\d:\d\d:\d\d$"))
            page.screenshot(path=output / f"{width}-{name}-raw.png")
            clock.evaluate("node => node.textContent = '00:00:00'")
            page.screenshot(path=output / f"{width}-{name}.png")
        with page.expect_download() as download:
            page.keyboard.press("Enter")
        contents = download.value.path().read_bytes()
        assert contents == CSV, "exported rows"
        expect(page.get_by_role("status")).to_have_text("已导出 2 笔订单")
        assert not errors, errors
        if session:
            assert responses == [503, 200], responses
            observed["export_responses"] = responses
        return {"csv": contents.decode(), **observed}
    finally:
        page.close()


def run(server, browser, output):
    url = f"http://127.0.0.1:{server.server_port}/"
    server.session = secrets.token_urlsafe()
    prototype = output / "prototype.html"
    prototype.write_text(PROTOTYPE, encoding="utf-8")
    report = {
        "browser": browser.version,
        "locale": "zh-CN",
        "role": "exporter",
        "allowed_variation": "Clock digits only",
        "views": {},
        "rejected": {},
    }
    for size in VIEWS:
        width, height = size
        server.page, server.offline = PRODUCT, True
        expected = exercise(browser, prototype.as_uri(), size, output)
        observed = exercise(browser, url, size, output, session=server.session)
        assert expected["csv"] == observed["csv"]
        assert (output / f"{width}-prototype.png").read_bytes() == (
            output / f"{width}-product.png"
        ).read_bytes()
        report["views"][f"{width}x{height}"] = {
            **observed,
            "retry": "selection retained",
            "normalized_renders": "equal",
        }

    for defect, before, after, reason in [
        (
            "dead",
            "button.onclick = async () => {",
            "button.onclick = async () => { return",
            "missing error",
        ),
        ("unreachable", "if (!attempts++)", "if (false)", "missing error"),
        ("permission", "无法导出", "可以导出", "permission"),
        ("invented", "</main>", "<button>删除</button></main>", "unexpected action"),
        ("hidden", "<button ", "<button hidden ", "hidden action"),
        ("clipped", "max-width: 540px", "min-width: 760px", "clipped"),
        (
            "lost",
            "catch {",
            "catch { document.querySelector('input').checked = false",
            "lost selection",
        ),
    ]:
        is_prototype = defect in {"dead", "unreachable", "permission", "invented"}
        variant = (PROTOTYPE if is_prototype else PRODUCT).replace(before, after)
        assert variant.count("data-spec-ref") == 2
        if is_prototype:
            bad = output / f"{defect}.html"
            bad.write_text(variant, encoding="utf-8")
        else:
            server.page, server.offline = variant, True
        try:
            exercise(
                browser,
                bad.as_uri() if is_prototype else url,
                VIEWS[0],
                session=None if is_prototype else server.session,
            )
        except AssertionError as exc:
            assert reason in str(exc), (defect, exc)
            report["rejected"][defect] = reason
        else:
            raise AssertionError(f"undetected mutation: {defect}")
    report["sha256"] = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in output.iterdir()
    }
    report["sha256"]["served_html"] = hashlib.sha256(PRODUCT.encode()).hexdigest()
    report["sha256"]["implementation"] = hashlib.sha256(
        Path(__file__).read_bytes()
    ).hexdigest()
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    with (
        ThreadingHTTPServer(("127.0.0.1", 0), Export) as server,
        sync_playwright() as playwright,
    ):
        Thread(target=server.serve_forever, daemon=True).start()
        browser = playwright.chromium.launch(channel="chrome")
        try:
            root = Path(tempfile.mkdtemp(prefix="orders-"))
            print(root)
            run(server, browser, root)
        finally:
            browser.close()
            server.shutdown()
