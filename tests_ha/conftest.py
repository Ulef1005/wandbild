import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))


@pytest.fixture(autouse=True)
def with_wandbild(enable_custom_integrations):
    """Home Assistant loads the integration from custom_components/ in this repository."""
