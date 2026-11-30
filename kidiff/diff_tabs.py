"""Render the tabbed diff tables shown at the bottom of a triptych page.

Shared by board_diff and schematic_diff. The tab structure, the item lists,
and which items appear on a page are all decided by the caller.
"""

import html

from difflib import SequenceMatcher


def render_diff_tabs(tabs, items1, items2, match):
    """Render the tabbed diff tables for one triptych page.

    tabs is the (label, headers) list to render. items are (tab, layers,
    fields, key) tuples for the two revisions; the key is what is compared
    and the fields are what is displayed.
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

    for tabn, (label, headers) in enumerate(tabs):
        matched1 = [
            item for item in items1
            if item[0] == label and match(item)
        ]
        matched2 = [
            item for item in items2
            if item[0] == label and match(item)
        ]

        keys1 = [item[3] for item in matched1]
        keys2 = [item[3] for item in matched2]
        fields1 = [item[2] for item in matched1]
        fields2 = [item[2] for item in matched2]

        # A tab with no changed entries (equal keys produce no rows) is
        # marked so an empty table does not look like a mistake.
        display_label = label if keys1 != keys2 else label + " (=)"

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
        final += top1.format(tabn=tabn, content=combined, label=display_label, checked=checked)
        checked = ""

    return "<div class = 'tabbed'>" + final + "</div>" + clearfix
