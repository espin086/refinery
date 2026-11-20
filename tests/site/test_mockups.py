"""Browser checks for the static web-product mock-ups in site/mockups."""

from pathlib import Path

import pytest

playwright_sync = pytest.importorskip("playwright.sync_api")

pytestmark = pytest.mark.browser

MOCKUPS = Path(__file__).resolve().parents[2] / "site" / "mockups"
BANNER = "Mock-up, not a working page"
HEADINGS = {
    "index.html": ["Refinery web product: mock-ups", "Supplier portal", "Operator console"],
    "supplier.html": [
        "Supplier portal",
        "Upload your export",
        "Run status",
        "Grant settings",
        "Remove my data",
    ],
    "buyer.html": ["Dataset catalog", "Dataset card", "Model proof", "Download"],
    "labeler.html": ["Labeling task", "Model suggestion", "Quality check"],
    "operator.html": [
        "Infrastructure",
        "Pipeline runs",
        "Labeling jobs by tier",
        "Training jobs",
        "End-to-end cost report",
    ],
}


@pytest.fixture(scope="module")
def browser():
    with playwright_sync.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception:  # bundled browser not installed: use system Chrome
            try:
                b = p.chromium.launch(channel="chrome")
            except Exception as exc:
                pytest.skip(f"no usable chromium: {exc}")
        yield b
        b.close()


def _open(browser, name, width):
    ctx = browser.new_context(viewport={"width": width, "height": 900})
    page = ctx.new_page()
    errors, requests = [], []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda r: requests.append(r.url))
    page.goto((MOCKUPS / name).as_uri())
    return ctx, page, errors, requests


@pytest.mark.parametrize("name", sorted(HEADINGS))
def test_page_content_and_no_network(browser, name):
    ctx, page, errors, requests = _open(browser, name, 1280)
    try:
        assert BANNER in page.locator(".banner").inner_text()
        text = page.locator("h1, h2, h3").all_inner_texts()
        joined = "\n".join(text)
        for heading in HEADINGS[name]:
            assert heading in joined, f"{heading!r} missing on {name}"
        assert errors == []
        external = [u for u in requests if not u.startswith(("file:", "data:", "about:"))]
        assert external == []
        assert "—" not in page.content()
    finally:
        ctx.close()


@pytest.mark.parametrize("name", sorted(HEADINGS))
def test_no_horizontal_scroll_at_390(browser, name):
    ctx, page, errors, _ = _open(browser, name, 390)
    try:
        widths = page.evaluate(
            "[document.documentElement.scrollWidth, document.documentElement.clientWidth]"
        )
        assert widths[0] <= widths[1], f"{name} scrolls horizontally: {widths}"
        assert errors == []
    finally:
        ctx.close()
