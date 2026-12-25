"""What every test needs."""

import pytest

from unitedstats.core import cache, http


@pytest.fixture(autouse=True)
def nothing_kept():
    """No test finds the files or the paused sites of another, whatever the order."""
    yield
    cache.clear()
    http._hosts.clear()
