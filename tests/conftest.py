"""Stops the run with one clear message when the tests are started outside Hermes's test environment."""

import pytest


def pytest_configure(config):
    """Exit early, before 20+ import errors, if hermes-agent cannot be imported."""
    try:
        import hermes_cli  # noqa: F401  (the tests load Izmir through Hermes's plugin loader)
    except ImportError:
        pytest.exit("These tests run inside Hermes. Run them with: tests/run.sh "
                    "(see docs/chapters/testing.md)", returncode=4)
