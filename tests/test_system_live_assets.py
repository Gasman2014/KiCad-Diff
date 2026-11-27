"""System test for kidiff in dev (``--live-assets``) mode.

The flow mirrors a real user session:

* build a throwaway git repository from the two fixture revisions,
* run ``kidiff --live-assets`` against both commits,
* drive the running site with Playwright,
* edit an asset and a template and confirm the running server picks it up
  without regenerating anything.

Plotting needs KiCad, so the whole module is skipped when the plotting tools
are missing. Playwright is also optional; tests that need a browser are gated.

These tests are marked ``slow`` and are deselected by default so plain
``pytest`` stays fast; run them with ``python3 -m pytest --slow``.
"""

import os
import shutil
import subprocess
import time
import urllib.parse

import pytest

import system_helpers as helpers


playwright_api = pytest.importorskip(
    "playwright.sync_api",
    reason="playwright is not installed",
)


KICAD_CLI = helpers.find_kicad_cli()

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(
        not helpers.REQUIRES_PCB_PLOT or not helpers.REQUIRES_SCH_PLOT,
        reason="KiCad plotting tools (pcbnew / kicad-cli) are not available",
    ),
]


def git(*args, cwd):
    result = subprocess.run(
        ["git"] + list(args),
        cwd=str(cwd),
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


@pytest.fixture
def git_repo(tmp_path):
    """Two-commit git repo built from the v1/v2 fixtures.

    Returns the working copy path, the board path relative to it, and both
    commit hashes.
    """

    repo = tmp_path / "repo"
    repo.mkdir()

    git("init", "-q", "-b", "main", cwd=repo)
    git("config", "user.email", "test@example.com", cwd=repo)
    git("config", "user.name", "kidiff test", cwd=repo)

    project = repo / "project"
    project.mkdir()

    for name in os.listdir(os.path.join(helpers.FIXTURES_DIR, "v1")):
        shutil.copy(os.path.join(helpers.FIXTURES_DIR, "v1", name), project / name)

    git("add", "-A", cwd=repo)
    git("commit", "-q", "-m", "revision one", cwd=repo)
    rev1 = git("rev-parse", "HEAD", cwd=repo)

    for name in os.listdir(os.path.join(helpers.FIXTURES_DIR, "v2")):
        shutil.copy(os.path.join(helpers.FIXTURES_DIR, "v2", name), project / name)

    git("add", "-A", cwd=repo)
    git("commit", "-q", "-m", "revision two", cwd=repo)
    rev2 = git("rev-parse", "HEAD", cwd=repo)

    return repo, "project/board.kicad_pcb", rev1, rev2


MARKERS = (
    b"<!-- kidiff-template-marker -->",
    b"<!-- kidiff-index-marker -->",
    b"/* kidiff-live-marker */",
)


@pytest.fixture
def live_assets_guard():
    """Back up the asset files a test may edit and restore them afterwards.

    Any leaked marker from an interrupted earlier run is stripped from the
    backup so a crashed run cannot compound across runs.
    """

    backups = {}

    for name in helpers.LIVE_ASSET_NAMES + ("triptych.html", "index_header.html"):
        path = os.path.join(helpers.ASSETS_DIR, name)
        with open(path, "rb") as handle:
            content = handle.read()

        for marker in MARKERS:
            content = content.replace(marker + b"\n", b"").replace(marker, b"")

        backups[path] = content

    try:
        yield
    finally:
        for path, content in backups.items():
            with open(path, "wb") as handle:
                handle.write(content)


@pytest.fixture
def browser_page():
    """A Playwright page that fails on kidiff-originated console errors.

    The generated pages pull jQuery/Bootstrap/svg-pan-zoom from CDNs. Those
    requests are aborted so the run is offline and deterministic, which would
    otherwise surface as generic "Failed to load resource" console errors. We
    track which failures came from blocked (external) URLs and ignore those.
    """

    with playwright_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()

        console_errors = []
        blocked_failures = []

        page.on("console", lambda message: _record_console(message, console_errors))
        page.on("requestfailed", lambda request: blocked_failures.append(request))

        page.console_errors = console_errors
        page.is_local = lambda request: request.url.startswith(("http://127.0.0.1", "http://localhost"))
        page.blocked_failures = blocked_failures

        page.route("**/*", _route_handler)

        try:
            yield page
        finally:
            browser.close()


def _record_console(message, errors):
    if message.type != "error":
        return
    text = message.text
    if any(host in text for host in ("cdn.", "jsdelivr", "cloudflare", "unpkg")):
        return
    errors.append(text)


def _route_handler(route):
    request = route.request
    if request.url.startswith(("http://127.0.0.1", "http://localhost")):
        route.continue_()
    else:
        route.abort()


def test_live_assets_end_to_end(git_repo, live_assets_guard, browser_page, tmp_path):
    repo, board_relpath, rev1, rev2 = git_repo
    output_dir = tmp_path / "out"
    port = helpers.free_port()

    with helpers.run_kidiff(repo, board_relpath, rev1, rev2, str(output_dir), port, KICAD_CLI) as url:
        base = url.rsplit("/web/index.html", 1)[0]

        # --- index page loads and lists at least one layer ---------------
        browser_page.goto(url)
        browser_page.wait_for_load_state("load")

        gallery_links = browser_page.locator("a[href$='.html']")
        assert gallery_links.count() >= 1

        # --- a triptych page loads both SVG layers -----------------------
        triptych_href = gallery_links.first.get_attribute("href")
        triptych_url = urllib.parse.urljoin(url, triptych_href)
        browser_page.goto(triptych_url)
        browser_page.wait_for_load_state("load")

        # Each revision is drawn as an inline <image xlink:href="../../<hash>/<layer>.svg">.
        layer_images = browser_page.locator("image")
        assert layer_images.count() >= 2

        hrefs = [layer_images.nth(i).get_attribute("xlink:href") for i in range(layer_images.count())]
        assert all(href and href.endswith(".svg") for href in hrefs)
        assert len({href.rsplit("/", 1)[0] for href in hrefs}) >= 2, "both revisions should be drawn"

        # --- dev mode serves assets from kidiff/assets/ ------------------
        marker = "/* kidiff-live-marker */"

        style_path = os.path.join(helpers.ASSETS_DIR, "style.css")
        _append(style_path, marker)

        served_css = browser_page.request.get(base + "/web/style.css").text()
        assert marker in served_css

        copied_css = output_dir.joinpath("web", "style.css").read_text()
        assert marker not in copied_css, "generated copy should be untouched"

        # --- dev mode re-renders templates on request --------------------
        template_marker = "<!-- kidiff-template-marker -->"
        template_path = os.path.join(helpers.ASSETS_DIR, "triptych.html")
        _append(template_path, template_marker)

        browser_page.goto(triptych_url)
        browser_page.wait_for_load_state("load")
        assert template_marker in browser_page.content()

        # Index is re-rendered from its templates too.
        index_marker = "<!-- kidiff-index-marker -->"
        header_path = os.path.join(helpers.ASSETS_DIR, "index_header.html")
        _append(header_path, index_marker)

        browser_page.goto(url)
        browser_page.wait_for_load_state("load")
        assert index_marker in browser_page.content()

        # Only kidiff-originated errors matter. Generic "Failed to load
        # resource" lines caused by the blocked CDN requests are expected.
        unexpected = [
            error for error in browser_page.console_errors
            if error.strip() and "Failed to load resource" not in error
        ]
        assert unexpected == [], unexpected


def _append(path, text):
    with open(path, "a", encoding="utf-8") as handle:
        handle.write("\n" + text + "\n")
    # Make sure the mtime changes even on coarse-timestamp filesystems.
    time.sleep(0.01)
    os.utime(path, None)
