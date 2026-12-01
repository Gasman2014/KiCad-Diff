"""System test for the board stats shown on the main page.

The index header shows Thickness, Modules, Drawings, Nets, Tracks and Zones for
each revision. The expected values are derived independently from the fixture
files, not by reusing ``getBoardData``, so a buggy counter cannot agree with the
test.

Runs ``kidiff`` against the ``tests/fixtures/stats`` revisions. Skipped without
KiCad.

See ``tests/conftest.py`` for the shared ``git_repo`` fixture and marks.
"""

import glob
import os
import re
import shutil
import subprocess

import pytest

import system_helpers as helpers
from conftest import SYSTEM_MARKS


KICAD_CLI = helpers.find_kicad_cli()

pytestmark = SYSTEM_MARKS

STATS_FIXTURES = os.path.join(os.path.dirname(os.path.realpath(__file__)), "fixtures", "stats")


def git(*args, cwd):
    return subprocess.run(
        ["git"] + list(args), cwd=str(cwd), check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def stats_repo(tmp_path):
    """Two-commit repo built from the stats fixtures."""

    repo = tmp_path / "repo"
    repo.mkdir()
    git("init", "-q", "-b", "main", cwd=repo)
    git("config", "user.email", "test@example.com", cwd=repo)
    git("config", "user.name", "kidiff test", cwd=repo)

    project = repo / "project"
    project.mkdir()

    for name in os.listdir(os.path.join(STATS_FIXTURES, "v1")):
        shutil.copy(os.path.join(STATS_FIXTURES, "v1", name), project / name)

    git("add", "-A", cwd=repo)
    git("commit", "-q", "-m", "revision one", cwd=repo)
    rev1 = git("rev-parse", "HEAD", cwd=repo)

    for name in os.listdir(os.path.join(STATS_FIXTURES, "v2")):
        shutil.copy(os.path.join(STATS_FIXTURES, "v2", name), project / name)

    git("add", "-A", cwd=repo)
    git("commit", "-q", "-m", "revision two", cwd=repo)
    rev2 = git("rev-parse", "HEAD", cwd=repo)

    return repo, "project/board.kicad_pcb", rev1, rev2


def expected_stats(board_path):
    """Count the stats straight from the board file, independently of kidiff."""

    with open(board_path, encoding="utf-8") as handle:
        text = handle.read()

    # Each primitive appears as "(\t<keyword>" at the start of a line (KiCad
    # indents with tabs). Count whole tokens so "gr_line" does not match
    # "gr_lines" style collisions.
    def count(keyword):
        return len(re.findall(r"(?m)^\s*\(" + keyword + r"\b", text))

    thickness = re.search(r"(?m)^\s*\(thickness\s+([0-9.]+)\)", text)

    return {
        "thickness": float(thickness.group(1)) if thickness else None,
        "modules": count("footprint") + count("module"),
        "drawings": count("gr_line") + count("gr_circle") + count("gr_arc")
        + count("gr_rect") + count("gr_poly") + count("gr_text"),
        "nets": len(re.findall(r'(?m)^\s*\(net\s+\d+\s+"[^"]*"', text)),
        "tracks": count("segment"),
        "zones": count("zone"),
    }


def stat_values(index_html):
    """Pull the green (revision 1) stat values out of the rendered page."""

    values = {}

    for label, key in (
        ("Thickness (mm)", "thickness"),
        ("Modules", "modules"),
        ("Drawings", "drawings"),
        ("Nets", "nets"),
        ("Tracks", "tracks"),
        ("Zones", "zones"),
    ):
        pattern = (
            r'<div class="versions">' + re.escape(label) + r"</div>\s*</td>\s*"
            r'<td[^>]*>\s*<div class="versions green">([^<]*)</div>'
        )
        match = re.search(pattern, index_html)

        assert match, "label {!r} not found in index".format(label)
        values[key] = match.group(1).strip()

    return values


def test_board_stats_match_the_board_file(stats_repo, tmp_path):
    repo, board_relpath, rev1, rev2 = stats_repo
    output_dir = tmp_path / "out"
    port = helpers.free_port()

    with helpers.run_kidiff(repo, board_relpath, rev1, rev2, str(output_dir), port, KICAD_CLI) as url:
        index_path = glob.glob(os.path.join(str(output_dir), "web", "index.html"))
        assert index_path

        with open(index_path[0], encoding="utf-8") as handle:
            index_html = handle.read()

        shown = stat_values(index_html)

    # Hard-coded expectations from how the fixture was generated (see
    # tests/fixtures/stats): v1 has 1 footprint, 2 tracks, 1 silkscreen line,
    # no zones. The green column is revision 1 (the older commit).
    expected = {
        "thickness": 1.6,
        "modules": 1,
        "drawings": 1,
        "nets": 1,
        "tracks": 2,
        "zones": 0,
    }

    for key, value in expected.items():
        if key == "thickness":
            assert float(shown[key]) == pytest.approx(value, abs=0.001), (key, shown)
        else:
            assert int(shown[key]) == value, (key, shown)

    # Cross-check the hard-coded values against the fixture so the two cannot
    # drift if the fixture is regenerated.
    assert expected_stats(os.path.join(STATS_FIXTURES, "v1", "board.kicad_pcb")) == expected
