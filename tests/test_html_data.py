import assets.html_data as html_data

def write_template(path, text):
    with open(path, "w") as file:
        file.write(text)


def test_reload_templates_rebinds_on_change(tmp_path):
    header_path = tmp_path / "index_header.html"
    write_template(header_path, "<p>first</p>")

    original = html_data.templates["index_header"]
    html_data.templates["index_header"] = str(header_path)
    html_data.template_stamps.pop("index_header", None)

    try:
        assert html_data.reload_templates() is True
        assert html_data.index_header == "<p>first</p>"

        # Nothing changed: no re-read, no rebound globals.
        assert html_data.reload_templates() is False

        write_template(header_path, "<p>second</p>")
        assert html_data.reload_templates() is True
        assert html_data.index_header == "<p>second</p>"
    finally:
        html_data.templates["index_header"] = original
        html_data.reload_templates(force=True)
