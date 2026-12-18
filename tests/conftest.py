import os
import tempfile

import pytest

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_PATH"] = os.path.join(_tmp, "test.db")
os.environ["FLIGHT_PROVIDERS"] = "mock"
os.environ["SEED_DEFAULT_SEARCH"] = "false"
os.environ["ENABLE_INTERNAL_SCHEDULER"] = "false"
for k in ("SERPAPI_API_KEY", "DUFFEL_ACCESS_TOKEN", "AMADEUS_CLIENT_ID", "KIWI_TEQUILA_API_KEY"):
    os.environ[k] = ""

from app import db  # noqa: E402
from app.config import get_settings  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    get_settings.cache_clear()
    path = get_settings().database_path
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(str(path) + suffix):
            os.remove(str(path) + suffix)
    db.init_db()
    yield
