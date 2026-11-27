import os
import shutil
import subprocess
import sys

import pytest

import system_helpers as helpers

# Make sibling helper modules (e.g. system_helpers) importable from tests.
tests_dir = os.path.dirname(os.path.realpath(__file__))

if tests_dir not in sys.path:
    sys.path.insert(0, tests_dir)


# Shared marks for the browser/system tests. Import this in a system test module
# and assign it to ``pytestmark``.
SYSTEM_MARKS = [
    pytest.mark.slow,
    pytest.mark.skipif(
        not helpers.REQUIRES_PCB_PLOT or not helpers.REQUIRES_SCH_PLOT,
        reason="KiCad plotting tools (pcbnew / kicad-cli) are not available",
    ),
]


def pytest_addoption(parser):
    parser.addoption(
        "--slow",
        action="store_true",
        default=False,
        help="also run tests marked slow (end-to-end system tests)",
    )


def pytest_collection_modifyitems(config, items):
    if config.getoption("--slow"):
        return

    skip_slow = pytest.mark.skip(reason="slow test, run with --slow")
    for item in items:
        if "slow" in item.keywords:
            item.add_marker(skip_slow)


def git(*args, cwd):
    result = subprocess.run(
        ["git"] + list(args),
        cwd=str(cwd),
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


@pytest.fixture
def git_repo(tmp_path):
    """Two-commit git repo built from the v1/v2 fixtures.

    Returns the working copy path, the board path relative to it, and both
    commit hashes.
    """

    repo = tmp_path / "repo"
    repo.mkdir()

    git("init", "-q", "-b", "main", cwd=repo)
    git("config", "user.email", "test@example.com", cwd=repo)
    git("config", "user.name", "kidiff test", cwd=repo)

    project = repo / "project"
    project.mkdir()

    for name in os.listdir(os.path.join(helpers.FIXTURES_DIR, "v1")):
        shutil.copy(os.path.join(helpers.FIXTURES_DIR, "v1", name), project / name)

    git("add", "-A", cwd=repo)
    git("commit", "-q", "-m", "revision one", cwd=repo)
    rev1 = git("rev-parse", "HEAD", cwd=repo)

    for name in os.listdir(os.path.join(helpers.FIXTURES_DIR, "v2")):
        shutil.copy(os.path.join(helpers.FIXTURES_DIR, "v2", name), project / name)

    git("add", "-A", cwd=repo)
    git("commit", "-q", "-m", "revision two", cwd=repo)
    rev2 = git("rev-parse", "HEAD", cwd=repo)

    return repo, "project/board.kicad_pcb", rev1, rev2
