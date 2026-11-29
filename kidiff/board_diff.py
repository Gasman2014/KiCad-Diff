"""Parse .kicad_pcb files and render the per-layer diff tables.

This module is importable without KiCad or wx, so the board-diff logic
can be unit tested directly. kidiff.py uses it to build the tabbed tables
at the bottom of each triptych page.
"""

import html

from difflib import SequenceMatcher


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


def _sexpr_tokens(text):
    """Split an s-expression file into parenthesis and atom tokens."""

    tokens = []
    i, n = 0, len(text)

    while i < n:
        ch = text[i]

        if ch.isspace():
            i += 1
        elif ch in "()":
            tokens.append(ch)
            i += 1
        elif ch == '"':
            i += 1
            buf = []
            while i < n:
                if text[i] == "\\":
                    buf.append(text[i + 1] if i + 1 < n else "")
                    i += 2
                elif text[i] == '"':
                    i += 1
                    break
                else:
                    buf.append(text[i])
                    i += 1
            tokens.append("".join(buf))
        else:
            j = i
            while j < n and not text[j].isspace() and text[j] not in "()":
                j += 1
            tokens.append(text[i:j])
            i = j

    return tokens


def _sexpr_parse(tokens):
    """Build a nested list tree from tokens. Each node is [head, child, ...]."""

    root = []
    stack = []
    current = root

    for token in tokens:
        if token == "(":
            node = []
            current.append(node)
            stack.append(current)
            current = node
        elif token == ")":
            if stack:
                current = stack.pop()
        else:
            current.append(token)

    return root


def _sexpr_atoms(node):
    return [part for part in node[1:] if not isinstance(part, list)]


def _sexpr_atom(node, index):
    parts = _sexpr_atoms(node)
    return parts[index] if index < len(parts) else ""


def _sexpr_child(node, head):
    for part in node[1:]:
        if isinstance(part, list) and part and part[0] == head:
            return part
    return None


def _sexpr_named_child(node, head, name):
    for part in node[1:]:
        if (
            isinstance(part, list)
            and part
            and part[0] == head
            and _sexpr_atom(part, 0) == name
        ):
            return part
    return None


def _sexpr_find(node, head):
    for part in node[1:]:
        if isinstance(part, list):
            if part and part[0] == head:
                return part
            found = _sexpr_find(part, head)
            if found is not None:
                return found
    return None


def _sexpr_values(node, head, limit=None):
    child = _sexpr_child(node, head)
    if child is None:
        return ""
    parts = _sexpr_atoms(child)
    if limit is not None:
        parts = parts[:limit]
    return " ".join(parts)


def _sexpr_width(node):
    width = _sexpr_find(node, "width")
    return _sexpr_atom(width, 0) if width is not None else ""


def _sexpr_layers(node):
    layer = _sexpr_child(node, "layer")
    if layer is not None:
        name = _sexpr_atom(layer, 0)
        return [name] if name else []

    layers = _sexpr_child(node, "layers")
    if layers is not None:
        return _sexpr_atoms(layers)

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
    layers = _sexpr_layers(node)

    if head in ("footprint", "module"):
        reference = ""
        prop = _sexpr_named_child(node, "property", "Reference")
        if prop is not None:
            reference = _sexpr_atom(prop, 1)
        if not reference:
            fp_text = _sexpr_named_child(node, "fp_text", "reference")
            if fp_text is not None:
                reference = _sexpr_atom(fp_text, 1)

        stamp = (
            _sexpr_values(node, "uuid")
            or _sexpr_values(node, "tstamp")
            or _sexpr_values(node, "tedit")
        )
        position = _sexpr_values(node, "at", 2)
        fields = (_sexpr_atom(node, 0), reference, position, stamp)

        # Ignore the uuid when deciding whether a footprint changed.
        return ("Modules", layers, fields, fields[:3])

    if head == "pad":
        fields = (
            _sexpr_atom(node, 0),
            _sexpr_atom(node, 1),
            _sexpr_atom(node, 2),
            _sexpr_values(node, "at", 2),
            _sexpr_values(node, "size"),
            _sexpr_values(node, "layers"),
            _sexpr_values(node, "roundrect_rratio"),
        )
        return ("Pads", layers, fields, fields)

    if head == "property":
        name = _sexpr_atom(node, 0)
        if name not in ("Reference", "Value"):
            return None
        fields = (_sexpr_atom(node, 1), _sexpr_values(node, "at", 2))
        return ("FP Text", layers, fields, fields)

    if head == "fp_text":
        fields = (_sexpr_atom(node, 1), _sexpr_values(node, "at", 2))
        return ("FP Text", layers, fields, fields)

    if head == "gr_text":
        fields = (_sexpr_atom(node, 0), _sexpr_values(node, "at", 2))
        return ("Text", layers, fields, fields)

    if head == "via":
        fields = (
            _sexpr_values(node, "at", 2),
            _sexpr_values(node, "size"),
            _sexpr_values(node, "drill"),
            _sexpr_values(node, "layers"),
            _sexpr_values(node, "net"),
        )
        return ("Vias", layers, fields, fields)

    if head == "gr_line":
        fields = (
            _sexpr_values(node, "start", 2),
            _sexpr_values(node, "end", 2),
            _sexpr_width(node),
            _sexpr_values(node, "net"),
        )
        return ("Graphics", layers, fields, fields)

    if head in ("gr_arc", "fp_arc", "arc"):
        fields = (
            _sexpr_values(node, "start", 2),
            _sexpr_values(node, "end", 2),
            _sexpr_values(node, "angle"),
            _sexpr_width(node),
        )
        return ("Arcs", layers, fields, fields)

    if head == "segment":
        fields = (
            _sexpr_values(node, "start", 2),
            _sexpr_values(node, "end", 2),
            _sexpr_values(node, "width"),
            _sexpr_values(node, "net"),
            _sexpr_values(node, "uuid") or _sexpr_values(node, "tstamp"),
        )
        # The uuid is displayed but not compared.
        return ("Segments", layers, fields, fields[:4])

    if head in ("gr_circle", "fp_circle"):
        fields = (
            _sexpr_values(node, "center", 2),
            _sexpr_values(node, "end", 2),
            _sexpr_width(node),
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

    root = _sexpr_parse(_sexpr_tokens(text))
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
    """Render the tabbed per-layer diff tables for one triptych page.

    items1/items2 come from parse_board_items() for the two revisions.
    canonical_layer is the board-file layer name (e.g. "F.Cu"), or None for
    schematic pages, which have no board primitives.
    """

    tsl = """
        <div class='responsive'>
            <div class = 'tbl'>
                <table style="border: 2px solid #555; width: 100%; height: 2px;">
    """

    tsr = """
        <div class='responsive'>
            <div class = 'tbr'>
                <table style="border: 2px solid #555; width: 100%; height: 2px;">
    """

    top1 = """
        <input name='tabbed' id='tabbed{tabn}' type='radio' {checked}/>
        <section>
            <h1>
                <label for='tabbed{tabn}'>{label}</label>
            </h1>
            <div>
                {content}
            </div>
        </section>
    """

    clearfix = """
        <div class='clearfix'></div>
        <div style='padding:6px;'></div>
    """

    checked = "checked='checked'"
    final = ""

    for tabn, (label, headers) in enumerate(DIFF_TABS):
        matched1 = [
            item for item in items1
            if item[0] == label and _layer_matches(item[1], canonical_layer)
        ]
        matched2 = [
            item for item in items2
            if item[0] == label and _layer_matches(item[1], canonical_layer)
        ]

        keys1 = [item[3] for item in matched1]
        keys2 = [item[3] for item in matched2]
        fields1 = [item[2] for item in matched1]
        fields2 = [item[2] for item in matched2]

        header = "<tr>" + "".join(
            "<th>{}</th>".format(html.escape(name)) for name in headers
        ) + "</tr>\n"
        tbL = header
        tbR = header

        for tag, i1, i2, j1, j2 in SequenceMatcher(None, keys1, keys2).get_opcodes():
            if tag in ("delete", "replace"):
                for fields in fields1[i1:i2]:
                    tbL += "<tr>" + "".join(
                        "<td>{}</td>".format(html.escape(str(value))) for value in fields
                    ) + "</tr>\n"
            if tag in ("insert", "replace"):
                for fields in fields2[j1:j2]:
                    tbR += "<tr>" + "".join(
                        "<td>{}</td>".format(html.escape(str(value))) for value in fields
                    ) + "</tr>\n"

        combined = (
            tsl + tbL + "</table></div></div>\n"
            + tsr + tbR + "</table></div></div>\n"
        )
        final += top1.format(tabn=tabn, content=combined, label=label, checked=checked)
        checked = ""

    return "<div class = 'tabbed'>" + final + "</div>" + clearfix
