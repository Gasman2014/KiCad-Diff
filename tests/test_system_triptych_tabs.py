"""System test for the per-layer diff tables at the bottom of a triptych page.

The board-diff logic itself is covered by the fast unit tests in
``tests/test_board_diff.py``. This test only checks the end-to-end wiring: that
``kidiff`` actually renders the tables into a generated triptych page. The
fixture revisions change an ``F.Cu`` ``gr_line`` end coordinate from 40 to 45,
so the F.Cu triptych page must show that change in its Graphics tab.

Runs ``kidiff`` against the fixture revisions. Skipped without KiCad.

See ``tests/conftest.py`` for the shared ``git_repo`` fixture and marks.
"""

import glob
import os
import re

import pytest

import system_helpers as helpers
from conftest import SYSTEM_MARKS


KICAD_CLI = helpers.find_kicad_cli()

pytestmark = SYSTEM_MARKS


def triptych_tabs(html):
    """Map each tab label to the HTML of its section, in page order."""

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


def test_fcu_triptych_shows_the_changed_line(git_repo, tmp_path):
    """The generated F.Cu page's Graphics tab shows the changed gr_line."""

    repo, board_relpath, rev1, rev2 = git_repo
    output_dir = tmp_path / "out"
    port = helpers.free_port()

    with helpers.run_kidiff(repo, board_relpath, rev1, rev2, str(output_dir), port, KICAD_CLI):
        pages = glob.glob(
            os.path.join(str(output_dir), "web", "triptych", "*-00-F_Cu.html")
        )
        assert pages, "no F.Cu triptych page generated"

        with open(pages[0], encoding="utf-8") as handle:
            html = handle.read()

    tabs = triptych_tabs(html)
    assert "Graphics" in tabs, sorted(tabs)

    graphics_rows = data_rows(tabs["Graphics"])
    assert graphics_rows, "the Graphics tab is empty:\n{}".format(tabs["Graphics"])

    # The changed gr_line goes from end 40 10 (rev 1) to end 45 10 (rev 2).
    assert any("45" in row or "40" in row for row in graphics_rows), graphics_rows
