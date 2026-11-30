"""System test for the schematic diff tables at the bottom of a triptych page.

The schematic-diff logic itself is covered by the fast unit tests in
``tests/test_sch_diff.py``. This test only checks the end-to-end wiring: that
``kidiff`` extracts the sheet files, maps each plotted sheet to its
``.kicad_sch`` file, and renders the tables into the generated pages. The
fixture revisions move the top sheet's wire end from 150 to 160 and the sub
sheet's wire end from 120 to 125, so each sheet's triptych page must show
its own change and not the other sheet's.

Runs ``kidiff`` against the fixture revisions. Skipped without KiCad.

See ``tests/conftest.py`` for the shared ``git_repo`` fixture and marks.
"""

import os
import re
import shutil
import subprocess

import pytest

import system_helpers as helpers
from conftest import SYSTEM_MARKS


KICAD_CLI = helpers.find_kicad_cli()

pytestmark = SYSTEM_MARKS


def triptych_tabs(html):
    """Map each tab label to the HTML of its section."""

    tabs = {}
    for section in re.findall(r"<section>(.*?)</section>", html, re.S):
        label = re.search(r"<label[^>]*>([^<]*)</label>", section)
        assert label, "tab section without a label: {}".format(section[:200])
        tabs[label.group(1)] = section
    return tabs


def data_rows(section_html):
    """Return the table rows that carry data cells, ignoring header rows."""

    rows = re.findall(r"<tr>(.*?)</tr>", section_html, re.S)
    return [row for row in rows if "<td" in row]


def read_page(output_dir, name):
    path = os.path.join(str(output_dir), "web", "triptych", name)
    assert os.path.exists(path), "no triptych page {}".format(name)

    with open(path, encoding="utf-8") as handle:
        return handle.read()


def test_schematic_pages_show_their_own_changes(git_repo, tmp_path):
    """Each sheet's page shows its sheet's diff, not another sheet's."""

    repo, board_relpath, rev1, rev2 = git_repo
    output_dir = tmp_path / "out"
    port = helpers.free_port()

    with helpers.run_kidiff(repo, board_relpath, rev1, rev2, str(output_dir), port, KICAD_CLI):
        top_tabs = triptych_tabs(read_page(output_dir, "board.html"))
        sub_tabs = triptych_tabs(read_page(output_dir, "board-sub.html"))

    # The top sheet's wire end moved from 150 to 160.
    assert "Wires" in top_tabs, sorted(top_tabs)
    top_rows = data_rows(top_tabs["Wires"])
    assert any("150 100" in row for row in top_rows), top_rows
    assert any("160 100" in row for row in top_rows), top_rows
    # The sub-sheet reference itself is unchanged between the revisions,
    # so its tab is marked empty.
    assert not data_rows(top_tabs["Sheets (=)"]), top_tabs["Sheets (=)"]
    # The sub sheet's change must not leak into the top page's tables.
    assert not any("125 100" in row for row in top_rows), top_rows

    # The sub sheet's wire end moved from 120 to 125.
    sub_rows = data_rows(sub_tabs["Wires"])
    assert any("120 100" in row for row in sub_rows), sub_rows
    assert any("125 100" in row for row in sub_rows), sub_rows
    # The top sheet's change must not leak into the sub page's tables.
    assert not any("160 100" in row for row in sub_rows), sub_rows


def git(*args, cwd):
    return subprocess.run(
        ["git"] + list(args), cwd=str(cwd), check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def git_repo_missing_subsheet(tmp_path):
    """Two-commit repo where the sub-sheet file is absent from both revisions.

    The top sheet still references it, so kicad-cli plots a blank sub-sheet
    SVG and the page cannot be resolved to a file in either revision.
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
    (project / "sub.kicad_sch").unlink()

    git("add", "-A", cwd=repo)
    git("commit", "-q", "-m", "revision one", cwd=repo)
    rev1 = git("rev-parse", "HEAD", cwd=repo)

    for name in os.listdir(os.path.join(helpers.FIXTURES_DIR, "v2")):
        if name != "sub.kicad_sch":
            shutil.copy(os.path.join(helpers.FIXTURES_DIR, "v2", name), project / name)

    git("add", "-A", cwd=repo)
    git("commit", "-q", "-m", "revision two", cwd=repo)
    rev2 = git("rev-parse", "HEAD", cwd=repo)

    return repo, "project/board.kicad_pcb", rev1, rev2


def test_unresolvable_sheet_page_warns_instead_of_emptying_silently(git_repo_missing_subsheet, tmp_path):
    """A page whose sheet file exists in neither revision shows a warning."""

    repo, board_relpath, rev1, rev2 = git_repo_missing_subsheet
    output_dir = tmp_path / "out"
    port = helpers.free_port()

    with helpers.run_kidiff(repo, board_relpath, rev1, rev2, str(output_dir), port, KICAD_CLI):
        sub_html = read_page(output_dir, "board-sub.html")
        top_html = read_page(output_dir, "board.html")

    # The sub page: a visible warning, and empty (marked) tables.
    assert "Schematic diff unavailable" in sub_html, sub_html[:2000]
    sub_tabs = triptych_tabs(sub_html)
    assert not data_rows(sub_tabs["Wires (=)"]), sub_tabs["Wires (=)"]

    # The top page still resolves and shows its own diff.
    top_rows = data_rows(triptych_tabs(top_html)["Wires"])
    assert any("160 100" in row for row in top_rows), top_rows
