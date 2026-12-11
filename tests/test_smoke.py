"""Placeholder so the test setup works from day one. Real tests start with the matching engine (phase 1)."""
import importlib

import pytest

PACKAGES = ["src.exchange", "src.market", "src.agents", "src.envs", "src.analysis"]


@pytest.mark.parametrize("name", PACKAGES)
def test_package_imports(name):
    assert importlib.import_module(name)
