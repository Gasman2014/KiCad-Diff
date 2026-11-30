"""Parse .kicad_pcb files and render the per-layer diff tables.

Used by kidiff.py to build the tabbed tables at the bottom of board
triptych pages.
"""

import sexpr

from diff_tabs import render_diff_tabs


DIFF_TABS = [
    ("Modules", ("Component", "Reference", "Position", "Timestamp")),
    ("Text", ("Text", "Position")),
    ("Vias", ("Coordinate", "Size", "Drill", "Layers", "Net")),
    ("FP Text", ("Reference", "Coordinate")),
    ("Pads", ("Number", "Type", "Shape", "Coordinate", "Size", "Layers", "Ratio")),
    ("Graphics", ("Start", "End", "Width", "Net")),
    ("Arcs", ("Start", "End", "Angle", "Width")),
    ("Segments", ("Start", "End", "Width", "Net", "Timestamp")),
    ("Circles", ("Centre", "End", "Width")),
]

DIFF_ITEM_HEADS = {
    "footprint", "module", "pad", "property", "fp_text", "gr_text", "via",
    "gr_line", "gr_arc", "fp_arc", "arc", "gr_circle", "fp_circle", "segment",
}


def _layers(node):
    layer = sexpr.child(node, "layer")
    if layer is not None:
        name = sexpr.atom(layer, 0)
        return [name] if name else []

    layers = sexpr.child(node, "layers")
    if layers is not None:
        return sexpr.atoms(layers)

    return []


def _layer_matches(layers, canonical):
    if not canonical:
        return False

    suffix = canonical[canonical.find("."):] if "." in canonical else ""

    for layer in layers:
        if layer == canonical:
            return True
        if layer.startswith("*") and suffix and layer[1:] == suffix:
            return True

    return False


def _board_item(node):
    """Return (tab, layers, fields, key) for a board primitive, or None."""

    if not node or not isinstance(node[0], str):
        return None

    head = node[0]
    layers = _layers(node)

    if head in ("footprint", "module"):
        reference = ""
        prop = sexpr.named_child(node, "property", "Reference")
        if prop is not None:
            reference = sexpr.atom(prop, 1)
        if not reference:
            fp_text = sexpr.named_child(node, "fp_text", "reference")
            if fp_text is not None:
                reference = sexpr.atom(fp_text, 1)

        stamp = (
            sexpr.values(node, "uuid")
            or sexpr.values(node, "tstamp")
            or sexpr.values(node, "tedit")
        )
        position = sexpr.values(node, "at", 2)
        fields = (sexpr.atom(node, 0), reference, position, stamp)

        # Ignore the uuid when deciding whether a footprint changed.
        return ("Modules", layers, fields, fields[:3])

    if head == "pad":
        fields = (
            sexpr.atom(node, 0),
            sexpr.atom(node, 1),
            sexpr.atom(node, 2),
            sexpr.values(node, "at", 2),
            sexpr.values(node, "size"),
            sexpr.values(node, "layers"),
            sexpr.values(node, "roundrect_rratio"),
        )
        return ("Pads", layers, fields, fields)

    if head == "property":
        name = sexpr.atom(node, 0)
        if name not in ("Reference", "Value"):
            return None
        fields = (sexpr.atom(node, 1), sexpr.values(node, "at", 2))
        return ("FP Text", layers, fields, fields)

    if head == "fp_text":
        fields = (sexpr.atom(node, 1), sexpr.values(node, "at", 2))
        return ("FP Text", layers, fields, fields)

    if head == "gr_text":
        fields = (sexpr.atom(node, 0), sexpr.values(node, "at", 2))
        return ("Text", layers, fields, fields)

    if head == "via":
        fields = (
            sexpr.values(node, "at", 2),
            sexpr.values(node, "size"),
            sexpr.values(node, "drill"),
            sexpr.values(node, "layers"),
            sexpr.values(node, "net"),
        )
        return ("Vias", layers, fields, fields)

    if head == "gr_line":
        fields = (
            sexpr.values(node, "start", 2),
            sexpr.values(node, "end", 2),
            sexpr.width(node),
            sexpr.values(node, "net"),
        )
        return ("Graphics", layers, fields, fields)

    if head in ("gr_arc", "fp_arc", "arc"):
        fields = (
            sexpr.values(node, "start", 2),
            sexpr.values(node, "end", 2),
            sexpr.values(node, "angle"),
            sexpr.width(node),
        )
        return ("Arcs", layers, fields, fields)

    if head == "segment":
        fields = (
            sexpr.values(node, "start", 2),
            sexpr.values(node, "end", 2),
            sexpr.values(node, "width"),
            sexpr.values(node, "net"),
            sexpr.values(node, "uuid") or sexpr.values(node, "tstamp"),
        )
        # The uuid is displayed but not compared.
        return ("Segments", layers, fields, fields[:4])

    if head in ("gr_circle", "fp_circle"):
        fields = (
            sexpr.values(node, "center", 2),
            sexpr.values(node, "end", 2),
            sexpr.width(node),
        )
        return ("Circles", layers, fields, fields)

    return None


def _collect_items(node, items):
    head = node[0] if node and isinstance(node[0], str) else ""

    found = _board_item(node)
    if found is not None:
        items.append(found)

    # Footprints contain pads and text items; other primitives do not.
    if head in ("footprint", "module") or head not in DIFF_ITEM_HEADS:
        for part in node[1:]:
            if isinstance(part, list):
                _collect_items(part, items)


def parse_board_items(board_path):
    """Return (items, layer_names) for a .kicad_pcb file.

    items is a list of (tab, [layers], fields, key) tuples for every primitive
    that can appear in a triptych diff table. layer_names maps the numeric
    layer ID to the canonical name used inside the board file.
    """

    with open(board_path, encoding="utf-8", errors="replace") as handle:
        text = handle.read()

    root = sexpr.parse(sexpr.tokenize(text))
    board = root[0] if root else []
    items = []
    layer_names = {}

    for node in board[1:]:
        if not isinstance(node, list):
            continue

        if node and node[0] == "layers":
            for entry in node[1:]:
                if isinstance(entry, list) and len(entry) >= 2:
                    try:
                        layer_names[int(entry[0])] = entry[1]
                    except (ValueError, TypeError):
                        pass

        _collect_items(node, items)

    return items, layer_names


def process_diff(items1, items2, canonical_layer):
    """Render the tabbed per-layer diff tables for one PCB layer triptych page.

    items1/items2 come from parse_board_items() for the two revisions.
    canonical_layer is the board-file layer name (e.g. "F.Cu"); only items on
    that layer appear in the tables.
    """

    return render_diff_tabs(
        DIFF_TABS, items1, items2,
        lambda item: _layer_matches(item[1], canonical_layer),
    )
