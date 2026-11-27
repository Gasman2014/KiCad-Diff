"""System test for the main page gallery tile count.

Each file included in the diff gets one tile (one gallery item) on
``web/index.html``. The number of tiles must match the number of generated
triptych pages, which in turn matches the plotted layer/schematic SVGs for the
first revision.

Runs ``kidiff --live-assets`` against the fixture revisions. Skipped without
KiCad or Playwright.

See ``tests/conftest.py`` for the shared ``git_repo`` fixture and marks.
"""

import glob
import os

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
    """A minimal Playwright page; external CDN requests are blocked."""

    with playwright_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()

        def route_handler(route):
            if route.request.url.startswith(("http://127.0.0.1", "http://localhost")):
                route.continue_()
            else:
                route.abort()

        page.route("**/*", route_handler)

        try:
            yield page
        finally:
            browser.close()


def expected_tile_count(output_dir, rev_dir):
    """Count the diff files that should each become a tile.

    Tiles are built from the first revision's plots only: kidiff writes PCB
    layers as ``<project>-NN-<layer>.svg`` and schematics as ``<project>.svg`` /
    ``<project>-<name>.svg``, one tile per file.
    """

    rev_path = os.path.join(str(output_dir), rev_dir)

    board_svgs = glob.glob(os.path.join(rev_path, "pcb", "board-[0-9][0-9]-*.svg"))
    schematic_svgs = glob.glob(os.path.join(rev_path, "sch", "board*.svg"))

    assert board_svgs, "fixture should plot at least one PCB layer"

    return len(board_svgs) + len(schematic_svgs)


def test_index_tile_count_matches_diff_files(git_repo, browser_page, tmp_path):
    repo, board_relpath, rev1, rev2 = git_repo
    output_dir = tmp_path / "out"
    port = helpers.free_port()

    with helpers.run_kidiff(repo, board_relpath, rev1, rev2, str(output_dir), port, KICAD_CLI) as url:
        browser_page.goto(url)
        browser_page.wait_for_load_state("load")

        # One .gallery per tile, per index_gallery_item.html.
        tiles = browser_page.locator("div.gallery")
        tile_count = tiles.count()

        triptych_pages = glob.glob(os.path.join(str(output_dir), "web", "triptych", "*.html"))
        expected = expected_tile_count(output_dir, rev1)

        assert expected >= 1
        assert tile_count == expected, (tile_count, expected)
        assert len(triptych_pages) == expected, (len(triptych_pages), expected)

        # Every tile links to its own triptych page.
        hrefs = [
            tiles.nth(i).locator("a[href$='.html']").first.get_attribute("href")
            for i in range(tile_count)
        ]
        assert all(hrefs)
        assert len(set(hrefs)) == tile_count, hrefs
