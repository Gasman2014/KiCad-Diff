"""Unit tests for the board-diff logic in kidiff/board_diff.py.

These run without KiCad, the webserver, or the kidiff CLI: they call
``parse_board_items()`` and ``process_diff()`` directly on the fixture board
files, so they are fast and run in the default (non-slow) suite.
"""

import os
import re

import board_diff


FIXTURES = os.path.join(os.path.dirname(os.path.realpath(__file__)), "fixtures")


def board(path):
    return os.path.join(FIXTURES, path)


def tab_sections(html):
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


def diff_for(layer, rev1="stats/v1", rev2="stats/v2"):
    items1, _ = board_diff.parse_board_items(board(rev1 + "/board.kicad_pcb"))
    items2, _ = board_diff.parse_board_items(board(rev2 + "/board.kicad_pcb"))
    return board_diff.process_diff(items1, items2, layer)


def test_parse_board_items_returns_layer_map():
    _, layers = board_diff.parse_board_items(board("system/v1/board.kicad_pcb"))
    assert layers[0] == "F.Cu"
    assert layers[5] == "F.SilkS"
    assert layers[25] == "Edge.Cuts"


def test_parse_board_items_collects_primitives():
    items, _ = board_diff.parse_board_items(board("system/v1/board.kicad_pcb"))

    # The system fixture has a single gr_line on F.Cu.
    graphics = [item for item in items if item[0] == "Graphics"]
    assert len(graphics) == 1
    assert graphics[0][1] == ["F.Cu"]
    assert graphics[0][2][:2] == ("10 10", "40 10")


def test_fcu_graphics_tab_shows_changed_line():
    html = diff_for("F.Cu", "system/v1", "system/v2")
    rows = data_rows(tab_sections(html)["Graphics"])
    assert rows, "the Graphics tab is empty"
    # The changed gr_line goes from end 40 10 (rev 1) to end 45 10 (rev 2).
    assert any("45" in row or "40" in row for row in rows)


def test_circles_tab_matches_the_canonical_layer_name():
    # The plotted layer is "F.Silkscreen" but the board file says "F.SilkS".
    # The canonical name from the layer map is what must be matched.
    html = diff_for("F.SilkS", "system/v1", "system/v2")
    rows = data_rows(tab_sections(html)["Circles"])
    assert any("25 20" in row for row in rows), rows


def test_modules_tab_shows_only_changed_footprints():
    html = diff_for("F.Cu")
    rows = data_rows(tab_sections(html)["Modules"])
    assert any("R2" in row for row in rows), rows
    assert any("R3" in row for row in rows), rows
    # R1 is unchanged (only its uuid changed), so it must not appear.
    assert not any("R1" in row for row in rows), rows


def test_vias_and_segments_tabs():
    html = diff_for("F.Cu")

    via_rows = data_rows(tab_sections(html)["Vias"])
    assert any("45 25" in row for row in via_rows), via_rows

    segment_rows = data_rows(tab_sections(html)["Segments"])
    assert any("10 14" in row for row in segment_rows), segment_rows
    assert any("10 16" in row for row in segment_rows), segment_rows
    # Unchanged segments (uuid-only change) must not appear.
    assert not any("10 12" in row for row in segment_rows), segment_rows


def test_fp_text_tab_on_silkscreen():
    html = diff_for("F.SilkS")
    rows = data_rows(tab_sections(html)["FP Text"])
    assert any("R2" in row for row in rows), rows


def test_schematic_page_has_empty_tabs():
    html = diff_for(None)
    for label, section in tab_sections(html).items():
        assert not data_rows(section), (label, section)
        # An empty tab is marked so it does not look like a mistake.
        assert label.endswith(" (=)"), label
