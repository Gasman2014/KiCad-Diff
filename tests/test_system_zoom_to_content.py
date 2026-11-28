"""System test for the triptych "Zoom to content" (#diff-fit) button.

Runs ``kidiff --live-assets`` against the fixture revisions, opens a triptych
page with the real svg-pan-zoom library, and checks the button fits and centres
the drawing. Skipped without KiCad or Playwright.

See ``tests/conftest.py`` for the shared ``git_repo`` fixture and marks.
"""

import glob
import os
import re
import urllib.parse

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
def zoom_page():
    """A page that loads the real svg-pan-zoom so the zoom UI initializes.

    Everything else external (jQuery, Bootstrap, Iconify) is still blocked,
    since ``window.onload`` only needs svg-pan-zoom to build the pan/zoom view.
    """

    library = helpers.load_svg_pan_zoom()

    with playwright_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()

        def route_handler(route):
            url = route.request.url

            if url.startswith(("http://127.0.0.1", "http://localhost")):
                route.continue_()
            elif url.startswith(helpers.SVG_PAN_ZOOM_URL.rsplit("/", 1)[0]):
                route.fulfill(status=200, content_type="application/javascript", body=library)
            else:
                route.abort()

        page.route("**/*", route_handler)

        try:
            yield page
        finally:
            browser.close()


def test_zoom_to_content_fits_viewport(git_repo, zoom_page, tmp_path):
    """Clicking "Zoom to content" (#diff-fit) fits the drawing into the viewport.

    The generated SVG layer is much wider (30 mm) than it is tall, so fitting
    to content must zoom out to a sensible level and centre the drawing, not
    leave it clipped or shrunk to a dot.
    """

    repo, board_relpath, rev1, rev2 = git_repo
    output_dir = tmp_path / "out"
    port = helpers.free_port()

    with helpers.run_kidiff(repo, board_relpath, rev1, rev2, str(output_dir), port, KICAD_CLI) as url:
        zoom_page.goto(url)
        zoom_page.wait_for_load_state("load")

        # Pick a PCB layer page: PCB SVGs are cropped to content, schematic ones
        # are not (so their fit button is disabled).
        pcb_href = _pcb_layer_href(zoom_page)
        zoom_page.goto(urllib.parse.urljoin(url, pcb_href))
        zoom_page.wait_for_load_state("load")

        # Wait for window.onload to build the pan/zoom view and attach buttons.
        zoom_page.wait_for_function(
            "typeof pan_zoom_diff !== 'undefined' && pan_zoom_diff !== null", timeout=15000
        )

        # The initial view must already be fitted to content, without a click.
        zoom_page.wait_for_function(
            "() => pan_zoom_diff.getZoom() !== 1 || pan_zoom_diff.getPan().x !== 0",
            timeout=15000,
        )
        _assert_fitted(_content_geometry(zoom_page))

        # Start from a deliberately wrong viewport so the button's effect is clear.
        zoom_page.evaluate("pan_zoom_diff.zoom(4); pan_zoom_diff.pan({x: -500, y: -500});")

        before = _read_pan_zoom(zoom_page)

        zoom_page.click("#diff-fit")

        # fit_to_content resolves asynchronously (it measures the SVG sources).
        _wait_for_zoom_change(zoom_page, before["zoom"])

        after = _read_pan_zoom(zoom_page)

        # --- the viewport actually changed -------------------------------
        assert after["zoom"] != pytest.approx(before["zoom"]), "zoom did not change"
        assert (after["pan"]["x"], after["pan"]["y"]) != (before["pan"]["x"], before["pan"]["y"]), \
            "pan did not change"

        # --- the fit is reasonable ---------------------------------------
        _assert_fitted(_content_geometry(zoom_page))


def _assert_fitted(geometry):
    """Assert content is inside, centred, and fills the viewport."""

    # Content is fully within the viewport (with a small tolerance).
    tolerance = 1.0
    assert geometry["left"] >= -tolerance
    assert geometry["top"] >= -tolerance
    assert geometry["right"] <= geometry["viewport_width"] + tolerance
    assert geometry["bottom"] <= geometry["viewport_height"] + tolerance

    # ...and it is centred.
    centre_x = (geometry["left"] + geometry["right"]) / 2
    centre_y = (geometry["top"] + geometry["bottom"]) / 2
    assert centre_x == pytest.approx(geometry["viewport_width"] / 2, abs=2.0)
    assert centre_y == pytest.approx(geometry["viewport_height"] / 2, abs=2.0)

    # ...filling most of at least one axis (the fit margin is 0.98).
    fill_x = (geometry["right"] - geometry["left"]) / geometry["viewport_width"]
    fill_y = (geometry["bottom"] - geometry["top"]) / geometry["viewport_height"]
    assert max(fill_x, fill_y) > 0.9, (fill_x, fill_y)
    assert max(fill_x, fill_y) <= 1.0 + 0.02, (fill_x, fill_y)


def test_zoom_to_content_disabled_when_frame_plotted(git_repo, zoom_page, tmp_path):
    """With -f (full page frame) there are no board bounds, so the button is disabled.

    The SVG keeps the whole page viewBox, so "zoom to contents" could only fit
    the page. Hide the option rather than offer something misleading.
    """

    repo, board_relpath, rev1, rev2 = git_repo
    output_dir = tmp_path / "out"
    port = helpers.free_port()

    with helpers.run_kidiff(
        repo, board_relpath, rev1, rev2, str(output_dir), port, KICAD_CLI, extra_args=["-f"]
    ) as url:
        zoom_page.goto(url)
        zoom_page.wait_for_load_state("load")

        triptych_href = zoom_page.locator("a[href$='.html']").first.get_attribute("href")
        zoom_page.goto(urllib.parse.urljoin(url, triptych_href))
        zoom_page.wait_for_load_state("load")

        zoom_page.wait_for_function(
            "typeof pan_zoom_diff !== 'undefined' && pan_zoom_diff !== null", timeout=15000
        )

        # The disabled state is applied after the SVG viewBox is fetched.
        button = zoom_page.locator("#diff-fit")
        zoom_page.wait_for_function("() => document.getElementById('diff-fit').disabled", timeout=15000)

        assert button.is_disabled()
        assert "unavailable" in button.get_attribute("title").lower()

        # Clicking it (forced) must not move the view.
        before = _read_pan_zoom(zoom_page)
        zoom_page.eval_on_selector("#diff-fit", "el => el.click()")
        zoom_page.wait_for_timeout(500)
        after = _read_pan_zoom(zoom_page)

        assert after["zoom"] == pytest.approx(before["zoom"])
        assert after["pan"] == before["pan"]


def test_svg_view_flags_are_written(git_repo, tmp_path):
    """kidiff should stamp each SVG with an authoritative cropped/page flag."""

    repo, board_relpath, rev1, rev2 = git_repo

    def flag_of(path):
        head = open(path, encoding="utf-8").read(2000)
        match = re.search(r'data-kidiff-view="([^"]+)"', head)
        return match.group(1) if match else None

    cropped_out = tmp_path / "out-cropped"

    with helpers.run_kidiff(repo, board_relpath, rev1, rev2, str(cropped_out), helpers.free_port(), KICAD_CLI):
        pcb_svgs = glob.glob(os.path.join(str(cropped_out), rev1, "pcb", "board-*.svg"))
        sch_svgs = glob.glob(os.path.join(str(cropped_out), rev1, "sch", "board*.svg"))

        assert pcb_svgs and sch_svgs

        # The fixture board only has F_Cu content; empty layers have nothing to
        # crop to and keep the page flag.
        fcu = [svg for svg in pcb_svgs if "-00-F_Cu" in os.path.basename(svg)]
        assert fcu, pcb_svgs
        assert all(flag_of(svg) == "cropped" for svg in fcu), [flag_of(s) for s in fcu]

        # Every SVG carries a flag, never nothing.
        assert all(flag_of(svg) in ("cropped", "page") for svg in pcb_svgs)
        assert all(flag_of(svg) == "page" for svg in sch_svgs), [flag_of(s) for s in sch_svgs]

    frame_out = tmp_path / "out-frame"

    with helpers.run_kidiff(
        repo, board_relpath, rev1, rev2, str(frame_out), helpers.free_port(), KICAD_CLI, extra_args=["-f"]
    ):
        pcb_svgs = glob.glob(os.path.join(str(frame_out), rev1, "pcb", "board-*.svg"))
        fcu = [svg for svg in pcb_svgs if "-00-F_Cu" in os.path.basename(svg)]
        assert fcu
        # -f disables cropping, so even the F_Cu layer keeps the page view.
        assert all(flag_of(svg) == "page" for svg in fcu), [flag_of(s) for s in fcu]


def _pcb_layer_href(page):
    """Return the href of a PCB layer triptych page (the F_Cu layer)."""

    hrefs = page.evaluate(
        "[...document.querySelectorAll('a[href$=\".html\"]')].map(a => a.getAttribute('href'))"
    )

    for href in hrefs:
        if "00-F" in href:
            return href

    raise AssertionError("no PCB layer triptych page found: {}".format(hrefs))


def _read_pan_zoom(page):
    return page.evaluate(
        """() => ({
            zoom: pan_zoom_diff.getZoom(),
            pan: pan_zoom_diff.getPan(),
        })"""
    )


def _wait_for_zoom_change(page, previous_zoom):
    page.wait_for_function(
        "previous => Math.abs(pan_zoom_diff.getZoom() - previous) > 1e-6",
        arg=previous_zoom,
        timeout=15000,
    )


def _content_geometry(page):
    """Return where the union of layer content lands on screen after fitting."""

    return page.evaluate(
        """async () => {
            const images = document.querySelectorAll('#svg-compo-diff image');
            const bounds = await get_images_content_bounds(images);
            const sizes = pan_zoom_diff.getSizes();
            const scale = sizes.realZoom;
            const pan = pan_zoom_diff.getPan();

            return {
                viewport_width: sizes.width,
                viewport_height: sizes.height,
                left: bounds.x * scale + pan.x,
                top: bounds.y * scale + pan.y,
                right: (bounds.x + bounds.width) * scale + pan.x,
                bottom: (bounds.y + bounds.height) * scale + pan.y,
            };
        }"""
    )
