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
import re

import pytest

import schematic_diff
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


def _tile_captions(browser_page, tile_count):
    """Return the caption of every tile on the rendered index page."""

    return [
        browser_page.locator("div.gallery").nth(i).locator(".desc").inner_text().strip()
        for i in range(tile_count)
    ]


def _assert_captions_match_source_files(
    browser_page, output_dir, rev1, rev2, board_relpath, tile_count, hrefs
):
    """Each tile's caption must reflect the byte-equality of its source file."""

    filecmp = pytest.importorskip("filecmp")
    board_filename = os.path.basename(board_relpath)
    page_filename = board_filename.replace(".kicad_pcb", ".kicad_sch")

    rev1_dir = os.path.join(str(output_dir), rev1)
    rev2_dir = os.path.join(str(output_dir), rev2)

    def source_path(rev_dir, triptych_stem):
        if re.match(r"^board-\d{2}-", triptych_stem):
            return os.path.join(rev_dir, board_filename)
        return schematic_diff.schematic_file_for_page(
            rev_dir, page_filename, triptych_stem
        )

    def files_equal(a, b):
        if a is None and b is None:
            return True
        if a is None or b is None:
            return False
        return filecmp.cmp(a, b, shallow=False)

    captions = _tile_captions(browser_page, tile_count)

    mismatches = []
    for caption, href in zip(captions, hrefs):
        stem = os.path.splitext(os.path.basename(href))[0]
        identical = files_equal(source_path(rev1_dir, stem), source_path(rev2_dir, stem))
        if (caption.endswith(" (=)")) != identical:
            mismatches.append((stem, caption, identical))

    assert not mismatches, mismatches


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

        # A tile is marked " (=)" iff the source file it references is
        # byte-identical between revisions: the board .kicad_pcb for every
        # PCB tile, the resolved .kicad_sch for each schematic page.
        _assert_captions_match_source_files(
            browser_page, output_dir, rev1, rev2, board_relpath, tile_count, hrefs
        )
