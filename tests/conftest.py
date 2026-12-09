import sys
import pytest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def isolate_workspace_discovery(tmp_path, monkeypatch):
    """Never allow a test to discover or select the operator's real workspaces."""
    monkeypatch.setenv("MEDILACRA_WORKSPACES_HOME", str(tmp_path / "isolated-workspaces"))
