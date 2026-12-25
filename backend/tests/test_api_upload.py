"""PUT /imports/{name} streams to disk and stops at the size limit
(platform-review-v4 follow-up). No database."""

from fastapi.testclient import TestClient

from app.api import setup
from app.config import get_settings
from app.main import app


def _client(monkeypatch, tmp_path):
    monkeypatch.delenv("JERON_API_TOKEN", raising=False)
    monkeypatch.setenv("JERON_IMPORTS_DIR", str(tmp_path))
    get_settings.cache_clear()
    return TestClient(app)


def test_an_upload_over_the_limit_is_refused_and_leaves_nothing(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    monkeypatch.setattr(setup, "MAX_UPLOAD", 10)
    try:
        big = client.put("/imports/big.csv", content=b"x" * 11)
        assert big.status_code == 413 and "over" in big.json()["detail"]
        assert list(tmp_path.iterdir()) == []
        ok = client.put("/imports/small.csv", content=b"a,b\n1,2\n")
        assert ok.status_code == 200 and ok.json()["saved"] == "small.csv"
        assert (tmp_path / "small.csv").read_bytes() == b"a,b\n1,2\n"
        assert not [p for p in tmp_path.iterdir() if p.name.startswith(".upload-")]
        assert client.put("/imports/empty.csv", content=b"").status_code == 422
        assert not (tmp_path / "empty.csv").exists()
    finally:
        get_settings.cache_clear()
