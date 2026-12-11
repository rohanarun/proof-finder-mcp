from __future__ import annotations

from pathlib import Path
import pytest


@pytest.fixture(autouse=True)
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db = tmp_path / "test_proof_finder.db"
    monkeypatch.setenv("PROOF_FINDER_DB_PATH", str(db))
    monkeypatch.setenv("PROOF_FINDER_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("PROOF_FINDER_BLIND", raising=False)
    return db
