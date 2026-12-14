from __future__ import annotations

from datetime import date

import pytest

import database as db
import laporan


@pytest.fixture
def database_laporan(tmp_path, monkeypatch):
    monkeypatch.setenv("BERKELANA_DB", str(tmp_path / "laporan.db"))
    db.init_db(seed=False)
    yield


def test_laporan_periode_kosong(database_laporan):
    df = laporan.buat_laporan(date(2000, 1, 1), date(2000, 1, 31))
    assert df.empty


def test_laporan_menolak_rentang_terbalik(database_laporan):
    with pytest.raises(db.KesalahanBisnis, match="lebih besar"):
        laporan.buat_laporan(date(2026, 12, 31), date(2026, 12, 1))
