"""Shared helpers for the live-asset system tests.

These tests drive a real ``kidiff`` subprocess so they exercise the CLI, the
generated output tree and the HTTP server exactly as a user would. They must
not import ``kidiff.py`` because it pulls in ``wx`` at import time.
"""

import contextlib
import os
import shutil
import socket
import subprocess
import sys

import pytest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
KIDIFF_SCRIPT = os.path.join(REPO_ROOT, "kidiff", "kidiff.py")
ASSETS_DIR = os.path.join(REPO_ROOT, "kidiff", "assets")
FIXTURES_DIR = os.path.join(os.path.dirname(os.path.realpath(__file__)), "fixtures", "system")

# Layered on top of kidiff/assets so tests can serve a modified copy without
# touching the real working-copy assets.
LIVE_ASSET_NAMES = ("style.css", "triptych.css", "triptych.js", "favicon.ico")

# The triptych page loads svg-pan-zoom from a CDN; the zoom UI needs it.
SVG_PAN_ZOOM_URL = "https://cdn.jsdelivr.net/npm/svg-pan-zoom@3.6.1/dist/svg-pan-zoom.min.js"

# On-disk cache so repeated runs (and offline CI) do not re-fetch the library.
# Gitignored; see tests/.gitignore.
CACHE_DIR = os.path.join(os.path.dirname(os.path.realpath(__file__)), "cache")
SVG_PAN_ZOOM_CACHE = os.path.join(CACHE_DIR, "svg-pan-zoom-3.6.1.min.js")


def load_svg_pan_zoom():
    """Return the svg-pan-zoom source, cached on disk under tests/cache.

    The file is downloaded once and reused on later runs, so the zoom tests
    keep working without network access after the first warm-up. Only a file
    that is missing or does not look like svg-pan-zoom is re-fetched.
    """

    if os.path.exists(SVG_PAN_ZOOM_CACHE):
        with open(SVG_PAN_ZOOM_CACHE, "r", encoding="utf-8") as handle:
            cached = handle.read()

        if "svgPanZoom" in cached:
            return cached

    import urllib.request

    with urllib.request.urlopen(SVG_PAN_ZOOM_URL, timeout=30) as response:
        source = response.read().decode("utf-8")

    if "svgPanZoom" not in source:
        raise RuntimeError("unexpected svg-pan-zoom payload")

    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(SVG_PAN_ZOOM_CACHE, "w", encoding="utf-8") as handle:
        handle.write(source)

    return source


def find_kicad_cli():
    for candidate in (
        shutil.which("kicad-cli"),
        "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli",
        "/Applications/KiCad 10/KiCad 10.app/Contents/MacOS/kicad-cli",
    ):
        if candidate and os.path.exists(candidate):
            return candidate
    return None


def find_kicad_python():
    for app in ("/Applications/KiCad/KiCad.app", "/Applications/KiCad 10/KiCad 10.app"):
        python = os.path.join(
            app, "Contents", "Frameworks", "Python.framework", "Versions", "Current", "bin", "python3"
        )
        if os.path.exists(python):
            return python
    return None


REQUIRES_PCB_PLOT = shutil.which("plot_kicad_pcb") is not None or find_kicad_python() is not None
REQUIRES_SCH_PLOT = find_kicad_cli() is not None


def free_port():
    with contextlib.closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def copy_assets(destination):
    """Copy kidiff/assets into destination, returning the path."""

    shutil.copytree(ASSETS_DIR, destination)
    return destination


def build_kidiff_env(kicad_cli=None):
    """Environment for launching kidiff with the KiCad plotting tools on PATH."""

    env = os.environ.copy()
    path_parts = []

    if kicad_cli:
        path_parts.append(os.path.dirname(kicad_cli))

    path_parts.append(os.path.join(REPO_ROOT, "bin"))

    env["PATH"] = os.pathsep.join(path_parts + [env.get("PATH", "")])
    return env


@contextlib.contextmanager
def run_kidiff(repo_dir, board_relpath, rev1, rev2, output_dir, port, kicad_cli=None, extra_args=None):
    """Start ``kidiff --live-assets`` and yield its base URL once it is ready."""

    board_path = os.path.join(repo_dir, board_relpath)

    cmd = [
        sys.executable,
        KIDIFF_SCRIPT,
        board_path,
        "-a", rev1,
        "-b", rev2,
        "-o", output_dir,
        "-p", str(port),
        "--live-assets",
        "--no-browser",
    ]

    if extra_args:
        cmd += list(extra_args)

    proc = subprocess.Popen(
        cmd,
        cwd=REPO_ROOT,
        env=build_kidiff_env(kicad_cli),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    try:
        url = wait_for_server(proc, port)
        yield url
    finally:
        with contextlib.suppress(Exception):
            proc.terminate()
            proc.wait(timeout=10)
        if proc.poll() is None:
            proc.kill()


def wait_for_server(proc, port, timeout=180):
    """Poll the webserver until index.html responds, or the process dies."""

    import urllib.error
    import urllib.request
    import time

    url = "http://127.0.0.1:{}/web/index.html".format(port)
    deadline = time.time() + timeout

    while time.time() < deadline:
        if proc.poll() is not None:
            output = ""
            if proc.stdout is not None:
                output = proc.stdout.read()
            pytest.fail("kidiff exited before serving (code {}):\n{}".format(proc.returncode, output))

        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return url
        except (urllib.error.URLError, ConnectionError):
            time.sleep(0.25)

    pytest.fail("kidiff webserver did not respond within {}s".format(timeout))
