"""A minimal s-expression reader for KiCad files.

KiCad's .kicad_pcb and .kicad_sch files are plain s-expressions. This module
splits them into tokens, builds a nested list tree, and offers small
accessors. Each node is [head, child, ...] where children are either atoms
(str) or nested lists.
"""


def tokenize(text):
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


def parse(tokens):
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


def atoms(node):
    return [part for part in node[1:] if not isinstance(part, list)]


def atom(node, index):
    parts = atoms(node)
    return parts[index] if index < len(parts) else ""


def child(node, head):
    for part in node[1:]:
        if isinstance(part, list) and part and part[0] == head:
            return part
    return None


def named_child(node, head, name):
    for part in node[1:]:
        if (
            isinstance(part, list)
            and part
            and part[0] == head
            and atom(part, 0) == name
        ):
            return part
    return None


def find(node, head):
    for part in node[1:]:
        if isinstance(part, list):
            if part and part[0] == head:
                return part
            found = find(part, head)
            if found is not None:
                return found
    return None


def values(node, head, limit=None):
    """The atoms of the first (head ...) child of node, space-joined."""

    child_node = child(node, head)
    if child_node is None:
        return ""
    parts = atoms(child_node)
    if limit is not None:
        parts = parts[:limit]
    return " ".join(parts)


def width(node):
    width_node = find(node, "width")
    return atom(width_node, 0) if width_node is not None else ""


def point_values(node):
    """Return 'x y' for an (xy x y) or (start x y) / (end x y) point node."""

    return " ".join(atoms(node))
