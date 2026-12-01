"""Unit tests for kidiff/file_cmp.py.

These run without KiCad, the webserver, or the kidiff CLI, so they stay fast
and run in the default (non-slow) suite. The helper is kept wx/KiCad-free so
importing it does not pull in wxPython.
"""

import file_cmp


def test_identical_files_are_equal(tmp_path):
    a = tmp_path / "a"
    b = tmp_path / "b"
    a.write_text("same content\n")
    b.write_text("same content\n")

    assert file_cmp.files_equal(str(a), str(b))


def test_files_with_different_contents_are_not_equal(tmp_path):
    a = tmp_path / "a"
    b = tmp_path / "b"
    a.write_text("hello\n")
    b.write_text("world\n")

    assert not file_cmp.files_equal(str(a), str(b))


def test_same_size_and_mtime_but_different_bytes(tmp_path):
    """filecmp.cmp with shallow=False must catch this; ``shallow=True`` would not."""

    a = tmp_path / "a"
    b = tmp_path / "b"
    a.write_text("abcd")
    b.write_text("efgh")

    assert not file_cmp.files_equal(str(a), str(b))


def test_both_files_missing_is_equal(tmp_path):
    """A sheet that does not exist in either revision is, by definition, equal."""

    missing1 = tmp_path / "missing1"
    missing2 = tmp_path / "missing2"

    assert file_cmp.files_equal(str(missing1), str(missing2))


def test_one_file_missing_is_not_equal(tmp_path):
    """A sheet that exists in one revision but not the other is a real diff."""

    present = tmp_path / "present"
    missing = tmp_path / "missing"
    present.write_text("anything")

    assert not file_cmp.files_equal(str(present), str(missing))
    assert not file_cmp.files_equal(str(missing), str(present))


def test_both_paths_missing_is_equal():
    """A sheet that does not resolve in either revision is, by definition, equal."""

    assert file_cmp.files_equal(None, None)


def test_one_path_missing_is_not_equal(tmp_path):
    """A sheet that resolves in only one revision is a real diff."""

    present = tmp_path / "present"
    present.write_text("anything")

    assert not file_cmp.files_equal(str(present), None)
    assert not file_cmp.files_equal(None, str(present))
