from __future__ import annotations

import pytest

import database as db


@pytest.fixture
def data_hak_akses(tmp_path, monkeypatch):
    monkeypatch.setenv("BERKELANA_DB", str(tmp_path / "hak_akses.db"))
    db.init_db(seed=False)
    with db.koneksi() as conn:
        cur = conn.execute(
            "INSERT INTO pengguna (username, password_hash, role) "
            "VALUES ('owner_uji', 'hash-uji', 'pemilik')"
        )
        id_owner = int(cur.lastrowid)
        cur = conn.execute(
            "INSERT INTO pengguna (username, password_hash, role) "
            "VALUES ('pelanggan_uji', 'hash-uji', 'pelanggan')"
        )
        id_pelanggan = int(cur.lastrowid)
    pelanggan = db.tambah_pelanggan.__wrapped__("Pelanggan Uji", "081200000099") if False else None
    yield {"id_owner": id_owner, "id_pelanggan": id_pelanggan}


def test_owner_ditolak_mengubah_rute(data_hak_akses):
    with db.konteks_otorisasi("admin", 1):
        rute = db.tambah_rute("Semarang", "Solo", 75_000)

    sebelum = db.ambil_rute(rute["id_rute"])
    with db.konteks_otorisasi("pemilik", data_hak_akses["id_owner"]):
        with pytest.raises(db.KesalahanBisnis, match="Akses ditolak"):
            db.ubah_rute(rute["id_rute"], "Semarang", "Jepara", 80_000)

    assert db.ambil_rute(rute["id_rute"])["harga_tiket"] == sebelum["harga_tiket"]


def test_owner_ditolak_membatalkan_transaksi(data_hak_akses):
    with db.konteks_otorisasi("admin", 1):
        pelanggan = db.tambah_pelanggan("Pelanggan Uji", "081200000098")
        rute = db.tambah_rute("Semarang", "Solo", 75_000)
        pemesanan = db.buat_pemesanan(
            pelanggan["id_pelanggan"],
            rute["id_rute"],
            __import__("datetime").date.today()
            + __import__("datetime").timedelta(days=1),
            __import__("datetime").time(7, 0),
            [1],
            aktor="admin_uji",
        )

    with db.konteks_otorisasi("pemilik", data_hak_akses["id_owner"]):
        with pytest.raises(db.KesalahanBisnis, match="Akses ditolak"):
            db.batalkan_pemesanan(pemesanan["id_pemesanan"], alasan="Uji penolakan")

    assert db.ambil_pemesanan(pemesanan["id_pemesanan"])["status_pemesanan"] == "aktif"


def test_pelanggan_ditolak_mengubah_master(data_hak_akses):
    before = len(db.daftar_rute())
    with db.konteks_otorisasi("pelanggan", data_hak_akses["id_pelanggan"]):
        with pytest.raises(db.KesalahanBisnis, match="Akses ditolak"):
            db.tambah_rute("Semarang", "Jepara", 70_000)
    assert len(db.daftar_rute()) == before
