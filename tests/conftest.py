"""Stops the run with one clear message when the tests are started outside Hermes's test environment."""

import pytest


def pytest_configure(config):
    """Exit early, before 20+ import errors, if hermes-agent cannot be imported."""
    try:
        import hermes_cli  # noqa: F401  (the tests load Izmir through Hermes's plugin loader)
    except ImportError:
        pytest.exit("These tests run inside Hermes. Run them with: tests/run.sh "
                    "(see docs/chapters/testing.md)", returncode=4)


@pytest.fixture(autouse=True)
def izmir_is_stopped_after_each_test():
    """Fail a test that leaves Izmir's listener running, after stopping it so later tests start clean."""
    yield
    import asyncio
    import sys
    holder = sys.modules.get("_izmir_hub")  # server.HUB_MODULE: where the running listener is published
    hub = getattr(holder, "hub", None)
    if hub is None:
        return
    try:
        asyncio.run(hub.stop())
    except Exception:  # its event loop is gone; dropping the reference still frees the port
        pass
    holder.hub = None
    pytest.fail("Izmir was still listening after the test: every connect() needs a disconnect()")
