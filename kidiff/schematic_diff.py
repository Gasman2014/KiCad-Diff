"""Parse .kicad_sch files and render the per-sheet diff tables.

Used by kidiff.py to build the tabbed tables at the bottom of schematic
triptych pages.
"""

import html
import os

import sexpr

from diff_tabs import render_diff_tabs


SCHEMATIC_DIFF_TABS = [
    ("Symbols", ("Library ID", "Position", "Unit", "Timestamp")),
    ("Text", ("Text", "Position")),
    ("Labels", ("Type", "Text", "Shape", "Position")),
    ("Wires", ("Start", "End", "Timestamp")),
    ("Arcs", ("Start", "End", "Angle", "Width")),
    ("Circles", ("Centre", "End", "Width")),
    ("Polylines", ("Points", "Width")),
    ("Curves", ("Start", "Control 1", "Control 2", "End", "Width")),
    ("Rectangles", ("Start", "End", "Width")),
    ("Junctions", ("Position",)),
    ("No Connects", ("Position",)),
    ("Sheets", ("Name", "Position", "Size")),
]

# Placed primitives at the top level of a .kicad_sch file. lib_symbols is
# deliberately not here: its (symbol ...) entries are library definitions,
# not placed instances.
SCHEMATIC_ITEM_HEADS = {
    "symbol", "wire", "label", "global_label", "hierarchical_label", "text",
    "junction", "no_connect", "circle", "arc", "rectangle", "polyline",
    "curve", "sheet",
}

SCHEMATIC_LABEL_TYPES = {
    "label": "Local",
    "global_label": "Global",
    "hierarchical_label": "Hierarchical",
}


def _wire_endpoints(node):
    """Return (start, end) for a wire, in either file format.

    KiCad 7/8 wires use (start ...) (end ...); KiCad 9+ uses
    (pts (xy ...) (xy ...)).
    """

    start = sexpr.child(node, "start")
    end = sexpr.child(node, "end")
    if start is not None and end is not None:
        return sexpr.point_values(start), sexpr.point_values(end)

    pts = sexpr.child(node, "pts")
    points = [part for part in pts[1:] if isinstance(part, list)] if pts is not None else []

    if len(points) >= 2:
        return sexpr.point_values(points[0]), sexpr.point_values(points[-1])

    return "", ""


def _sheet_property(node, name):
    prop = sexpr.named_child(node, "property", name)
    return sexpr.atom(prop, 1) if prop is not None else ""


def _schematic_item(node):
    """Return (tab, fields, key) for a placed schematic primitive, or None."""

    if not node or not isinstance(node[0], str):
        return None

    head = node[0]

    if head == "symbol":
        lib_id_node = sexpr.child(node, "lib_id")
        lib_id = sexpr.atom(lib_id_node, 0) if lib_id_node is not None else ""
        unit_node = sexpr.child(node, "unit")
        unit = sexpr.atom(unit_node, 0) if unit_node is not None else ""
        position = sexpr.values(node, "at", 2)
        stamp = sexpr.values(node, "uuid")
        fields = (lib_id, position, unit, stamp)

        # Ignore the uuid when deciding whether a symbol changed.
        return ("Symbols", fields, fields[:3])

    if head == "wire":
        start, end = _wire_endpoints(node)
        fields = (start, end, sexpr.values(node, "uuid"))
        return ("Wires", fields, fields[:2])

    if head in SCHEMATIC_LABEL_TYPES:
        shape_node = sexpr.child(node, "shape")
        shape = sexpr.atom(shape_node, 0) if shape_node is not None else ""
        fields = (SCHEMATIC_LABEL_TYPES[head], sexpr.atom(node, 0), shape,
                  sexpr.values(node, "at", 2))
        return ("Labels", fields, (head,) + fields[1:])

    if head == "text":
        fields = (sexpr.atom(node, 0), sexpr.values(node, "at", 2))
        return ("Text", fields, fields)

    if head in ("junction", "no_connect"):
        fields = (sexpr.values(node, "at", 2),)
        tab = "Junctions" if head == "junction" else "No Connects"
        return (tab, fields, fields)

    if head == "circle":
        fields = (
            sexpr.values(node, "center", 2),
            sexpr.values(node, "end", 2),
            sexpr.width(node),
        )
        return ("Circles", fields, fields)

    if head == "arc":
        fields = (
            sexpr.values(node, "start", 2),
            sexpr.values(node, "end", 2),
            sexpr.values(node, "angle"),
            sexpr.width(node),
        )
        return ("Arcs", fields, fields)

    if head == "rectangle":
        fields = (
            sexpr.values(node, "start", 2),
            sexpr.values(node, "end", 2),
            sexpr.width(node),
        )
        return ("Rectangles", fields, fields)

    if head == "polyline":
        pts = sexpr.child(node, "pts")
        points = [part for part in pts[1:] if isinstance(part, list)] if pts is not None else []
        points_str = ", ".join(sexpr.point_values(part) for part in points)
        fields = (points_str, sexpr.width(node))
        return ("Polylines", fields, fields)

    if head == "curve":
        fields = (
            sexpr.values(node, "start", 2),
            sexpr.values(node, "ctrl1", 2),
            sexpr.values(node, "ctrl2", 2),
            sexpr.values(node, "end", 2),
            sexpr.width(node),
        )
        return ("Curves", fields, fields)

    if head == "sheet":
        name = _sheet_property(node, "Sheetname") or _sheet_property(node, "Sheetfile")
        if name.endswith(".kicad_sch"):
            name = name[: -len(".kicad_sch")]
        fields = (name, sexpr.values(node, "at", 2), sexpr.values(node, "size", 2))
        return ("Sheets", fields, fields)

    return None


def _schematic_root(sch_path):
    with open(sch_path, encoding="utf-8", errors="replace") as handle:
        text = handle.read()

    root = sexpr.parse(sexpr.tokenize(text))
    return root[0] if root else []


def parse_schematic_items(sch_path):
    """Return schematic items for a .kicad_sch file.

    items is a list of (tab, layers, fields, key) tuples in the same shape
    parse_board_items() returns (the layer list is empty for schematics),
    for every placed primitive that can appear in a schematic diff table.
    Only direct children of the sheet are collected, so the lib_symbols
    definitions and the sheet_instances metadata are skipped.
    """

    sheet = _schematic_root(sch_path)
    items = []

    for node in sheet[1:]:
        if isinstance(node, list) and node and node[0] in SCHEMATIC_ITEM_HEADS:
            found = _schematic_item(node)
            if found is not None:
                items.append((found[0], [], found[1], found[2]))

    return items


def parse_schematic_sheets(sch_path):
    """Return [(sheetname, sheetfile)] for each (sheet ...) in a .kicad_sch file.

    The sheetfile is the path to the sub-sheet file, relative to this file's
    directory, as written in the Sheetfile property.
    """

    sheet = _schematic_root(sch_path)
    sheets = []

    for node in sheet[1:]:
        if not (isinstance(node, list) and node and node[0] == "sheet"):
            continue

        sheets.append((
            _sheet_property(node, "Sheetname"),
            _sheet_property(node, "Sheetfile"),
        ))

    return sheets


def schematic_file_for_page(rev_dir, page_filename, svg_page_stem):
    """Map a schematic triptych page to the .kicad_sch file that drew it.

    We use kicad-cli to create the SVG's so have to subsequently match them
    to their sheet by the filename. They are currently named according to the
    sheet names, from the top sheet down to that sheet, joined by '-' (eg.
    "board-sub", "top-My Sub-Deep").
    
    rev_dir is one revision's output directory, page_filename the top-level
    sheet file name, and svg_page_stem is the plotted SVG's file name without
    the extension. Returns None when the page is not a sheet of this project
    or the file is not present in rev_dir.
    """

    top_path = os.path.join(rev_dir, page_filename)
    top_stem = os.path.splitext(page_filename)[0]

    if svg_page_stem == top_stem:
        return top_path if os.path.isfile(top_path) else None

    if not svg_page_stem.startswith(top_stem + "-"):
        return None

    remaining = svg_page_stem[len(top_stem) + 1:]
    current = top_path

    while remaining:
        if not os.path.isfile(current):
            return None

        sheets = parse_schematic_sheets(current)

        # Prefer an exact name match; otherwise the longest name that starts
        # the remaining path, so a sheet called "a" does not shadow one
        # called "a-b".
        sheet_file = None
        for name, file_name in sheets:
            if name and remaining == name:
                sheet_file = file_name
                remaining = ""
                break

        if sheet_file is None:
            best_name, best_file = None, None
            for name, file_name in sheets:
                if (
                    name
                    and remaining.startswith(name + "-")
                    and (best_name is None or len(name) > len(best_name))
                ):
                    best_name, best_file = name, file_name

            if best_file is None:
                return None

            sheet_file = best_file
            remaining = remaining[len(best_name) + 1:]

        current = os.path.normpath(os.path.join(os.path.dirname(current), sheet_file))

    return current if os.path.isfile(current) else None


def process_schematic_diff(items1, items2):
    """Render the tabbed diff tables for one schematic triptych page.

    items1/items2 come from parse_schematic_items() for the two revisions of
    the sheet that drew the page.
    """

    return render_diff_tabs(SCHEMATIC_DIFF_TABS, items1, items2, lambda item: True)


def schematic_diff_warning(page_stem):
    """A visible note for a schematic page whose sheet file could not be resolved.

    Rendered above the (empty) diff tables so an unresolvable page does not
    look like 'nothing changed'.
    """

    return (
        "<div style='margin:8px;padding:8px;border:1px solid #b00;background:#3a1010;"
        "color:#f2d7d7;'>"
        "Schematic diff unavailable: no .kicad_sch file could be resolved for page "
        "'{stem}' in either revision, so the tables below are empty. Check the "
        "top sheet's Sheetname/Sheetfile references.".format(stem=html.escape(page_stem))
        + "</div>"
    )
