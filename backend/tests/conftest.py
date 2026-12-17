import os
import sys
import tempfile
from pathlib import Path

# A throwaway SQLite database for the whole test run (set before database.py is imported).
_tmp_db = Path(tempfile.mkdtemp()) / "test.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db.as_posix()}"
os.environ["HISTORY_CACHE_DIR"] = str(_tmp_db.parent / "history")
os.environ["SCHEDULER"] = "0"
os.environ["COMMITTEE_RETRY_S"] = "0"  # no background scheduler in tests
os.environ["INSIGHT_PREWARM"] = "0"  # no background model calls; test_dashboard turns it on with fakes
os.environ.setdefault("JWT_SECRET", "test-secret-not-for-production-0123456789")

import pytest

# Make backend/ importable (agent, tools, schemas) and tests/fakes.py too.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "live: calls the real Claude API and live market APIs (costs a fraction of a cent). "
        "Run with RUN_LIVE_TESTS=1.",
    )


@pytest.fixture(autouse=True)
def _fresh_agent_state():
    """Every test starts with an empty cache and new clients."""
    import agent
    import tools

    tools._cache.clear()
    tools._cooldown_until.clear()
    tools._client = None
    agent._client = None
    yield
    tools._cache.clear()
