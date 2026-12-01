"""Unit tests for the git adapter's schematic file discovery.

These exercise ``_get_sch_files`` against a real throwaway repository, the
same way ``tests/test_svn.py`` does for the svn adapter.
"""

import shutil
import subprocess

import pytest

from scms.git import scm


pytestmark = pytest.mark.skipif(
    shutil.which("git") is None,
    reason="git is not installed",
)


def run_git(*args, cwd):
    subprocess.run(["git"] + list(args), cwd=str(cwd), check=True, capture_output=True, text=True)


def git_head(cwd):
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=str(cwd), check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def git_project(tmp_path):
    """A git repo with a nested KiCad project and a schematic outside it."""

    repo = tmp_path / "repo"
    repo.mkdir()
    run_git("init", "-q", "-b", "main", cwd=repo)
    run_git("config", "user.email", "test@example.com", cwd=repo)
    run_git("config", "user.name", "kidiff test", cwd=repo)

    project = repo / "project"
    (project / "sub").mkdir(parents=True)
    (project / "top.kicad_sch").write_text("top schematic")
    (project / "sub" / "nested.kicad_sch").write_text("nested schematic")
    (project / "notes.txt").write_text("not a schematic")
    (repo / "outside.kicad_sch").write_text("outside the project")

    run_git("add", "-A", cwd=repo)
    run_git("commit", "-q", "-m", "first revision", cwd=repo)
    rev1 = git_head(repo)

    (repo / "stray.kicad_sch").write_text("added later")
    run_git("add", "-A", cwd=repo)
    run_git("commit", "-q", "-m", "second revision", cwd=repo)
    rev2 = git_head(repo)

    return repo, rev1, rev2


def test_get_sch_files_with_revision(git_project):
    """_get_sch_files should find every .kicad_sch file under the project."""

    repo, rev1, rev2 = git_project

    assert scm._get_sch_files(str(repo), "project", rev1) == [
        "sub/nested.kicad_sch",
        "top.kicad_sch",
    ]
    assert scm._get_sch_files(str(repo), "project", rev2) == [
        "sub/nested.kicad_sch",
        "top.kicad_sch",
    ]
    # A file outside the project directory is excluded.
    assert "outside.kicad_sch" not in scm._get_sch_files(str(repo), "project", rev2)

    # When the project is the repository root, everything is included.
    assert scm._get_sch_files(str(repo), ".", rev2) == [
        "outside.kicad_sch",
        "project/sub/nested.kicad_sch",
        "project/top.kicad_sch",
        "stray.kicad_sch",
    ]


def test_get_sch_files_local(git_project):
    """Without a revision, the working copy is scanned."""

    repo, _rev1, _rev2 = git_project

    assert scm._get_sch_files(str(repo), "project") == [
        "sub/nested.kicad_sch",
        "top.kicad_sch",
    ]


def test_get_pages_local_copies_all_sheets(git_project, tmp_path):
    """Local mode copies every working-copy sheet, preserving subdirectories."""

    import settings

    repo, _rev1, _rev2 = git_project
    out = tmp_path / "out"
    out.mkdir()
    settings.output_dir = str(out)

    page = "top.kicad_sch"
    scm.get_pages(str(repo / "project" / page), str(repo), "project", page, page, page)

    assert (out / "local" / "top.kicad_sch").is_file()
    assert (out / "local" / "sub" / "nested.kicad_sch").is_file()
    # A sheet outside the project directory is not copied.
    assert not (out / "local" / "outside.kicad_sch").exists()
