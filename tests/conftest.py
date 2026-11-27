import os
import sys

import pytest

# Make sibling helper modules (e.g. system_helpers) importable from tests.
tests_dir = os.path.dirname(os.path.realpath(__file__))

if tests_dir not in sys.path:
    sys.path.insert(0, tests_dir)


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
