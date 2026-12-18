import pytest


@pytest.fixture(autouse=True)
def _isolate_dotenv(monkeypatch, tmp_path):
    """Keep tests hermetic even if a real .env with a key exists in the repo or cwd."""
    monkeypatch.setattr("outrider.fireworks.REPO_ROOT", tmp_path / "no-repo-root")
    monkeypatch.chdir(tmp_path)
