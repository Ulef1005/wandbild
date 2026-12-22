import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))


@pytest.fixture
def home(tmp_path, monkeypatch):
    """An empty data folder with a fresh database."""
    monkeypatch.setenv("APP_STATE", str(tmp_path))
    from wandbild import db, library
    db.migrate()
    library.seed_tags()
    return tmp_path
