"""Unit tests for the schematic diff logic in kidiff/schematic_diff.py.

These run without KiCad, the webserver, or the kidiff CLI: they call
``parse_schematic_items()`` and ``process_schematic_diff()`` directly on
synthetic and fixture sheet files, so they are fast and run in the default
(non-slow) suite.
"""

import os
import re

import schematic_diff


FIXTURES = os.path.join(os.path.dirname(os.path.realpath(__file__)), "fixtures")

# A synthetic sheet covering every primitive the schematic diff understands,
# in the KiCad 9 file format.
SHEET_V1 = """(kicad_sch
(version 20231120)
(generator "eeschema")
(uuid "11111111-1111-1111-1111-111111111111")
(paper "A4")
(lib_symbols
(symbol "Device:LED" (pin 1 input (at 0 0)))
)
(symbol (lib_id "Device:R") (at 100 50 0) (unit 1) (uuid "22222222-2222-2222-2222-222222222222")
(property "Reference" "R1" (at 98 46 0) (effects (font (size 1.27 1.27))))
(property "Value" "10k" (at 98 53 0) (effects (font (size 1.27 1.27)))))
(symbol (lib_id "Device:C") (at 120 50 0) (unit 1) (uuid "33333333-3333-3333-3333-333333333333")
(property "Reference" "C1" (at 118 46 0) (effects (font (size 1.27 1.27)))))
(wire (pts (xy 100 50) (xy 120 50)) (stroke (width 0) (type default)) (uuid "44444444-4444-4444-4444-444444444444"))
(wire (start 150 50) (end 160 50) (stroke (width 0) (type default)) (uuid "55555555-5555-5555-5555-555555555555"))
(wire (pts (xy 200 50) (xy 210 50)) (stroke (width 0) (type default)) (uuid "47474747-4747-4747-4747-474747474747"))
(label "NET1" (at 150 45 0) (effects (font (size 1.27 1.27)) (justify left)))
(global_label "SIG" (shape input) (at 160 45 0) (effects (font (size 1.27 1.27))) (fields_shape))
(hierarchical_label "BUS" (shape bidir) (at 170 45 0) (effects (font (size 1.27 1.27))))
(text "hello" (at 100 30 0) (effects (font (size 1.27 1.27)) (justify left)))
(junction (at 120 50) (uuid "66666666-6666-6666-6666-666666666666"))
(no_connect (at 180 50) (uuid "77777777-7777-7777-7777-777777777777"))
(circle (center 100 100) (end 110 100) (stroke (width 0.2) (type solid)) (fill (type none)))
(arc (start 120 100) (end 130 100) (angle -90) (stroke (width 0.2) (type solid)))
(rectangle (start 140 100) (end 160 110) (stroke (width 0.2) (type solid)) (fill (type none)))
(polyline (pts (xy 100 120) (xy 110 120) (xy 110 130)) (stroke (width 0.2) (type solid)))
(curve (start 120 120) (ctrl1 125 125) (ctrl2 130 115) (end 135 120) (stroke (width 0.2) (type solid)))
(sheet (at 200 100) (size 20 20) (uuid "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
(property "Sheetname" "sub" (at 200 99.3 0) (effects (font (size 1.27 1.27)) (justify left bottom)))
(property "Sheetfile" "sub.kicad_sch" (at 200 120.7 0) (effects (font (size 1.27 1.27)) (justify left top))))
(sheet_instances
(path "/" (page "1")))
(embedded_fonts no)
)
"""

SHEET_V2 = (
    SHEET_V1
    # R1: only its uuid changed, so it must not appear in the diff.
    .replace("22222222-2222-2222-2222-222222222222", "22222223-2222-2222-2222-222222222222")
    # C1 moved.
    .replace('(symbol (lib_id "Device:C") (at 120 50 0)', '(symbol (lib_id "Device:C") (at 122 50 0)')
    # D1 appears.
    .replace(
        "(wire (pts",
        '(symbol (lib_id "Device:D") (at 200 20 0) (unit 1) (uuid "dddddddd-dddd-dddd-dddd-dddddddddddd")\n'
        '(property "Reference" "D1" (at 198 16 0) (effects (font (size 1.27 1.27)))))\n'
        "(wire (pts",
    )
    # The pts-format wire end moved; the start/end-format wire is removed.
    .replace("(xy 100 50) (xy 120 50)", "(xy 100 50) (xy 125 50)")
    .replace(
        '(wire (start 150 50) (end 160 50) (stroke (width 0) (type default)) (uuid "55555555-5555-5555-5555-555555555555"))\n',
        "",
    )
    # The third wire only changed its uuid, so it must not appear.
    .replace("47474747-4747-4747-4747-474747474747", "47474748-4747-4747-4747-474747474747")
    # Label moved, global label renamed.
    .replace('(label "NET1" (at 150 45 0)', '(label "NET1" (at 150 46 0)')
    .replace('(global_label "SIG" ', '(global_label "SIG2" ')
    # Text changed.
    .replace('(text "hello" ', '(text "hello world" ')
    # Junction removed, no_connect moved.
    .replace('(junction (at 120 50) (uuid "66666666-6666-6666-6666-666666666666"))\n', "")
    .replace("(no_connect (at 180 50)", "(no_connect (at 180 51)")
    # Graphics moved or resized.
    .replace("(end 110 100)", "(end 112 100)")
    .replace("(angle -90)", "(angle -45)")
    .replace("(rectangle (start 140 100)", "(rectangle (start 141 100)")
    .replace("(xy 100 120) (xy 110 120) (xy 110 130)", "(xy 100 120) (xy 110 122) (xy 110 130)")
    .replace("(ctrl1 125 125)", "(ctrl1 124 124)")
    # The sub-sheet reference moved.
    .replace("(sheet (at 200 100)", "(sheet (at 201 100)"))


# A revision directory for the page-to-file mapping tests. The top sheet
# references sub-sheets whose Sheetname can differ from the file name, and
# whose files can be nested or contain hyphenated names.
MINIMAL_SHEET = "(kicad_sch (version 20231120) (lib_symbols) (embedded_fonts no) )\n"

TOP_SHEET = MINIMAL_SHEET.replace(
    "(lib_symbols)",
    "(lib_symbols)"
    '(sheet (at 200 100) (size 20 20) (uuid "b1b1b1b1-b1b1-b1b1-b1b1-b1b1b1b1b1b1")'
    '(property "Sheetname" "My Sub" (at 200 99.3 0) (effects (font (size 1.27 1.27)) (justify left bottom)))'
    '(property "Sheetfile" "subdir/other.kicad_sch" (at 200 120.7 0) (effects (font (size 1.27 1.27)) (justify left top))))'
    '(sheet (at 230 100) (size 20 20) (uuid "b2b2b2b2-b2b2-b2b2-b2b2-b2b2b2b2b2b2")'
    '(property "Sheetname" "a" (at 230 99.3 0) (effects (font (size 1.27 1.27)) (justify left bottom)))'
    '(property "Sheetfile" "a.kicad_sch" (at 230 120.7 0) (effects (font (size 1.27 1.27)) (justify left top))))'
    '(sheet (at 200 130) (size 20 20) (uuid "b3b3b3b3-b3b3-b3b3-b3b3-b3b3b3b3b3b3")'
    '(property "Sheetname" "a-b" (at 200 129.3 0) (effects (font (size 1.27 1.27)) (justify left bottom)))'
    '(property "Sheetfile" "ab.kicad_sch" (at 200 150.7 0) (effects (font (size 1.27 1.27)) (justify left top))))',
)

OTHER_SHEET = MINIMAL_SHEET.replace(
    "(lib_symbols)",
    "(lib_symbols)"
    '(sheet (at 200 100) (size 20 20) (uuid "b4b4b4b4-b4b4-b4b4-b4b4-b4b4b4b4b4b4")'
    '(property "Sheetname" "Deep" (at 200 99.3 0) (effects (font (size 1.27 1.27)) (justify left bottom)))'
    '(property "Sheetfile" "deep.kicad_sch" (at 200 120.7 0) (effects (font (size 1.27 1.27)) (justify left top))))',
)

A_SHEET = MINIMAL_SHEET.replace(
    "(lib_symbols)",
    "(lib_symbols)"
    '(sheet (at 200 100) (size 20 20) (uuid "b5b5b5b5-b5b5-b5b5-b5b5-b5b5b5b5b5b5")'
    '(property "Sheetname" "b" (at 200 99.3 0) (effects (font (size 1.27 1.27)) (justify left bottom)))'
    '(property "Sheetfile" "b.kicad_sch" (at 200 120.7 0) (effects (font (size 1.27 1.27)) (justify left top))))'
    '(sheet (at 230 100) (size 20 20) (uuid "b6b6b6b6-b6b6-b6b6-b6b6-b6b6b6b6b6b6")'
    '(property "Sheetname" "b2" (at 230 99.3 0) (effects (font (size 1.27 1.27)) (justify left bottom)))'
    '(property "Sheetfile" "b2.kicad_sch" (at 230 120.7 0) (effects (font (size 1.27 1.27)) (justify left top))))',
)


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


def diff_for(path1, path2):
    items1 = schematic_diff.parse_schematic_items(path1)
    items2 = schematic_diff.parse_schematic_items(path2)
    return schematic_diff.process_schematic_diff(items1, items2)


def write_sheets(tmp_path):
    v1 = tmp_path / "v1.kicad_sch"
    v2 = tmp_path / "v2.kicad_sch"
    v1.write_text(SHEET_V1)
    v2.write_text(SHEET_V2)
    return str(v1), str(v2)


def make_revision(tmp_path):
    """Build a revision output directory with a three-level sheet tree."""

    rev = tmp_path / "rev"
    (rev / "subdir").mkdir(parents=True)

    (rev / "top.kicad_sch").write_text(TOP_SHEET)
    (rev / "subdir" / "other.kicad_sch").write_text(OTHER_SHEET)
    (rev / "subdir" / "deep.kicad_sch").write_text(MINIMAL_SHEET)
    (rev / "a.kicad_sch").write_text(A_SHEET)
    (rev / "b.kicad_sch").write_text(MINIMAL_SHEET)
    (rev / "b2.kicad_sch").write_text(MINIMAL_SHEET)
    (rev / "ab.kicad_sch").write_text(MINIMAL_SHEET)

    return str(rev)


def test_symbols_tab_shows_moved_and_added_symbols(tmp_path):
    v1, v2 = write_sheets(tmp_path)
    tabs = tab_sections(diff_for(v1, v2))
    rows = data_rows(tabs["Symbols"])

    assert any("Device:C" in row and "122 50" in row for row in rows), rows
    assert any("Device:D" in row for row in rows), rows
    # R1 only changed its uuid, so it must not appear.
    assert not any("Device:R" in row for row in rows), rows
    # Device:LED exists only in lib_symbols, which must be skipped.
    assert not any("LED" in row for row in rows), rows
    # A tab with entries keeps its plain label.
    assert "Symbols (=)" not in tabs, sorted(tabs)


def test_wires_tab_shows_both_wire_formats(tmp_path):
    v1, v2 = write_sheets(tmp_path)
    rows = data_rows(tab_sections(diff_for(v1, v2))["Wires"])

    # The pts-format wire (KiCad 9) moved its end.
    assert any("125 50" in row for row in rows), rows
    assert any("120 50" in row for row in rows), rows
    # The start/end-format wire (KiCad 7/8) was removed.
    assert any("160 50" in row for row in rows), rows
    # A uuid-only change must not count as a change.
    assert not any("210 50" in row for row in rows), rows


def test_labels_tab_shows_moved_and_renamed_labels(tmp_path):
    v1, v2 = write_sheets(tmp_path)
    rows = data_rows(tab_sections(diff_for(v1, v2))["Labels"])

    assert any("<td>NET1</td>" in row and "150 46" in row for row in rows), rows
    assert any("<td>NET1</td>" in row and "150 45" in row for row in rows), rows
    assert any("<td>SIG2</td>" in row for row in rows), rows
    assert any("<td>SIG</td>" in row for row in rows), rows
    # The hierarchical label is unchanged.
    assert not any("BUS" in row for row in rows), rows


def test_text_and_marker_tabs(tmp_path):
    v1, v2 = write_sheets(tmp_path)
    tabs = tab_sections(diff_for(v1, v2))

    text_rows = data_rows(tabs["Text"])
    assert any("<td>hello</td>" in row for row in text_rows), text_rows
    assert any("<td>hello world</td>" in row for row in text_rows), text_rows

    junction_rows = data_rows(tabs["Junctions"])
    assert any("120 50" in row for row in junction_rows), junction_rows

    no_connect_rows = data_rows(tabs["No Connects"])
    assert any("180 50" in row for row in no_connect_rows), no_connect_rows
    assert any("180 51" in row for row in no_connect_rows), no_connect_rows


def test_graphics_tabs(tmp_path):
    v1, v2 = write_sheets(tmp_path)
    tabs = tab_sections(diff_for(v1, v2))

    assert any("112 100" in row for row in data_rows(tabs["Circles"])), tabs["Circles"]
    assert any("-45" in row for row in data_rows(tabs["Arcs"])), tabs["Arcs"]
    assert any("141 100" in row for row in data_rows(tabs["Rectangles"])), tabs["Rectangles"]
    assert any("110 122" in row for row in data_rows(tabs["Polylines"])), tabs["Polylines"]
    assert any("124 124" in row for row in data_rows(tabs["Curves"])), tabs["Curves"]


def test_sheets_tab_shows_moved_sheet_reference(tmp_path):
    v1, v2 = write_sheets(tmp_path)
    rows = data_rows(tab_sections(diff_for(v1, v2))["Sheets"])

    assert any("sub" in row and "200 100" in row for row in rows), rows
    assert any("sub" in row and "201 100" in row for row in rows), rows


def test_identical_sheets_diff_is_empty(tmp_path):
    v1, _ = write_sheets(tmp_path)
    items = schematic_diff.parse_schematic_items(v1)
    html = schematic_diff.process_schematic_diff(items, items)

    tabs = tab_sections(html)
    assert tabs, "no tabs rendered"
    for label, section in tabs.items():
        assert not data_rows(section), (label, section)
        # An empty tab is marked so it does not look like a mistake.
        assert label.endswith(" (=)"), label


def test_schematic_diff_warning_names_the_page_and_escapes_it():
    warning = schematic_diff.schematic_diff_warning("board-sub")
    assert "Schematic diff unavailable" in warning
    assert "'board-sub'" in warning

    escaped = schematic_diff.schematic_diff_warning("<bad>")
    assert "&lt;bad&gt;" in escaped
    assert "'<bad>'" not in escaped


def test_fixture_sheets_show_their_own_changes():
    top_html = diff_for(
        os.path.join(FIXTURES, "system", "v1", "board.kicad_sch"),
        os.path.join(FIXTURES, "system", "v2", "board.kicad_sch"),
    )
    tabs = tab_sections(top_html)

    wire_rows = data_rows(tabs["Wires"])
    assert any("150 100" in row for row in wire_rows), wire_rows
    assert any("160 100" in row for row in wire_rows), wire_rows
    # The sub-sheet reference itself is unchanged between the revisions,
    # so its tab is marked empty.
    assert not data_rows(tabs["Sheets (=)"]), tabs["Sheets (=)"]

    sub_html = diff_for(
        os.path.join(FIXTURES, "system", "v1", "sub.kicad_sch"),
        os.path.join(FIXTURES, "system", "v2", "sub.kicad_sch"),
    )
    wire_rows = data_rows(tab_sections(sub_html)["Wires"])
    assert any("120 100" in row for row in wire_rows), wire_rows
    assert any("125 100" in row for row in wire_rows), wire_rows


def test_schematic_file_for_page_resolves_the_top_sheet(tmp_path):
    rev = make_revision(tmp_path)

    assert schematic_diff.schematic_file_for_page(rev, "top.kicad_sch", "top") == \
        os.path.join(rev, "top.kicad_sch")


def test_schematic_file_for_page_resolves_a_sub_sheet(tmp_path):
    """The SVG name uses the Sheetname, which can differ from the file name."""

    rev = make_revision(tmp_path)

    assert schematic_diff.schematic_file_for_page(rev, "top.kicad_sch", "top-My Sub") == \
        os.path.join(rev, "subdir", "other.kicad_sch")


def test_schematic_file_for_page_resolves_a_nested_sheet(tmp_path):
    rev = make_revision(tmp_path)

    assert schematic_diff.schematic_file_for_page(rev, "top.kicad_sch", "top-My Sub-Deep") == \
        os.path.join(rev, "subdir", "deep.kicad_sch")


def test_schematic_file_for_page_prefers_the_exact_name(tmp_path):
    """A sheet called "a-b" must not be parsed as "a" followed by "b"."""

    rev = make_revision(tmp_path)

    assert schematic_diff.schematic_file_for_page(rev, "top.kicad_sch", "top-a-b") == \
        os.path.join(rev, "ab.kicad_sch")


def test_schematic_file_for_page_walks_hyphenated_names(tmp_path):
    """With no sheet called "a-b2", the walk goes into "a" and finds "b2"."""

    rev = make_revision(tmp_path)

    assert schematic_diff.schematic_file_for_page(rev, "top.kicad_sch", "top-a-b2") == \
        os.path.join(rev, "b2.kicad_sch")


def test_schematic_file_for_page_returns_none_when_unresolvable(tmp_path):
    rev = make_revision(tmp_path)

    assert schematic_diff.schematic_file_for_page(rev, "top.kicad_sch", "top-unknown") is None
    assert schematic_diff.schematic_file_for_page(rev, "top.kicad_sch", "other-x") is None


def test_schematic_file_for_page_returns_none_when_the_file_is_missing(tmp_path):
    rev = make_revision(tmp_path)
    os.remove(os.path.join(rev, "subdir", "other.kicad_sch"))

    assert schematic_diff.schematic_file_for_page(rev, "top.kicad_sch", "top-My Sub") is None
    # The top sheet is still resolved on its own.
    assert schematic_diff.schematic_file_for_page(rev, "top.kicad_sch", "top") == \
        os.path.join(rev, "top.kicad_sch")
