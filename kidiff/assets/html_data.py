# Get HTML Data from HTML files (easier to manage)

import os


script_path = os.path.dirname(os.path.realpath(__file__))

# Main Page

templates = {
    "index_header": script_path + "/index_header.html",
    "index_gallery_item": script_path + "/index_gallery_item.html",
    "index_footer": script_path + "/index_footer.html",
    # Triptych Page(s)
    "triptych_html": script_path + "/triptych.html",
}

# Last (mtime, size) seen per template, so dev mode can skip unchanged files.
template_stamps = {}

index_header = ""
index_gallery_item = ""
index_footer = ""
triptych_html = ""

triptych_footer = '<script src="triptych.js"></script></body></html>'


def read_template(path):
    with open(path, "r") as file:
        return "".join(map(str, file.readlines()))


def reload_templates(force=False):
    """
    Read the HTML templates from disk and rebind the module globals.

    Importing this module calls it once. Dev mode calls it per request; the
    stat check keeps unchanged templates cheap. Returns True when the module
    globals were rebound (i.e. this is the first load or a template changed).
    """

    global index_header, index_gallery_item, index_footer, triptych_html

    changed = force or not template_stamps

    for name, path in templates.items():
        stat = os.stat(path)
        stamp = (stat.st_mtime_ns, stat.st_size)

        if template_stamps.get(name) == stamp:
            continue

        globals()[name] = read_template(path)
        template_stamps[name] = stamp
        changed = True

    return changed


reload_templates()
