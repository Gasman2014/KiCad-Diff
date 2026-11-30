"""System test for the diff-table tab layout on triptych pages.

The tabs are a CSS-only radio group. When the tab strip is wider than the
page (which the twelve schematic tabs, especially with " (same)" labels,
readily are), it must wrap onto further rows and the table panel must sit
below the whole strip, never overlapping it. The geometry is measured in a
real browser at a wide and a narrow viewport. Skipped without KiCad or
Playwright.

See ``tests/conftest.py`` for the shared ``git_repo`` fixture and marks.
"""

import pytest

import system_helpers as helpers
from conftest import SYSTEM_MARKS


playwright_api = pytest.importorskip(
    "playwright.sync_api",
    reason="playwright is not installed",
)


KICAD_CLI = helpers.find_kicad_cli()

pytestmark = SYSTEM_MARKS


@pytest.fixture
def browser_page():
    """A minimal Playwright page; external CDN requests are blocked.

    Falls back to a single-process browser when the normal launch fails,
    which is what restricted sandboxes (e.g. some CI runners) require.
    """

    with playwright_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception:
            browser = playwright.chromium.launch(
                args=["--no-sandbox", "--single-process"]
            )
        page = browser.new_page()

        def route_handler(route):
            if route.request.url.startswith(("http://127.0.0.1", "localhost")):
                route.continue_()
            else:
                route.abort()

        page.route("**/*", route_handler)

        try:
            yield page
        finally:
            browser.close()


def tab_geometry(page):
    """Return the bounding boxes of every tab label and of the visible panel."""

    return page.evaluate(
        """() => {
            const rects = els => Array.from(els).map(el => {
                const r = el.getBoundingClientRect();
                return {top: r.top, bottom: r.bottom, left: r.left};
            });
            const panel = document.querySelector('.tabbed > input:checked + section > div');
            return {
                tabs: rects(document.querySelectorAll('.tabbed > section > h1 > label')),
                panel: rects([panel])[0],
            };
        }"""
    )


def test_tabs_wrap_above_the_panel(git_repo, browser_page, tmp_path):
    """The tab strip may wrap, but the panel always sits below all of it."""

    repo, board_relpath, rev1, rev2 = git_repo
    output_dir = tmp_path / "out"
    port = helpers.free_port()

    with helpers.run_kidiff(repo, board_relpath, rev1, rev2, str(output_dir), port, KICAD_CLI) as url:
        base = url.rsplit("/web/index.html", 1)[0]
        # The top-sheet schematic page has the twelve schematic tabs.
        page_url = base + "/web/triptych/board.html"

        # Wide viewport: the tab strip fits in a single row.
        browser_page.set_viewport_size({"width": 1920, "height": 1080})
        browser_page.goto(page_url)
        browser_page.wait_for_load_state("load")
        wide = tab_geometry(browser_page)

        assert len(wide["tabs"]) == 12, len(wide["tabs"])
        tops = {round(tab["top"], 1) for tab in wide["tabs"]}
        assert len(tops) == 1, tops
        assert wide["panel"]["top"] >= max(t["bottom"] for t in wide["tabs"]) - 1

        # Narrow viewport: the tabs wrap, and the panel must still sit
        # below the last tab row instead of overlapping it.
        browser_page.set_viewport_size({"width": 700, "height": 1080})
        browser_page.reload()
        browser_page.wait_for_load_state("load")
        narrow = tab_geometry(browser_page)

        tops = {round(tab["top"], 1) for tab in narrow["tabs"]}
        assert len(tops) >= 2, tops
        assert narrow["panel"]["top"] >= max(t["bottom"] for t in narrow["tabs"]) - 1
