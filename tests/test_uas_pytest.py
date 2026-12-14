from __future__ import annotations

from datetime import date, time, timedelta

import pytest

import database as db
from tampilan.dashboard import (
    _baris_csv_dashboard,
    _keterangan_perbandingan,
    _metrik_kondisi,
    _metrik_periode,
    _perubahan,
)


@pytest.fixture
def data_uji(tmp_path, monkeypatch):
    monkeypatch.setenv("BERKELANA_DB", str(tmp_path / "uas_test.db"))
    db.init_db(seed=False)
    with db.koneksi() as conn:
        cursor = conn.execute(
            "INSERT INTO pengguna (username, password_hash, role) "
            "VALUES ('admin_uji', 'hash-uji', 'admin')"
        )
        id_admin = int(cursor.lastrowid)

    with db.konteks_otorisasi("admin", id_admin):
        pelanggan = db.tambah_pelanggan("Pelanggan Uji", "081200000001")
        rute = db.tambah_rute("Semarang", "Solo", 75_000)
        yield {
            "pelanggan": pelanggan,
            "rute": rute,
            "id_admin": id_admin,
        }


def _pesan(data_uji, kursi: list[str]):
    tanggal = date.today() + timedelta(days=5)
    id_kursi = [
        next(
            kursi_data["id_kursi"]
            for kursi_data in db.daftar_kursi()
            if kursi_data["nomor_kursi"] == nomor
        )
        for nomor in kursi
    ]
    return db.buat_pemesanan(
        data_uji["pelanggan"]["id_pelanggan"],
        data_uji["rute"]["id_rute"],
        tanggal,
        time(7, 0),
        id_kursi,
        aktor="admin_uji",
    )


def test_owner_ditolak_mengubah_rute_dan_data_tetap(data_uji):
    rute_sebelum = db.ambil_rute(data_uji["rute"]["id_rute"])

    with db.konteks_otorisasi("pemilik", 99):
        with pytest.raises(db.KesalahanBisnis, match="Akses ditolak"):
            db.ubah_rute(data_uji["rute"]["id_rute"], "Semarang", "Yogyakarta", 90_000)

    assert db.ambil_rute(data_uji["rute"]["id_rute"]) == rute_sebelum


def test_owner_ditolak_membatalkan_transaksi(data_uji):
    pemesanan = _pesan(data_uji, ["K1"])

    with db.konteks_otorisasi("pemilik", 99):
        with pytest.raises(db.KesalahanBisnis, match="Akses ditolak"):
            db.batalkan_pemesanan(pemesanan["id_pemesanan"], alasan="Uji penolakan")

    assert db.ambil_pemesanan(pemesanan["id_pemesanan"])["status_pemesanan"] == "aktif"


def test_pelanggan_ditolak_menambah_data_master(data_uji):
    jumlah_rute = len(db.daftar_rute())

    with db.konteks_otorisasi("pelanggan", 25):
        with pytest.raises(db.KesalahanBisnis, match="Akses ditolak"):
            db.tambah_rute("Semarang", "Jepara", 70_000)

    assert len(db.daftar_rute()) == jumlah_rute


def test_rekap_periode_mengabaikan_transaksi_batal(data_uji):
    aktif = _pesan(data_uji, ["K1", "K2"])
    batal = _pesan(data_uji, ["K3"])
    db.batalkan_pemesanan(batal["id_pemesanan"], alasan="Simulasi pembatalan")

    hari_ini = date.today()
    rekap = db.ringkasan_periode(hari_ini, hari_ini)

    assert rekap["jumlah_transaksi"] == 1
    assert rekap["jumlah_tiket"] == 2
    assert rekap["pendapatan"] == 150_000
    assert rekap["rute"][0]["jumlah_tiket"] == 2
    assert db.ambil_pemesanan(aktif["id_pemesanan"])["status_pemesanan"] == "aktif"


def test_rekap_periode_kosong_mengembalikan_nol(data_uji):
    tanggal_kosong = date(2000, 1, 1)

    rekap = db.ringkasan_periode(tanggal_kosong, tanggal_kosong)

    assert rekap["jumlah_transaksi"] == 0
    assert rekap["jumlah_tiket"] == 0
    assert rekap["pendapatan"] == 0
    assert rekap["rute"] == []


def test_prioritas_mencakup_jadwal_tanpa_pemesanan(data_uji):
    prioritas = db.prioritas_keberangkatan(hari=7, limit=1)

    assert len(prioritas) == 1
    assert prioritas[0]["tiket_terjual"] == 0
    assert prioritas[0]["kursi_kosong"] == 8
    assert prioritas[0]["jumlah_transaksi"] == 0


def test_pembanding_nol_tidak_mengarang_persentase():
    assert _perubahan(5, 0) == "Pembanding periode sebelumnya nol"


def test_pembanding_nonzero_menghitung_persentase():
    assert _perubahan(15, 10) == "+50.0% dibanding periode sebelumnya"


def test_kartu_periode_menampilkan_nilai_dan_tanggal_pembanding():
    teks = _keterangan_perbandingan(
        {
            "nilai": 2,
            "pembanding": 1,
            "satuan": "transaksi",
        },
        date(2026, 12, 7),
        date(2026, 12, 9),
    )

    assert teks == (
        "+100.0% dibanding periode sebelumnya · Sebelumnya: 1 transaksi "
        "(07/12/2026–09/12/2026)"
    )


def test_kartu_periode_menjelaskan_pembanding_nol():
    teks = _keterangan_perbandingan(
        {"nilai": 2, "pembanding": 0, "satuan": "Rp"},
        date(2026, 12, 7),
        date(2026, 12, 9),
    )

    assert teks == (
        "Pembanding nol; persentase tidak dihitung · Sebelumnya: Rp0 "
        "(07/12/2026–09/12/2026)"
    )


def test_csv_dashboard_menggunakan_nilai_kpi_dan_rekap_yang_sama(data_uji):
    _pesan(data_uji, ["K1", "K2"])
    batal = _pesan(data_uji, ["K3"])
    db.batalkan_pemesanan(batal["id_pemesanan"], alasan="Simulasi pembatalan")

    tanggal_awal = tanggal_akhir = date.today()
    pembanding_awal = pembanding_akhir = date(2000, 1, 1)
    periode = db.ringkasan_periode(tanggal_awal, tanggal_akhir)
    pembanding = db.ringkasan_periode(pembanding_awal, pembanding_akhir)
    ringkasan = db.ringkasan_dashboard()
    metrik_periode = _metrik_periode(periode, pembanding)
    metrik_kondisi = _metrik_kondisi(ringkasan)
    prioritas = db.prioritas_keberangkatan()

    rows = _baris_csv_dashboard(
        tanggal_awal,
        tanggal_akhir,
        pembanding_awal,
        pembanding_akhir,
        metrik_periode,
        metrik_kondisi,
        periode["rute"],
        prioritas,
    )

    row_pendapatan = next(
        row
        for row in rows
        if row["Jenis"] == "Periode" and row["Metrik"] == "Pendapatan aktif"
    )
    row_perubahan = next(
        row
        for row in rows
        if row["Jenis"] == "Perubahan" and row["Metrik"] == "Pendapatan aktif"
    )
    row_kondisi = next(
        row
        for row in rows
        if row["Jenis"] == "Kondisi saat ini"
        and row["Metrik"] == "Pendapatan aktif"
    )
    row_rute = next(
        row for row in rows if row["Jenis"] == "Rute periode"
    )
    row_prioritas = next(
        row
        for row in rows
        if row["Jenis"] == "Prioritas saat ini"
        and row["Metrik"].endswith("— Kursi kosong")
    )

    assert row_pendapatan["Nilai"] == metrik_periode[2]["nilai"] == 150_000
    assert row_perubahan["Nilai"] == "Pembanding periode sebelumnya nol"
    assert row_kondisi["Nilai"] == ringkasan["total_pendapatan"] == 150_000
    assert row_rute["Nilai"] == periode["rute"][0]["jumlah_transaksi"]
    assert row_prioritas["Nilai"] == prioritas[0]["kursi_kosong"]
