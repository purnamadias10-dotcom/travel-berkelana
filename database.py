"""
Lapisan database & aturan bisnis Sistem Administrasi Travel Berkelana.

Seluruh akses SQLite dipusatkan di modul ini. Antarmuka Streamlit hanya
memanggil fungsi-fungsi publik di bawah dan tidak menulis SQL secara langsung.
"""

from __future__ import annotations

import os
import re
import sqlite3
from contextvars import ContextVar
from contextlib import contextmanager
from functools import wraps
from calendar import monthrange
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence, TypeVar

BASE_DIR = Path(__file__).resolve().parent
NAMA_FILE_DATABASE = "berkelana.db"

# Tiga jam keberangkatan tetap untuk setiap rute.
JAM_KEBERANGKATAN: tuple[time, ...] = (time(7, 0), time(12, 0), time(17, 0))


# ---------------------------------------------------------------------------
# Koneksi
# ---------------------------------------------------------------------------


class KesalahanBisnis(Exception):
    """Kesalahan yang berasal dari aturan bisnis dan aman ditampilkan ke pengguna."""


_KONTEKS_AKTOR: ContextVar[tuple[str, int | None] | None] = ContextVar(
    "berkelana_aktor", default=None
)
_F = TypeVar("_F", bound=Callable[..., Any])


@contextmanager
def konteks_otorisasi(role: str, id_user: int | None):
    """Pasang identitas sesi untuk pemeriksaan izin di lapisan database."""
    token = _KONTEKS_AKTOR.set((role, id_user))
    try:
        yield
    finally:
        _KONTEKS_AKTOR.reset(token)


def _wajib_role(*role_diizinkan: str) -> tuple[str, int | None]:
    aktor = _KONTEKS_AKTOR.get()
    if aktor is None or aktor[0] not in role_diizinkan:
        raise KesalahanBisnis("Akses ditolak: role tidak diizinkan melakukan tindakan ini.")
    return aktor


def _wajib_pelanggan_sesi(id_user: int | None) -> None:
    aktor = _wajib_role("pelanggan")
    if id_user is None or aktor[1] != id_user:
        raise KesalahanBisnis("Akses ditolak: sesi Pelanggan tidak valid.")


def _wajib_pengguna_sesi(id_user: int) -> None:
    aktor = _KONTEKS_AKTOR.get()
    if aktor is None or aktor[1] != id_user:
        raise KesalahanBisnis("Akses ditolak: hanya pemilik akun yang dapat melakukan tindakan ini.")


def _perlu_role(*role_diizinkan: str) -> Callable[[_F], _F]:
    def dekorator(fungsi: _F) -> _F:
        @wraps(fungsi)
        def terbungkus(*args: Any, **kwargs: Any) -> Any:
            _wajib_role(*role_diizinkan)
            return fungsi(*args, **kwargs)

        return terbungkus  # type: ignore[return-value]

    return dekorator


def lokasi_database() -> Path:
    """Lokasi file database. Dapat diubah lewat env BERKELANA_DB (untuk pengujian)."""
    return Path(os.environ.get("BERKELANA_DB", str(BASE_DIR / NAMA_FILE_DATABASE)))


@contextmanager
def koneksi():
    """Membuka koneksi SQLite dengan foreign key aktif dan transaksi otomatis."""
    path = lokasi_database()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


# ---------------------------------------------------------------------------
# Skema
# ---------------------------------------------------------------------------


SKEMA = """
CREATE TABLE IF NOT EXISTS pelanggan (
    id_pelanggan     INTEGER PRIMARY KEY AUTOINCREMENT,
    kode_pelanggan   TEXT NOT NULL UNIQUE,
    nama_pelanggan   TEXT NOT NULL COLLATE NOCASE
                     CHECK (length(trim(nama_pelanggan)) > 0),
    nomor_telepon    TEXT NOT NULL COLLATE NOCASE
                     CHECK (length(trim(nomor_telepon)) > 0),
    dibuat_pada      TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE (nama_pelanggan, nomor_telepon)
);

CREATE TABLE IF NOT EXISTS rute (
    id_rute          INTEGER PRIMARY KEY AUTOINCREMENT,
    kode_rute        TEXT NOT NULL UNIQUE,
    kota_asal        TEXT NOT NULL COLLATE NOCASE
                     CHECK (length(trim(kota_asal)) > 0),
    kota_tujuan      TEXT NOT NULL COLLATE NOCASE
                     CHECK (length(trim(kota_tujuan)) > 0),
    harga_tiket      INTEGER NOT NULL CHECK (harga_tiket > 0),
    aktif            INTEGER NOT NULL DEFAULT 1 CHECK (aktif IN (0, 1)),
    dibuat_pada      TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    CHECK (lower(trim(kota_asal)) <> lower(trim(kota_tujuan)))
);

CREATE TABLE IF NOT EXISTS jadwal (
    id_jadwal            INTEGER PRIMARY KEY AUTOINCREMENT,
    id_rute              INTEGER NOT NULL
                         REFERENCES rute (id_rute)
                         ON UPDATE CASCADE ON DELETE CASCADE,
    kode_jadwal          TEXT NOT NULL UNIQUE,
    jam_keberangkatan    TEXT NOT NULL
                         CHECK (jam_keberangkatan GLOB
                                '[0-9][0-9]:[0-9][0-9]'),
    urut_keberangkatan   INTEGER NOT NULL
                         CHECK (urut_keberangkatan BETWEEN 1 AND 3),
    aktif                INTEGER NOT NULL DEFAULT 1 CHECK (aktif IN (0, 1)),
    dibuat_pada          TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE (id_rute, jam_keberangkatan),
    UNIQUE (id_rute, urut_keberangkatan)
);

CREATE TABLE IF NOT EXISTS kursi (
    id_kursi         INTEGER PRIMARY KEY AUTOINCREMENT,
    nomor_kursi      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    status_aktif     INTEGER NOT NULL DEFAULT 1 CHECK (status_aktif IN (0, 1)),
    dibuat_pada      TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS pemesanan (
    id_pemesanan           INTEGER PRIMARY KEY AUTOINCREMENT,
    kode_pemesanan         TEXT NOT NULL UNIQUE,
    id_pelanggan           INTEGER NOT NULL
                           REFERENCES pelanggan (id_pelanggan)
                           ON UPDATE CASCADE ON DELETE RESTRICT,
    id_rute                INTEGER NOT NULL
                           REFERENCES rute (id_rute)
                           ON UPDATE CASCADE ON DELETE RESTRICT,
    tanggal_keberangkatan  TEXT NOT NULL
                           CHECK (tanggal_keberangkatan GLOB
                                  '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    jam_keberangkatan      TEXT NOT NULL
                           CHECK (jam_keberangkatan GLOB
                                  '[0-9][0-9]:[0-9][0-9]'),
    jumlah_pesan_tiket     INTEGER NOT NULL CHECK (jumlah_pesan_tiket > 0),
    harga_saat_pemesanan   INTEGER NOT NULL CHECK (harga_saat_pemesanan > 0),
    total_harga            INTEGER NOT NULL CHECK (total_harga > 0),
    status_pemesanan       TEXT NOT NULL DEFAULT 'aktif'
                           CHECK (status_pemesanan IN ('aktif', 'batal')),
    dibuat_oleh            TEXT,
    dibatalkan_oleh        TEXT,
    dibatalkan_pada        TEXT,
    alasan_pembatalan      TEXT,
    dibuat_pada            TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    CHECK (total_harga = jumlah_pesan_tiket * harga_saat_pemesanan)
);

CREATE TABLE IF NOT EXISTS detail_pemesanan (
    id_detail_pemesanan  INTEGER PRIMARY KEY AUTOINCREMENT,
    id_pemesanan         INTEGER NOT NULL
                         REFERENCES pemesanan (id_pemesanan)
                         ON UPDATE CASCADE ON DELETE CASCADE,
    id_kursi             INTEGER NOT NULL
                         REFERENCES kursi (id_kursi)
                         ON UPDATE CASCADE ON DELETE RESTRICT,
    harga_satuan         INTEGER NOT NULL CHECK (harga_satuan > 0),
    UNIQUE (id_pemesanan, id_kursi)
);

CREATE TABLE IF NOT EXISTS counter (
    nama   TEXT PRIMARY KEY,
    nilai  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS log_aktivitas (
    id_log      INTEGER PRIMARY KEY AUTOINCREMENT,
    waktu       TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    aksi        TEXT NOT NULL,
    entitas     TEXT NOT NULL,
    referensi   TEXT,
    aktor       TEXT,
    keterangan  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pengguna (
    id_user        INTEGER PRIMARY KEY AUTOINCREMENT,
    username       TEXT NOT NULL COLLATE NOCASE UNIQUE
                   CHECK (length(trim(username)) > 0),
    password_hash  TEXT NOT NULL CHECK (length(password_hash) > 0),
    role           TEXT NOT NULL DEFAULT 'admin'
                   CHECK (role IN ('admin', 'pemilik', 'pelanggan')),
    aktif          INTEGER NOT NULL DEFAULT 1 CHECK (aktif IN (0, 1)),
    disetujui      INTEGER NOT NULL DEFAULT 1 CHECK (disetujui IN (0, 1)),
    id_pelanggan   INTEGER REFERENCES pelanggan (id_pelanggan)
                   ON UPDATE CASCADE ON DELETE SET NULL,
    nama_pendaftaran TEXT,
    telepon_pendaftaran TEXT,
    dibuat_pada    TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    login_terakhir TEXT
);

CREATE INDEX IF NOT EXISTS idx_pelanggan_nama
    ON pelanggan (nama_pelanggan);
CREATE INDEX IF NOT EXISTS idx_pelanggan_telepon
    ON pelanggan (nomor_telepon);
CREATE INDEX IF NOT EXISTS idx_rute_status
    ON rute (aktif);
CREATE INDEX IF NOT EXISTS idx_jadwal_rute
    ON jadwal (id_rute, urut_keberangkatan);
CREATE INDEX IF NOT EXISTS idx_pemesanan_pelanggan
    ON pemesanan (id_pelanggan);
CREATE INDEX IF NOT EXISTS idx_pemesanan_rute
    ON pemesanan (id_rute);
CREATE INDEX IF NOT EXISTS idx_pemesanan_jadwal
    ON pemesanan (id_rute, tanggal_keberangkatan, jam_keberangkatan);
CREATE INDEX IF NOT EXISTS idx_detail_pemesanan
    ON detail_pemesanan (id_pemesanan);
CREATE INDEX IF NOT EXISTS idx_detail_kursi
    ON detail_pemesanan (id_kursi);
CREATE INDEX IF NOT EXISTS idx_log_waktu
    ON log_aktivitas (waktu);

-- Pengaman terakhir di level database: satu kursi hanya boleh muncul satu kali
-- pada kombinasi rute + tanggal + jam yang sama.
DROP TRIGGER IF EXISTS trg_cegah_kursi_ganda;
CREATE TRIGGER IF NOT EXISTS trg_cegah_kursi_ganda
BEFORE INSERT ON detail_pemesanan
FOR EACH ROW
BEGIN
    SELECT RAISE(ABORT, 'Kursi sudah dipesan pada rute, tanggal, dan jam yang sama.')
    WHERE EXISTS (
        SELECT 1
        FROM detail_pemesanan dp
        JOIN pemesanan lama ON lama.id_pemesanan = dp.id_pemesanan
        JOIN pemesanan baru ON baru.id_pemesanan = NEW.id_pemesanan
        WHERE dp.id_kursi = NEW.id_kursi
          AND lama.id_rute = baru.id_rute
          AND lama.tanggal_keberangkatan = baru.tanggal_keberangkatan
          AND lama.jam_keberangkatan = baru.jam_keberangkatan
          AND lama.status_pemesanan = 'aktif'
          AND baru.status_pemesanan = 'aktif'
          AND dp.id_pemesanan <> NEW.id_pemesanan
    );
END;
"""


# ---------------------------------------------------------------------------
# Inisialisasi & util internal
# ---------------------------------------------------------------------------


def _catat_log(
    conn: sqlite3.Connection,
    aksi: str,
    entitas: str,
    referensi: str | None,
    keterangan: str,
    aktor: str | None = None,
) -> None:
    conn.execute(
        "INSERT INTO log_aktivitas (aksi, entitas, referensi, aktor, keterangan) "
        "VALUES (?, ?, ?, ?, ?)",
        (aksi, entitas, referensi, aktor, keterangan),
    )


def _pastikan_counter(conn: sqlite3.Connection) -> None:
    defaults = {"pelanggan": 0, "pemesanan": 0}
    for nama, nilai in defaults.items():
        conn.execute(
            "INSERT OR IGNORE INTO counter (nama, nilai) VALUES (?, ?)",
            (nama, nilai),
        )


def _sinkron_counter(conn: sqlite3.Connection) -> None:
    """Menyelaraskan counter agar kode tidak bentrok dengan data lama."""
    pasangan = [
        ("pelanggan", "pelanggan", "kode_pelanggan", "P"),
        ("pemesanan", "pemesanan", "kode_pemesanan", "PSN"),
    ]
    for nama_counter, tabel, kolom, prefix in pasangan:
        row = conn.execute(
            f"SELECT MAX(CAST(SUBSTR({kolom}, ?) AS INTEGER)) AS maks FROM {tabel}",
            (len(prefix) + 1,),
        ).fetchone()
        maks = int(row["maks"] or 0)
        conn.execute(
            "INSERT INTO counter (nama, nilai) VALUES (?, ?) "
            "ON CONFLICT(nama) DO UPDATE SET nilai = MAX(nilai, excluded.nilai)",
            (nama_counter, maks),
        )


def _kode_berikutnya(
    conn: sqlite3.Connection, nama_counter: str, prefix: str, lebar: int = 3
) -> str:
    row = conn.execute(
        "SELECT nilai FROM counter WHERE nama = ?", (nama_counter,)
    ).fetchone()
    nilai = (int(row["nilai"]) if row else 0) + 1
    conn.execute(
        "INSERT INTO counter (nama, nilai) VALUES (?, ?) "
        "ON CONFLICT(nama) DO UPDATE SET nilai = excluded.nilai",
        (nama_counter, nilai),
    )
    return f"{prefix}{nilai:0{lebar}d}"


def _bersihkan_teks(nilai: str) -> str:
    return " ".join(str(nilai or "").split())


def _normalisasi_prefix_kode(nilai: str) -> str:
    return _bersihkan_teks(nilai).upper()


def _huruf_kota(nama: str) -> str:
    huruf = re.sub(r"[^A-Za-z]", "", _bersihkan_teks(nama)).upper()
    return huruf or "X"


def _kandidat_prefix(asal: str, tujuan: str) -> list[str]:
    """Kandidat kode rute: inisial asal + inisial tujuan, lalu variasi bila bentrok."""
    a = _huruf_kota(asal)
    t = _huruf_kota(tujuan)
    kandidat = [a[0] + t[0], a[0] + t[:2], a[:2] + t[0], a[:2] + t[:2]]
    hasil: list[str] = []
    for kode in kandidat:
        if kode and kode not in hasil:
            hasil.append(kode)
    return hasil


def _prefix_rute_unik(
    conn: sqlite3.Connection,
    asal: str,
    tujuan: str,
    exclude_id: int | None = None,
) -> str:
    """Mencari prefix kode rute yang belum dipakai rute/jadwal lain."""
    for dasar in _kandidat_prefix(asal, tujuan):
        query = "SELECT 1 FROM rute WHERE kode_rute = ?"
        params: list[Any] = [dasar]
        if exclude_id is not None:
            query += " AND id_rute <> ?"
            params.append(exclude_id)
        if conn.execute(query, params).fetchone():
            continue
        if conn.execute(
            "SELECT 1 FROM jadwal WHERE SUBSTR(kode_jadwal, 1, ?) = ?",
            (len(dasar), dasar),
        ).fetchone():
            continue
        return dasar

    dasar = _kandidat_prefix(asal, tujuan)[0]
    urutan = 2
    while True:
        kandidat = f"{dasar}{urutan}"
        if not conn.execute(
            "SELECT 1 FROM rute WHERE kode_rute = ?", (kandidat,)
        ).fetchone() and not conn.execute(
            "SELECT 1 FROM jadwal WHERE SUBSTR(kode_jadwal, 1, ?) = ?",
            (len(kandidat), kandidat),
        ).fetchone():
            return kandidat
        urutan += 1


def _buat_jadwal_internal(
    conn: sqlite3.Connection,
    id_rute: int,
    prefix: str,
    aktif: bool = True,
) -> list[dict[str, Any]]:
    """Membuat tiga jadwal tetap (07.00, 12.00, 17.00) dengan kode bisnis."""
    prefix = _normalisasi_prefix_kode(prefix)
    hasil: list[dict[str, Any]] = []
    for urut, jam in enumerate(JAM_KEBERANGKATAN, start=1):
        kode = f"{prefix}{urut:03d}"
        cur = conn.execute(
            "INSERT INTO jadwal (id_rute, kode_jadwal, jam_keberangkatan, "
            "urut_keberangkatan, aktif) VALUES (?, ?, ?, ?, ?)",
            (id_rute, kode, jam.strftime("%H:%M"), urut, 1 if aktif else 0),
        )
        hasil.append(
            dict(
                conn.execute(
                    "SELECT * FROM jadwal WHERE id_jadwal = ?", (cur.lastrowid,)
                ).fetchone()
            )
        )
    return hasil


def _pastikan_jadwal(conn: sqlite3.Connection) -> None:
    """Melengkapi jadwal untuk database lama yang belum memiliki tabel jadwal."""
    rute_rows = conn.execute(
        "SELECT id_rute, kode_rute, kota_asal, kota_tujuan, aktif FROM rute"
    ).fetchall()
    for rute in rute_rows:
        jumlah = conn.execute(
            "SELECT COUNT(*) AS n FROM jadwal WHERE id_rute = ?",
            (rute["id_rute"],),
        ).fetchone()["n"]
        if jumlah:
            continue
        kode_lama = _normalisasi_prefix_kode(rute["kode_rute"] or "")
        if re.fullmatch(r"[A-Z]{2,3}", kode_lama):
            prefix = kode_lama
        else:
            prefix = _prefix_rute_unik(
                conn,
                rute["kota_asal"],
                rute["kota_tujuan"],
                rute["id_rute"],
            )
        _buat_jadwal_internal(conn, rute["id_rute"], prefix, True)


def init_db(seed: bool = True) -> None:
    """Membuat skema, kursi awal, dan (opsional) data contoh pada database baru."""
    with koneksi() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SKEMA)

        kolom_pemesanan = {
            row["name"] for row in conn.execute("PRAGMA table_info(pemesanan)").fetchall()
        }
        if "status_pemesanan" not in kolom_pemesanan:
            conn.execute(
                "ALTER TABLE pemesanan ADD COLUMN status_pemesanan TEXT "
                "NOT NULL DEFAULT 'aktif' CHECK (status_pemesanan IN ('aktif', 'batal'))"
            )
        for kolom in ("dibuat_oleh", "dibatalkan_oleh", "dibatalkan_pada", "alasan_pembatalan"):
            if kolom not in kolom_pemesanan:
                conn.execute(f"ALTER TABLE pemesanan ADD COLUMN {kolom} TEXT")

        kolom_log = {
            row["name"] for row in conn.execute("PRAGMA table_info(log_aktivitas)").fetchall()
        }
        if "aktor" not in kolom_log:
            conn.execute("ALTER TABLE log_aktivitas ADD COLUMN aktor TEXT")

        kolom_pengguna = {
            row["name"] for row in conn.execute("PRAGMA table_info(pengguna)").fetchall()
        }
        if "disetujui" not in kolom_pengguna:
            conn.execute(
                "ALTER TABLE pengguna ADD COLUMN disetujui INTEGER "
                "NOT NULL DEFAULT 1 CHECK (disetujui IN (0, 1))"
            )
        skema_pengguna = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'pengguna'"
        ).fetchone()["sql"].lower()
        if "role" not in kolom_pengguna:
            conn.execute(
                "ALTER TABLE pengguna ADD COLUMN role TEXT "
                "NOT NULL DEFAULT 'admin' "
                "CHECK (role IN ('admin', 'pemilik', 'pelanggan'))"
            )
        if "id_pelanggan" not in kolom_pengguna:
            conn.execute(
                "ALTER TABLE pengguna ADD COLUMN id_pelanggan INTEGER "
                "REFERENCES pelanggan (id_pelanggan) ON UPDATE CASCADE ON DELETE SET NULL"
            )
        if "nama_pendaftaran" not in kolom_pengguna:
            conn.execute("ALTER TABLE pengguna ADD COLUMN nama_pendaftaran TEXT")
        if "telepon_pendaftaran" not in kolom_pengguna:
            conn.execute("ALTER TABLE pengguna ADD COLUMN telepon_pendaftaran TEXT")

        if "'pelanggan'" not in skema_pengguna or "'petugas'" in skema_pengguna or "'supervisor'" in skema_pengguna:
            kolom_pengguna = {
                row["name"] for row in conn.execute("PRAGMA table_info(pengguna)").fetchall()
            }
            conn.execute(
                """
                CREATE TABLE pengguna_migrasi (
                    id_user INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL COLLATE NOCASE UNIQUE
                        CHECK (length(trim(username)) > 0),
                    password_hash TEXT NOT NULL CHECK (length(password_hash) > 0),
                    role TEXT NOT NULL DEFAULT 'admin'
                        CHECK (role IN ('admin', 'pemilik', 'pelanggan')),
                    aktif INTEGER NOT NULL DEFAULT 1 CHECK (aktif IN (0, 1)),
                    disetujui INTEGER NOT NULL DEFAULT 1
                        CHECK (disetujui IN (0, 1)),
                    id_pelanggan INTEGER REFERENCES pelanggan (id_pelanggan)
                        ON UPDATE CASCADE ON DELETE SET NULL,
                    nama_pendaftaran TEXT,
                    telepon_pendaftaran TEXT,
                    dibuat_pada TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                    login_terakhir TEXT
                )
                """
            )
            conn.execute(
                """
                INSERT INTO pengguna_migrasi
                    (id_user, username, password_hash, role, aktif, disetujui,
                     id_pelanggan, nama_pendaftaran, telepon_pendaftaran,
                     dibuat_pada, login_terakhir)
                SELECT id_user, username, password_hash,
                       CASE role
                           WHEN 'petugas' THEN 'admin'
                           WHEN 'supervisor' THEN 'pemilik'
                           ELSE role
                       END,
                       aktif, disetujui, id_pelanggan, nama_pendaftaran,
                       telepon_pendaftaran, dibuat_pada, login_terakhir
                FROM pengguna
                """
            )
            conn.execute("DROP TABLE pengguna")
            conn.execute("ALTER TABLE pengguna_migrasi RENAME TO pengguna")
        _pastikan_counter(conn)

        jumlah_kursi = conn.execute("SELECT COUNT(*) AS n FROM kursi").fetchone()["n"]
        if jumlah_kursi == 0:
            for i in range(1, 9):
                conn.execute(
                    "INSERT INTO kursi (nomor_kursi, status_aktif) VALUES (?, 1)",
                    (f"K{i}",),
                )

        jumlah_pelanggan = conn.execute(
            "SELECT COUNT(*) AS n FROM pelanggan"
        ).fetchone()["n"]
        jumlah_pengguna = conn.execute(
            "SELECT COUNT(*) AS n FROM pengguna"
        ).fetchone()["n"]
        if seed and jumlah_pelanggan == 0 and jumlah_pengguna == 0:
            _isi_data_contoh(conn)

        _pastikan_jadwal(conn)
        _sinkron_counter(conn)


def _isi_data_contoh(conn: sqlite3.Connection) -> None:
    """Data contoh realistis. Tanggal dibuat relatif terhadap hari ini."""
    pelanggan_contoh = [
        ("Andi Pratama", "081234567890"),
        ("Siti Aminah", "081298765432"),
        ("Budi Santoso", "085712345678"),
        ("Rina Wulandari", "087812345678"),
        ("Dewi Lestari", "081377788899"),
        ("Agus Setiawan", "082112223333"),
    ]
    for nama, telepon in pelanggan_contoh:
        _buat_pelanggan_internal(conn, nama, telepon, catat_log=False)

    rute_contoh = [
        ("Semarang", "Yogyakarta", 85_000, 1),
        ("Semarang", "Solo", 75_000, 1),
        ("Semarang", "Jepara", 75_000, 1),
        ("Semarang", "Kudus", 80_000, 1),
        ("Semarang", "Pati", 90_000, 1),
    ]
    for asal, tujuan, harga, aktif in rute_contoh:
        _buat_rute_internal(conn, asal, tujuan, harga, aktif, catat_log=False)

    pelanggan = {
        row["kode_pelanggan"]: row["id_pelanggan"]
        for row in conn.execute("SELECT id_pelanggan, kode_pelanggan FROM pelanggan")
    }
    jadwal = {
        row["kode_jadwal"]: dict(row)
        for row in conn.execute("SELECT * FROM jadwal")
    }
    kursi = {
        row["nomor_kursi"]: row["id_kursi"]
        for row in conn.execute("SELECT id_kursi, nomor_kursi FROM kursi")
    }

    hari_ini = date.today()
    bulan_ini = hari_ini.replace(day=1)
    bulan_lalu = (bulan_ini - timedelta(days=1)).replace(day=1)
    dua_bulan_lalu = (bulan_lalu - timedelta(days=1)).replace(day=1)

    contoh_pemesanan = [
        ("P001", "SY001", -18, ["K1", "K2"]),
        ("P002", "SS002", -11, ["K4"]),
        ("P003", "SJ001", -6, ["K3"]),
        ("P004", "SK003", -3, ["K1", "K2", "K3"]),
        ("P001", "SY001", 1, ["K1", "K2"]),
        ("P002", "SY001", 1, ["K3"]),
        ("P003", "SS003", 2, ["K1", "K4", "K5"]),
        ("P004", "SJ002", 3, ["K2"]),
        ("P005", "SK001", 5, ["K1", "K2", "K3", "K4"]),
        ("P006", "SP002", 7, ["K6", "K7"]),
        ("P005", "SY003", 2, ["K5"]),
        ("P002", "SS001", 10, ["K2"]),
        ("P003", "SP001", 14, ["K5", "K6"]),
        ("P006", "SJ003", 4, ["K4"]),
    ]
    for index, (kode_pelanggan, kode_jadwal, offset, daftar_kursi) in enumerate(
        contoh_pemesanan
    ):
        jadwal_item = jadwal[kode_jadwal]
        detail = _buat_pemesanan_internal(
            conn,
            id_pelanggan=pelanggan[kode_pelanggan],
            id_rute=jadwal_item["id_rute"],
            tanggal=hari_ini + timedelta(days=offset),
            jam=datetime.strptime(jadwal_item["jam_keberangkatan"], "%H:%M").time(),
            id_kursi=[kursi[nomor] for nomor in daftar_kursi],
            validasi_waktu=False,
            catat_log=False,
        )
        bulan_transaksi = (
            dua_bulan_lalu if index < 5 else bulan_lalu if index < 10 else bulan_ini
        )
        hari_transaksi = min(
            4 + (index % 4) * 5,
            monthrange(bulan_transaksi.year, bulan_transaksi.month)[1],
        )
        if bulan_transaksi == bulan_ini:
            hari_transaksi = min(hari_transaksi, max(1, hari_ini.day - 1))
        waktu_dibuat = datetime.combine(
            bulan_transaksi.replace(day=hari_transaksi), time(10, 0)
        )
        conn.execute(
            "UPDATE pemesanan SET dibuat_pada = ? WHERE id_pemesanan = ?",
            (waktu_dibuat.strftime("%Y-%m-%d %H:%M:%S"), detail["id_pemesanan"]),
        )
        if index in (1, 8):
            waktu_batal = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            alasan = (
                "Perubahan rencana perjalanan"
                if index == 1
                else "Jadwal perjalanan berubah"
            )
            conn.execute(
                """
                UPDATE pemesanan
                SET status_pemesanan = 'batal',
                    dibatalkan_oleh = 'admin_demo',
                    dibatalkan_pada = ?,
                    alasan_pembatalan = ?
                WHERE id_pemesanan = ?
                """,
                (waktu_batal, alasan, detail["id_pemesanan"]),
            )
            _catat_log(
                conn,
                "BATAL",
                "PEMESANAN",
                detail["kode_pemesanan"],
                f"Data simulasi dibatalkan. Alasan: {alasan}.",
                aktor="admin_demo",
            )

    _catat_log(
        conn,
        "INISIALISASI",
        "SISTEM",
        None,
        "Database dibuat dan diisi data contoh Travel Berkelana.",
    )


# ---------------------------------------------------------------------------
# Pengguna
# ---------------------------------------------------------------------------

POLA_USERNAME = re.compile(r"^[A-Za-z0-9._-]{3,30}$")
ROLE_PENGGUNA = ("admin", "pemilik", "pelanggan")


def _validasi_username(
    conn: sqlite3.Connection,
    username: str,
    exclude_id: int | None = None,
) -> str:
    username_bersih = _bersihkan_teks(username)
    if not username_bersih:
        raise KesalahanBisnis("Username wajib diisi.")
    if not POLA_USERNAME.fullmatch(username_bersih):
        raise KesalahanBisnis(
            "Username hanya boleh berisi huruf, angka, titik, garis bawah, atau "
            "tanda hubung, dengan panjang 3 sampai 30 karakter."
        )
    query = "SELECT username FROM pengguna WHERE username = ? COLLATE NOCASE"
    params: list[Any] = [username_bersih]
    if exclude_id is not None:
        query += " AND id_user <> ?"
        params.append(exclude_id)
    duplikat = conn.execute(query, params).fetchone()
    if duplikat:
        raise KesalahanBisnis(
            f"Username '{username_bersih}' sudah dipakai. Pilih username lain."
        )
    return username_bersih


def _validasi_role(role: str) -> str:
    role_bersih = _bersihkan_teks(role).lower()
    if role_bersih not in ROLE_PENGGUNA:
        raise KesalahanBisnis("Role pengguna tidak valid.")
    return role_bersih


@_perlu_role("admin")
def buat_pengguna(
    username: str,
    password_hash: str,
    role: str = "admin",
    disetujui: bool = True,
) -> dict[str, Any]:
    """Menambahkan akun pengguna baru. Password harus sudah di-hash."""
    if not password_hash:
        raise KesalahanBisnis("Hash password tidak boleh kosong.")
    with koneksi() as conn:
        conn.execute("BEGIN IMMEDIATE")
        username_bersih = _validasi_username(conn, username)
        role_bersih = _validasi_role(role)
        if role_bersih == "pelanggan":
            raise KesalahanBisnis(
                "Akun Pelanggan harus dibuat melalui pendaftaran Pelanggan."
            )
        cur = conn.execute(
            "INSERT INTO pengguna (username, password_hash, role, disetujui) "
            "VALUES (?, ?, ?, ?)",
            (username_bersih, password_hash, role_bersih, 1 if disetujui else 0),
        )
        _catat_log(
            conn,
            "TAMBAH",
            "PENGGUNA",
            username_bersih,
            f"Menambahkan akun pengguna {username_bersih} dengan role {role_bersih}"
            f"{' menunggu persetujuan' if not disetujui else ''}.",
        )
        row = conn.execute(
            "SELECT * FROM pengguna WHERE id_user = ?", (cur.lastrowid,)
        ).fetchone()
        return dict(row)


def buat_owner_awal(username: str, password_hash: str) -> dict[str, Any]:
    """Buat akun Owner hanya jika database belum memiliki akun."""
    if not password_hash:
        raise KesalahanBisnis("Hash password tidak boleh kosong.")
    with koneksi() as conn:
        conn.execute("BEGIN IMMEDIATE")
        jumlah = conn.execute("SELECT COUNT(*) FROM pengguna").fetchone()[0]
        if jumlah:
            raise KesalahanBisnis("Setup Owner sudah selesai.")
        username_bersih = _validasi_username(conn, username)
        cur = conn.execute(
            "INSERT INTO pengguna (username, password_hash, role, disetujui) "
            "VALUES (?, ?, 'pemilik', 1)",
            (username_bersih, password_hash),
        )
        _catat_log(
            conn,
            "SETUP",
            "PENGGUNA",
            username_bersih,
            f"Membuat akun Owner awal {username_bersih}.",
            aktor=username_bersih,
        )
        return dict(
            conn.execute(
                "SELECT * FROM pengguna WHERE id_user = ?", (cur.lastrowid,)
            ).fetchone()
        )


@_perlu_role("pemilik")
def buat_admin_awal(
    id_owner: int, username: str, password_hash: str
) -> dict[str, Any]:
    """Buat Admin pertama sekali oleh Owner yang sudah login."""
    _wajib_pengguna_sesi(id_owner)
    if not password_hash:
        raise KesalahanBisnis("Hash password tidak boleh kosong.")
    with koneksi() as conn:
        conn.execute("BEGIN IMMEDIATE")
        owner = conn.execute(
            "SELECT username, role, aktif, disetujui FROM pengguna WHERE id_user = ?",
            (id_owner,),
        ).fetchone()
        if not owner or owner["role"] != "pemilik" or not owner["aktif"] or not owner["disetujui"]:
            raise KesalahanBisnis("Hanya Owner aktif yang dapat membuat Admin pertama.")
        jumlah_admin = conn.execute(
            "SELECT COUNT(*) FROM pengguna WHERE role = 'admin'"
        ).fetchone()[0]
        if jumlah_admin:
            raise KesalahanBisnis("Admin pertama sudah dibuat.")
        username_bersih = _validasi_username(conn, username)
        cur = conn.execute(
            "INSERT INTO pengguna (username, password_hash, role, disetujui) "
            "VALUES (?, ?, 'admin', 1)",
            (username_bersih, password_hash),
        )
        _catat_log(
            conn,
            "SETUP",
            "PENGGUNA",
            username_bersih,
            f"Owner membuat akun Admin pertama {username_bersih}.",
            aktor=owner["username"],
        )
        return dict(
            conn.execute(
                "SELECT * FROM pengguna WHERE id_user = ?", (cur.lastrowid,)
            ).fetchone()
        )


def daftar_pelanggan_mandiri(
    username: str, password_hash: str, nama: str, telepon: str
) -> dict[str, Any]:
    """Daftarkan akun Pelanggan yang belum dapat login sampai disetujui Admin."""
    if not password_hash:
        raise KesalahanBisnis("Hash password tidak boleh kosong.")
    with koneksi() as conn:
        conn.execute("BEGIN IMMEDIATE")
        username_bersih = _validasi_username(conn, username)
        nama_bersih = _bersihkan_teks(nama)
        telepon_bersih = _bersihkan_teks(telepon)
        if not nama_bersih:
            raise KesalahanBisnis("Nama pelanggan wajib diisi.")
        if not re.fullmatch(r"[0-9]+", telepon_bersih):
            raise KesalahanBisnis(
                "Nomor telepon hanya boleh berisi angka, tanpa spasi, tanda hubung, atau huruf."
            )
        profil = conn.execute(
            "SELECT id_pelanggan FROM pelanggan "
            "WHERE nama_pelanggan = ? COLLATE NOCASE AND nomor_telepon = ?",
            (nama_bersih, telepon_bersih),
        ).fetchone()
        if profil:
            sudah_tertaut = conn.execute(
                "SELECT 1 FROM pengguna WHERE id_pelanggan = ?",
                (profil["id_pelanggan"],),
            ).fetchone()
            if sudah_tertaut:
                raise KesalahanBisnis(
                    "Profil ini sudah terhubung ke akun. Hubungi Admin jika perlu bantuan."
                )
        pendaftaran_ganda = conn.execute(
            "SELECT 1 FROM pengguna WHERE role = 'pelanggan' "
            "AND disetujui = 0 AND nama_pendaftaran = ? COLLATE NOCASE "
            "AND telepon_pendaftaran = ?",
            (nama_bersih, telepon_bersih),
        ).fetchone()
        if pendaftaran_ganda:
            raise KesalahanBisnis(
                "Pendaftaran dengan nama dan nomor telepon tersebut sedang menunggu persetujuan."
            )
        cur = conn.execute(
            """
            INSERT INTO pengguna
                (username, password_hash, role, disetujui,
                 nama_pendaftaran, telepon_pendaftaran)
            VALUES (?, ?, 'pelanggan', 0, ?, ?)
            """,
            (username_bersih, password_hash, nama_bersih, telepon_bersih),
        )
        _catat_log(
            conn,
            "DAFTAR",
            "PENGGUNA",
            username_bersih,
            f"Pendaftaran akun Pelanggan {username_bersih} menunggu persetujuan.",
            aktor=username_bersih,
        )
        return dict(
            conn.execute(
                "SELECT * FROM pengguna WHERE id_user = ?", (cur.lastrowid,)
            ).fetchone()
        )


def daftar_pengguna() -> list[dict[str, Any]]:
    with koneksi() as conn:
        rows = conn.execute(
            "SELECT * FROM pengguna ORDER BY username COLLATE NOCASE"
        ).fetchall()
        return [dict(row) for row in rows]


def ada_admin() -> bool:
    with koneksi() as conn:
        return bool(
            conn.execute(
                "SELECT 1 FROM pengguna WHERE role = 'admin' LIMIT 1"
            ).fetchone()
        )


def cari_pengguna(username: str) -> dict[str, Any] | None:
    with koneksi() as conn:
        row = conn.execute(
            "SELECT * FROM pengguna WHERE username = ? COLLATE NOCASE",
            (_bersihkan_teks(username),),
        ).fetchone()
        return dict(row) if row else None


def ambil_pengguna(id_user: int) -> dict[str, Any] | None:
    with koneksi() as conn:
        row = conn.execute(
            "SELECT * FROM pengguna WHERE id_user = ?", (id_user,)
        ).fetchone()
        return dict(row) if row else None


def ubah_username(id_user: int, username_baru: str) -> dict[str, Any]:
    """Admin dapat mengubah username siapa pun; role lain hanya akun sendiri."""
    aktor = _KONTEKS_AKTOR.get()
    if aktor is None or (
        aktor[0] != "admin" and aktor[1] != id_user
    ):
        raise KesalahanBisnis(
            "Akses ditolak: hanya Admin atau pemilik akun yang dapat mengubah username ini."
        )

    with koneksi() as conn:
        row = conn.execute(
            "SELECT id_user, username FROM pengguna WHERE id_user = ?",
            (id_user,),
        ).fetchone()
        if not row:
            raise KesalahanBisnis("Pengguna tidak ditemukan.")
        username_bersih = _validasi_username(conn, username_baru, id_user)
        if username_bersih == row["username"]:
            raise KesalahanBisnis("Username baru sama dengan username saat ini.")
        aktor_row = conn.execute(
            "SELECT username FROM pengguna WHERE id_user = ?",
            (aktor[1],),
        ).fetchone()
        if not aktor_row:
            raise KesalahanBisnis("Sesi pengguna tidak valid. Silakan masuk kembali.")
        conn.execute(
            "UPDATE pengguna SET username = ? WHERE id_user = ?",
            (username_bersih, id_user),
        )
        _catat_log(
            conn,
            "UBAH",
            "PENGGUNA",
            username_bersih,
            f"Mengubah username {row['username']} menjadi {username_bersih}.",
            aktor=aktor_row["username"],
        )
        updated = conn.execute(
            "SELECT * FROM pengguna WHERE id_user = ?", (id_user,)
        ).fetchone()
        return dict(updated)


def id_pelanggan_pengguna(id_user: int) -> int | None:
    with koneksi() as conn:
        row = conn.execute(
            "SELECT id_pelanggan FROM pengguna WHERE id_user = ? "
            "AND role = 'pelanggan' AND aktif = 1 AND disetujui = 1",
            (id_user,),
        ).fetchone()
        return int(row["id_pelanggan"]) if row and row["id_pelanggan"] else None


def jumlah_pengguna_aktif() -> int:
    with koneksi() as conn:
        return int(
            conn.execute(
                "SELECT COUNT(*) AS n FROM pengguna WHERE aktif = 1 AND disetujui = 1"
            ).fetchone()["n"]
        )


def ubah_password_pengguna(id_user: int, password_hash_baru: str) -> None:
    _wajib_pengguna_sesi(id_user)
    with koneksi() as conn:
        row = conn.execute(
            "SELECT * FROM pengguna WHERE id_user = ?", (id_user,)
        ).fetchone()
        if not row:
            raise KesalahanBisnis("Pengguna tidak ditemukan.")
        conn.execute(
            "UPDATE pengguna SET password_hash = ? WHERE id_user = ?",
            (password_hash_baru, id_user),
        )
        _catat_log(
            conn,
            "UBAH",
            "PENGGUNA",
            row["username"],
            f"Mengubah password akun {row['username']}.",
        )


@_perlu_role("admin")
def atur_status_pengguna(id_user: int, aktif: bool) -> dict[str, Any]:
    with koneksi() as conn:
        row = conn.execute(
            "SELECT * FROM pengguna WHERE id_user = ?", (id_user,)
        ).fetchone()
        if not row:
            raise KesalahanBisnis("Pengguna tidak ditemukan.")
        if row["aktif"] and row["disetujui"] and not aktif:
            jumlah = conn.execute(
                "SELECT COUNT(*) AS n FROM pengguna "
                "WHERE aktif = 1 AND disetujui = 1"
            ).fetchone()["n"]
            if jumlah <= 1:
                raise KesalahanBisnis(
                    "Akun pengguna aktif terakhir tidak dapat dinonaktifkan."
                )
        conn.execute(
            "UPDATE pengguna SET aktif = ? WHERE id_user = ?",
            (1 if aktif else 0, id_user),
        )
        _catat_log(
            conn,
            "UBAH",
            "PENGGUNA",
            row["username"],
            f"{'Mengaktifkan' if aktif else 'Menonaktifkan'} akun {row['username']}.",
        )
        updated = conn.execute(
            "SELECT * FROM pengguna WHERE id_user = ?", (id_user,)
        ).fetchone()
        return dict(updated)


@_perlu_role("admin")
def atur_role_pengguna(id_user: int, role: str) -> dict[str, Any]:
    with koneksi() as conn:
        row = conn.execute(
            "SELECT * FROM pengguna WHERE id_user = ?", (id_user,)
        ).fetchone()
        if not row:
            raise KesalahanBisnis("Pengguna tidak ditemukan.")
        role_bersih = _validasi_role(role)
        if role_bersih == "pelanggan" and not row["id_pelanggan"]:
            raise KesalahanBisnis(
                "Akun ini belum tertaut ke profil Pelanggan."
            )
        if row["role"] == "admin" and role_bersih != "admin":
            jumlah_admin = conn.execute(
                "SELECT COUNT(*) AS n FROM pengguna "
                "WHERE aktif = 1 AND disetujui = 1 AND role = 'admin'"
            ).fetchone()["n"]
            if jumlah_admin <= 1:
                raise KesalahanBisnis(
                    "Admin aktif terakhir tidak dapat diubah menjadi role lain."
                )
        conn.execute(
            "UPDATE pengguna SET role = ? WHERE id_user = ?",
            (role_bersih, id_user),
        )
        _catat_log(
            conn,
            "UBAH",
            "PENGGUNA",
            row["username"],
            f"Mengubah role akun {row['username']} menjadi {role_bersih}.",
        )
        updated = conn.execute(
            "SELECT * FROM pengguna WHERE id_user = ?", (id_user,)
        ).fetchone()
        return dict(updated)


@_perlu_role("admin")
def setujui_pengguna(
    id_user: int,
    aktor: str | None = None,
    role: str | None = None,
) -> dict[str, Any]:
    with koneksi() as conn:
        row = conn.execute(
            "SELECT * FROM pengguna WHERE id_user = ?", (id_user,)
        ).fetchone()
        if not row:
            raise KesalahanBisnis("Pengguna tidak ditemukan.")
        role_bersih = _validasi_role(role) if role is not None else row["role"]
        if not row["disetujui"]:
            id_pelanggan = row["id_pelanggan"]
            if role_bersih == "pelanggan":
                nama = row["nama_pendaftaran"]
                telepon = row["telepon_pendaftaran"]
                if not nama or not telepon:
                    raise KesalahanBisnis(
                        "Pendaftaran Pelanggan tidak memiliki nama dan nomor telepon."
                    )
                pelanggan = conn.execute(
                    "SELECT id_pelanggan FROM pelanggan "
                    "WHERE nama_pelanggan = ? COLLATE NOCASE "
                    "AND nomor_telepon = ?",
                    (nama, telepon),
                ).fetchone()
                if pelanggan:
                    id_pelanggan = pelanggan["id_pelanggan"]
                else:
                    id_pelanggan = _buat_pelanggan_internal(
                        conn, nama, telepon, catat_log=False
                    )["id_pelanggan"]
                akun_tertaut = conn.execute(
                    "SELECT 1 FROM pengguna WHERE id_pelanggan = ? AND id_user <> ?",
                    (id_pelanggan, id_user),
                ).fetchone()
                if akun_tertaut:
                    raise KesalahanBisnis(
                        "Profil Pelanggan sudah tertaut ke akun lain."
                    )
            conn.execute(
                "UPDATE pengguna SET disetujui = 1, role = ?, id_pelanggan = ? "
                "WHERE id_user = ?",
                (role_bersih, id_pelanggan, id_user),
            )
            _catat_log(
                conn,
                "SETUJUI",
                "PENGGUNA",
                row["username"],
                f"Admin menyetujui akun {row['username']} dengan role {role_bersih}.",
                aktor=aktor,
            )
        updated = conn.execute(
            "SELECT * FROM pengguna WHERE id_user = ?", (id_user,)
        ).fetchone()
        return dict(updated)


@_perlu_role("admin")
def hapus_pengguna(id_user: int) -> None:
    aktor = _wajib_role("admin")
    if aktor[1] == id_user:
        raise KesalahanBisnis("Akun yang sedang digunakan tidak dapat dihapus.")
    with koneksi() as conn:
        row = conn.execute(
            "SELECT * FROM pengguna WHERE id_user = ?", (id_user,)
        ).fetchone()
        if not row:
            raise KesalahanBisnis("Pengguna tidak ditemukan.")
        jumlah = conn.execute("SELECT COUNT(*) AS n FROM pengguna").fetchone()["n"]
        if jumlah <= 1:
            raise KesalahanBisnis("Akun pengguna terakhir tidak dapat dihapus.")
        if row["role"] == "admin" and row["disetujui"]:
            jumlah_admin = conn.execute(
                "SELECT COUNT(*) AS n FROM pengguna "
                "WHERE role = 'admin' AND disetujui = 1"
            ).fetchone()["n"]
            if jumlah_admin <= 1:
                raise KesalahanBisnis(
                    "Admin terakhir tidak dapat dihapus agar pendaftaran tetap dapat dikelola."
                )
        conn.execute("DELETE FROM pengguna WHERE id_user = ?", (id_user,))
        _catat_log(
            conn,
            "HAPUS",
            "PENGGUNA",
            row["username"],
            f"Menghapus akun pengguna {row['username']}.",
        )


def catat_login_pengguna(id_user: int) -> None:
    with koneksi() as conn:
        row = conn.execute(
            "SELECT * FROM pengguna WHERE id_user = ?", (id_user,)
        ).fetchone()
        if not row:
            return
        conn.execute(
            "UPDATE pengguna SET login_terakhir = datetime('now', 'localtime') "
            "WHERE id_user = ?",
            (id_user,),
        )
        _catat_log(
            conn,
            "MASUK",
            "PENGGUNA",
            row["username"],
            f"Login berhasil sebagai {row['username']}.",
            aktor=row["username"],
        )


def catat_logout_pengguna(id_user: int) -> None:
    with koneksi() as conn:
        row = conn.execute(
            "SELECT * FROM pengguna WHERE id_user = ?", (id_user,)
        ).fetchone()
        if not row:
            return
        _catat_log(
            conn,
            "KELUAR",
            "PENGGUNA",
            row["username"],
            f"Logout dari sistem oleh {row['username']}.",
            aktor=row["username"],
        )


# ---------------------------------------------------------------------------
# Pelanggan
# ---------------------------------------------------------------------------


def _validasi_pelanggan(
    conn: sqlite3.Connection,
    nama: str,
    telepon: str,
    exclude_id: int | None = None,
) -> tuple[str, str]:
    nama_bersih = _bersihkan_teks(nama)
    telepon_bersih = _bersihkan_teks(telepon)

    if not nama_bersih:
        raise KesalahanBisnis("Nama pelanggan wajib diisi.")
    if not telepon_bersih:
        raise KesalahanBisnis("Nomor telepon wajib diisi.")
    if not re.fullmatch(r"[0-9]+", telepon_bersih):
        raise KesalahanBisnis(
            "Nomor telepon hanya boleh berisi angka, tanpa spasi, tanda hubung, atau huruf."
        )

    query = (
        "SELECT kode_pelanggan FROM pelanggan "
        "WHERE nama_pelanggan = ? COLLATE NOCASE AND nomor_telepon = ?"
    )
    params: list[Any] = [nama_bersih, telepon_bersih]
    if exclude_id is not None:
        query += " AND id_pelanggan <> ?"
        params.append(exclude_id)
    duplikat = conn.execute(query, params).fetchone()
    if duplikat:
        raise KesalahanBisnis(
            "Pelanggan dengan nama dan nomor telepon yang sama sudah terdaftar "
            f"({duplikat['kode_pelanggan']}). Data ganda tidak diizinkan."
        )
    return nama_bersih, telepon_bersih


def _buat_pelanggan_internal(
    conn: sqlite3.Connection,
    nama: str,
    telepon: str,
    catat_log: bool = True,
) -> dict[str, Any]:
    nama, telepon = _validasi_pelanggan(conn, nama, telepon)
    kode = _kode_berikutnya(conn, "pelanggan", "P")
    cur = conn.execute(
        "INSERT INTO pelanggan (kode_pelanggan, nama_pelanggan, nomor_telepon) "
        "VALUES (?, ?, ?)",
        (kode, nama, telepon),
    )
    if catat_log:
        _catat_log(
            conn,
            "TAMBAH",
            "PELANGGAN",
            kode,
            f"Menambahkan pelanggan {nama} ({telepon}).",
        )
    row = conn.execute(
        "SELECT * FROM pelanggan WHERE id_pelanggan = ?", (cur.lastrowid,)
    ).fetchone()
    return dict(row)


@_perlu_role("admin")
def tambah_pelanggan(nama: str, telepon: str) -> dict[str, Any]:
    with koneksi() as conn:
        return _buat_pelanggan_internal(conn, nama, telepon)


@_perlu_role("admin")
def ubah_pelanggan(id_pelanggan: int, nama: str, telepon: str) -> dict[str, Any]:
    with koneksi() as conn:
        lama = conn.execute(
            "SELECT * FROM pelanggan WHERE id_pelanggan = ?", (id_pelanggan,)
        ).fetchone()
        if not lama:
            raise KesalahanBisnis("Pelanggan tidak ditemukan.")
        nama, telepon = _validasi_pelanggan(conn, nama, telepon, id_pelanggan)
        conn.execute(
            "UPDATE pelanggan SET nama_pelanggan = ?, nomor_telepon = ? "
            "WHERE id_pelanggan = ?",
            (nama, telepon, id_pelanggan),
        )
        _catat_log(
            conn,
            "UBAH",
            "PELANGGAN",
            lama["kode_pelanggan"],
            f"Mengubah data pelanggan {lama['nama_pelanggan']} menjadi {nama} ({telepon}).",
        )
        row = conn.execute(
            "SELECT * FROM pelanggan WHERE id_pelanggan = ?", (id_pelanggan,)
        ).fetchone()
        return dict(row)


@_perlu_role("admin")
def hapus_pelanggan(id_pelanggan: int) -> None:
    with koneksi() as conn:
        row = conn.execute(
            "SELECT * FROM pelanggan WHERE id_pelanggan = ?", (id_pelanggan,)
        ).fetchone()
        if not row:
            raise KesalahanBisnis("Pelanggan tidak ditemukan.")
        akun = conn.execute(
            "SELECT 1 FROM pengguna WHERE id_pelanggan = ?", (id_pelanggan,)
        ).fetchone()
        if akun:
            raise KesalahanBisnis(
                "Pelanggan ini tertaut ke akun pengguna dan tidak dapat dihapus."
            )
        jumlah = conn.execute(
            "SELECT COUNT(*) AS n FROM pemesanan WHERE id_pelanggan = ?",
            (id_pelanggan,),
        ).fetchone()["n"]
        if jumlah:
            raise KesalahanBisnis(
                f"Pelanggan {row['kode_pelanggan']} tidak dapat dihapus karena masih "
                f"memiliki {jumlah} pemesanan. Batalkan pemesanannya terlebih dahulu."
            )
        conn.execute(
            "DELETE FROM pelanggan WHERE id_pelanggan = ?", (id_pelanggan,)
        )
        _catat_log(
            conn,
            "HAPUS",
            "PELANGGAN",
            row["kode_pelanggan"],
            f"Menghapus pelanggan {row['nama_pelanggan']} ({row['nomor_telepon']}).",
        )


def daftar_pelanggan(cari: str = "") -> list[dict[str, Any]]:
    with koneksi() as conn:
        where = ""
        params: list[Any] = []
        if cari.strip():
            where = (
                "WHERE pl.kode_pelanggan LIKE ? OR pl.nama_pelanggan LIKE ? "
                "OR pl.nomor_telepon LIKE ?"
            )
            pola = f"%{cari.strip()}%"
            params = [pola, pola, pola]
        rows = conn.execute(
            f"""
            SELECT pl.*,
                   COUNT(p.id_pemesanan) AS jumlah_pemesanan,
                   COALESCE(SUM(p.total_harga), 0) AS total_belanja,
                   COALESCE(SUM(p.jumlah_pesan_tiket), 0) AS total_tiket,
                   MAX(p.tanggal_keberangkatan) AS perjalanan_terakhir
            FROM pelanggan pl
            LEFT JOIN pemesanan p ON p.id_pelanggan = pl.id_pelanggan
                                  AND p.status_pemesanan = 'aktif'
            {where}
            GROUP BY pl.id_pelanggan
            ORDER BY pl.nama_pelanggan COLLATE NOCASE
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]


def ambil_pelanggan(id_pelanggan: int) -> dict[str, Any] | None:
    with koneksi() as conn:
        return _dict(
            conn.execute(
                """
                SELECT pl.*,
                       COUNT(p.id_pemesanan) AS jumlah_pemesanan,
                       COALESCE(SUM(p.total_harga), 0) AS total_belanja,
                       COALESCE(SUM(p.jumlah_pesan_tiket), 0) AS total_tiket,
                       MAX(p.tanggal_keberangkatan) AS perjalanan_terakhir
                FROM pelanggan pl
                LEFT JOIN pemesanan p ON p.id_pelanggan = pl.id_pelanggan
                                      AND p.status_pemesanan = 'aktif'
                WHERE pl.id_pelanggan = ?
                GROUP BY pl.id_pelanggan
                """,
                (id_pelanggan,),
            ).fetchone()
        )


# ---------------------------------------------------------------------------
# Rute
# ---------------------------------------------------------------------------


def _validasi_rute(
    conn: sqlite3.Connection,
    asal: str,
    tujuan: str,
    harga: int | str,
) -> tuple[str, str, int]:
    asal_bersih = _bersihkan_teks(asal)
    tujuan_bersih = _bersihkan_teks(tujuan)
    if not asal_bersih:
        raise KesalahanBisnis("Kota asal wajib diisi.")
    if not tujuan_bersih:
        raise KesalahanBisnis("Kota tujuan wajib diisi.")
    if asal_bersih.casefold() == tujuan_bersih.casefold():
        raise KesalahanBisnis("Kota asal dan kota tujuan tidak boleh sama.")
    try:
        harga_int = int(harga)
    except (TypeError, ValueError):
        raise KesalahanBisnis("Tarif tiket harus berupa angka.") from None
    if harga_int <= 0:
        raise KesalahanBisnis("Tarif tiket harus lebih besar dari nol.")
    return asal_bersih, tujuan_bersih, harga_int


def _buat_rute_internal(
    conn: sqlite3.Connection,
    asal: str,
    tujuan: str,
    harga: int | str,
    aktif: bool | int = True,
    catat_log: bool = True,
) -> dict[str, Any]:
    asal, tujuan, harga_int = _validasi_rute(conn, asal, tujuan, harga)
    duplikat = conn.execute(
        "SELECT kode_rute FROM rute WHERE kota_asal = ? COLLATE NOCASE "
        "AND kota_tujuan = ? COLLATE NOCASE",
        (asal, tujuan),
    ).fetchone()
    if duplikat:
        raise KesalahanBisnis(
            f"Rute {asal} - {tujuan} sudah terdaftar ({duplikat['kode_rute']}). "
            "Satu rute sudah mencakup tiga jadwal keberangkatan sekaligus."
        )
    kode = _prefix_rute_unik(conn, asal, tujuan)
    cur = conn.execute(
        "INSERT INTO rute (kode_rute, kota_asal, kota_tujuan, harga_tiket, aktif) "
        "VALUES (?, ?, ?, ?, ?)",
        (kode, asal, tujuan, harga_int, 1 if aktif else 0),
    )
    id_rute = int(cur.lastrowid)
    _buat_jadwal_internal(conn, id_rute, kode, True)
    if catat_log:
        _catat_log(
            conn,
            "TAMBAH",
            "RUTE",
            kode,
            f"Menambahkan rute {asal} - {tujuan} dengan tarif Rp{harga_int:,} "
            "dan tiga jadwal (07:00, 12:00, 17:00).".replace(",", "."),
        )
    row = conn.execute(
        "SELECT * FROM rute WHERE id_rute = ?", (id_rute,)
    ).fetchone()
    return dict(row)


@_perlu_role("admin")
def tambah_rute(
    asal: str, tujuan: str, harga: int | str, aktif: bool = True
) -> dict[str, Any]:
    with koneksi() as conn:
        return _buat_rute_internal(conn, asal, tujuan, harga, aktif)


@_perlu_role("admin")
def ubah_rute(
    id_rute: int,
    asal: str,
    tujuan: str,
    harga: int | str,
    aktif: bool,
) -> dict[str, Any]:
    with koneksi() as conn:
        lama = conn.execute(
            "SELECT * FROM rute WHERE id_rute = ?", (id_rute,)
        ).fetchone()
        if not lama:
            raise KesalahanBisnis("Rute tidak ditemukan.")
        asal, tujuan, harga_int = _validasi_rute(conn, asal, tujuan, harga)
        duplikat = conn.execute(
            "SELECT kode_rute FROM rute WHERE kota_asal = ? COLLATE NOCASE "
            "AND kota_tujuan = ? COLLATE NOCASE AND id_rute <> ?",
            (asal, tujuan, id_rute),
        ).fetchone()
        if duplikat:
            raise KesalahanBisnis(
                f"Rute {asal} - {tujuan} sudah terdaftar ({duplikat['kode_rute']})."
            )
        conn.execute(
            "UPDATE rute SET kota_asal = ?, kota_tujuan = ?, harga_tiket = ?, "
            "aktif = ? WHERE id_rute = ?",
            (asal, tujuan, harga_int, 1 if aktif else 0, id_rute),
        )
        _catat_log(
            conn,
            "UBAH",
            "RUTE",
            lama["kode_rute"],
            f"Mengubah rute {lama['kota_asal']} - {lama['kota_tujuan']} menjadi "
            f"{asal} - {tujuan}, tarif Rp{harga_int:,}, status "
            f"{'aktif' if aktif else 'nonaktif'}.".replace(",", "."),
        )
        row = conn.execute(
            "SELECT * FROM rute WHERE id_rute = ?", (id_rute,)
        ).fetchone()
        return dict(row)


@_perlu_role("admin")
def atur_status_rute(id_rute: int, aktif: bool) -> None:
    with koneksi() as conn:
        lama = conn.execute(
            "SELECT * FROM rute WHERE id_rute = ?", (id_rute,)
        ).fetchone()
        if not lama:
            raise KesalahanBisnis("Rute tidak ditemukan.")
        conn.execute(
            "UPDATE rute SET aktif = ? WHERE id_rute = ?",
            (1 if aktif else 0, id_rute),
        )
        _catat_log(
            conn,
            "UBAH STATUS",
            "RUTE",
            lama["kode_rute"],
            f"Rute {lama['kota_asal']} - {lama['kota_tujuan']} di"
            f"{'aktifkan' if aktif else 'nonaktifkan'}.",
        )


@_perlu_role("admin")
def hapus_rute(id_rute: int) -> None:
    with koneksi() as conn:
        row = conn.execute(
            "SELECT * FROM rute WHERE id_rute = ?", (id_rute,)
        ).fetchone()
        if not row:
            raise KesalahanBisnis("Rute tidak ditemukan.")
        jumlah = conn.execute(
            "SELECT COUNT(*) AS n FROM pemesanan WHERE id_rute = ?", (id_rute,)
        ).fetchone()["n"]
        if jumlah:
            raise KesalahanBisnis(
                f"Rute {row['kode_rute']} sudah dipakai pada {jumlah} pemesanan sehingga "
                "tidak boleh dihapus permanen. Nonaktifkan rute ini agar tidak dapat "
                "dipilih pada pemesanan baru."
            )
        conn.execute("DELETE FROM rute WHERE id_rute = ?", (id_rute,))
        _catat_log(
            conn,
            "HAPUS",
            "RUTE",
            row["kode_rute"],
            f"Menghapus rute {row['kota_asal']} - {row['kota_tujuan']}.",
        )


def daftar_rute(cari: str = "", hanya_aktif: bool = False) -> list[dict[str, Any]]:
    with koneksi() as conn:
        kondisi: list[str] = []
        params: list[Any] = []
        if hanya_aktif:
            kondisi.append("r.aktif = 1")
        if cari.strip():
            kondisi.append(
                "(r.kode_rute LIKE ? OR r.kota_asal LIKE ? OR r.kota_tujuan LIKE ? "
                "OR EXISTS (SELECT 1 FROM jadwal jx WHERE jx.id_rute = r.id_rute "
                "AND jx.kode_jadwal LIKE ?))"
            )
            pola = f"%{cari.strip()}%"
            params.extend([pola, pola, pola, pola])
        where = f"WHERE {' AND '.join(kondisi)}" if kondisi else ""
        rows = conn.execute(
            f"""
            SELECT r.*,
                   COUNT(p.id_pemesanan) AS jumlah_pemesanan,
                   COALESCE(SUM(p.jumlah_pesan_tiket), 0) AS total_tiket_terjual,
                   COALESCE(SUM(p.total_harga), 0) AS total_pendapatan,
                   (SELECT COUNT(*) FROM jadwal j
                    WHERE j.id_rute = r.id_rute) AS jumlah_jadwal,
                   (SELECT GROUP_CONCAT(j.kode_jadwal, ', ') FROM jadwal j
                    WHERE j.id_rute = r.id_rute) AS kode_jadwal_semua
            FROM rute r
            LEFT JOIN pemesanan p ON p.id_rute = r.id_rute
                                  AND p.status_pemesanan = 'aktif'
            {where}
            GROUP BY r.id_rute
            ORDER BY r.aktif DESC, r.id_rute
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]


def ambil_rute(id_rute: int) -> dict[str, Any] | None:
    with koneksi() as conn:
        return _dict(
            conn.execute(
                "SELECT * FROM rute WHERE id_rute = ?", (id_rute,)
            ).fetchone()
        )


# ---------------------------------------------------------------------------
# Jadwal keberangkatan & kode bisnis
# ---------------------------------------------------------------------------


def daftar_jadwal(
    id_rute: int | None = None,
    hanya_aktif: bool = False,
    cari: str = "",
) -> list[dict[str, Any]]:
    """Daftar jadwal beserta kode bisnis, jam, dan data rutenya."""
    kondisi: list[str] = []
    params: list[Any] = []
    if id_rute is not None:
        kondisi.append("j.id_rute = ?")
        params.append(id_rute)
    if hanya_aktif:
        kondisi.append("j.aktif = 1 AND r.aktif = 1")
    if cari.strip():
        pola = f"%{cari.strip()}%"
        kondisi.append(
            "(j.kode_jadwal LIKE ? OR r.kode_rute LIKE ? OR r.kota_asal LIKE ? "
            "OR r.kota_tujuan LIKE ?)"
        )
        params.extend([pola, pola, pola, pola])
    where = f"WHERE {' AND '.join(kondisi)}" if kondisi else ""
    with koneksi() as conn:
        rows = conn.execute(
            f"""
            SELECT j.*, r.kode_rute, r.kota_asal, r.kota_tujuan,
                   r.harga_tiket, r.aktif AS rute_aktif
            FROM jadwal j
            JOIN rute r ON r.id_rute = j.id_rute
            {where}
            ORDER BY r.id_rute, j.urut_keberangkatan
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]


def ambil_jadwal(id_jadwal: int) -> dict[str, Any] | None:
    with koneksi() as conn:
        return _dict(
            conn.execute(
                """
                SELECT j.*, r.kode_rute, r.kota_asal, r.kota_tujuan,
                       r.harga_tiket, r.aktif AS rute_aktif
                FROM jadwal j
                JOIN rute r ON r.id_rute = j.id_rute
                WHERE j.id_jadwal = ?
                """,
                (id_jadwal,),
            ).fetchone()
        )


@_perlu_role("admin")
def atur_status_jadwal(id_jadwal: int, aktif: bool) -> dict[str, Any]:
    """Mengaktifkan/menonaktifkan satu jam keberangkatan tanpa mengubah rute lain."""
    with koneksi() as conn:
        row = conn.execute(
            """
            SELECT j.*, r.kode_rute, r.kota_asal, r.kota_tujuan,
                   r.aktif AS rute_aktif
            FROM jadwal j
            JOIN rute r ON r.id_rute = j.id_rute
            WHERE j.id_jadwal = ?
            """,
            (id_jadwal,),
        ).fetchone()
        if not row:
            raise KesalahanBisnis("Jadwal tidak ditemukan.")
        if aktif and not row["rute_aktif"]:
            raise KesalahanBisnis(
                f"Rute {row['kota_asal']} - {row['kota_tujuan']} sedang nonaktif. "
                "Aktifkan rutenya terlebih dahulu sebelum mengaktifkan jadwal ini."
            )
        conn.execute(
            "UPDATE jadwal SET aktif = ? WHERE id_jadwal = ?",
            (1 if aktif else 0, id_jadwal),
        )
        _catat_log(
            conn,
            "UBAH STATUS",
            "JADWAL",
            row["kode_jadwal"],
            f"Jadwal {row['kode_jadwal']} ({row['kota_asal']} - "
            f"{row['kota_tujuan']} pukul {row['jam_keberangkatan']} WIB) "
            f"di{'aktifkan' if aktif else 'nonaktifkan'}.",
        )
        hasil = conn.execute(
            """
            SELECT j.*, r.kode_rute, r.kota_asal, r.kota_tujuan,
                   r.harga_tiket, r.aktif AS rute_aktif
            FROM jadwal j
            JOIN rute r ON r.id_rute = j.id_rute
            WHERE j.id_jadwal = ?
            """,
            (id_jadwal,),
        ).fetchone()
        return dict(hasil)


# ---------------------------------------------------------------------------
# Kursi
# ---------------------------------------------------------------------------


def _validasi_nomor_kursi(nomor: str, exclude_id: int | None = None) -> str:
    nomor_bersih = _bersihkan_teks(nomor).upper()
    if not nomor_bersih:
        raise KesalahanBisnis("Nomor kursi wajib diisi.")
    if not re.fullmatch(r"K[0-9]{1,3}", nomor_bersih):
        raise KesalahanBisnis(
            "Nomor kursi harus diawali huruf K diikuti angka, contoh K1, K9, atau K10."
        )
    return nomor_bersih


def _cek_nomor_kursi_unik(
    conn: sqlite3.Connection, nomor: str, exclude_id: int | None = None
) -> None:
    query = "SELECT nomor_kursi FROM kursi WHERE nomor_kursi = ? COLLATE NOCASE"
    params: list[Any] = [nomor]
    if exclude_id is not None:
        query += " AND id_kursi <> ?"
        params.append(exclude_id)
    if conn.execute(query, params).fetchone():
        raise KesalahanBisnis(f"Kursi {nomor} sudah terdaftar. Nomor kursi tidak boleh ganda.")


def _buat_kursi_internal(
    conn: sqlite3.Connection, nomor: str, aktif: bool = True
) -> dict[str, Any]:
    nomor = _validasi_nomor_kursi(nomor)
    _cek_nomor_kursi_unik(conn, nomor)
    cur = conn.execute(
        "INSERT INTO kursi (nomor_kursi, status_aktif) VALUES (?, ?)",
        (nomor, 1 if aktif else 0),
    )
    _catat_log(
        conn,
        "TAMBAH",
        "KURSI",
        nomor,
        f"Menambahkan kursi {nomor} dengan status {'aktif' if aktif else 'nonaktif'}.",
    )
    return dict(
        conn.execute(
            "SELECT * FROM kursi WHERE id_kursi = ?", (cur.lastrowid,)
        ).fetchone()
    )


@_perlu_role("admin")
def tambah_kursi(nomor: str, aktif: bool = True) -> dict[str, Any]:
    with koneksi() as conn:
        return _buat_kursi_internal(conn, nomor, aktif)


@_perlu_role("admin")
def ubah_kursi(id_kursi: int, nomor: str, aktif: bool) -> dict[str, Any]:
    with koneksi() as conn:
        lama = conn.execute(
            "SELECT * FROM kursi WHERE id_kursi = ?", (id_kursi,)
        ).fetchone()
        if not lama:
            raise KesalahanBisnis("Kursi tidak ditemukan.")

        nomor_baru = _validasi_nomor_kursi(nomor, id_kursi)
        _cek_nomor_kursi_unik(conn, nomor_baru, id_kursi)

        if nomor_baru != lama["nomor_kursi"]:
            dipakai = conn.execute(
                "SELECT COUNT(*) AS n FROM detail_pemesanan WHERE id_kursi = ?",
                (id_kursi,),
            ).fetchone()["n"]
            if dipakai:
                raise KesalahanBisnis(
                    f"Nomor kursi {lama['nomor_kursi']} tidak dapat diubah karena sudah "
                    f"dipakai pada {dipakai} detail pemesanan. Nonaktifkan kursi ini "
                    "apabila tidak ingin dipakai lagi."
                )

        conn.execute(
            "UPDATE kursi SET nomor_kursi = ?, status_aktif = ? WHERE id_kursi = ?",
            (nomor_baru, 1 if aktif else 0, id_kursi),
        )
        _catat_log(
            conn,
            "UBAH",
            "KURSI",
            nomor_baru,
            f"Mengubah kursi {lama['nomor_kursi']} menjadi {nomor_baru} dengan status "
            f"{'aktif' if aktif else 'nonaktif'}.",
        )
        return dict(
            conn.execute(
                "SELECT * FROM kursi WHERE id_kursi = ?", (id_kursi,)
            ).fetchone()
        )


@_perlu_role("admin")
def hapus_kursi(id_kursi: int) -> None:
    with koneksi() as conn:
        row = conn.execute(
            "SELECT * FROM kursi WHERE id_kursi = ?", (id_kursi,)
        ).fetchone()
        if not row:
            raise KesalahanBisnis("Kursi tidak ditemukan.")
        dipakai = conn.execute(
            "SELECT COUNT(*) AS n FROM detail_pemesanan WHERE id_kursi = ?",
            (id_kursi,),
        ).fetchone()["n"]
        if dipakai:
            raise KesalahanBisnis(
                f"Kursi {row['nomor_kursi']} sudah dipakai pada {dipakai} detail "
                "pemesanan sehingga tidak dapat dihapus. Nonaktifkan kursi saja."
            )
        conn.execute("DELETE FROM kursi WHERE id_kursi = ?", (id_kursi,))
        _catat_log(
            conn,
            "HAPUS",
            "KURSI",
            row["nomor_kursi"],
            f"Menghapus kursi {row['nomor_kursi']}.",
        )


def _kunci_urut_kursi(nomor: str) -> tuple[int, str]:
    angka = re.search(r"([0-9]+)$", nomor or "")
    return (int(angka.group(1)) if angka else 9999, (nomor or "").upper())


def daftar_kursi(hanya_aktif: bool = False) -> list[dict[str, Any]]:
    with koneksi() as conn:
        where = "WHERE k.status_aktif = 1" if hanya_aktif else ""
        rows = conn.execute(
            f"""
            SELECT k.*,
                   COUNT(CASE WHEN p.status_pemesanan = 'aktif'
                              THEN dp.id_detail_pemesanan END) AS total_pemakaian,
                   COUNT(CASE WHEN p.status_pemesanan = 'aktif'
                               AND p.tanggal_keberangkatan >= date('now', 'localtime')
                              THEN 1 END) AS pemakaian_mendatang
            FROM kursi k
            LEFT JOIN detail_pemesanan dp ON dp.id_kursi = k.id_kursi
            LEFT JOIN pemesanan p ON p.id_pemesanan = dp.id_pemesanan
            {where}
            GROUP BY k.id_kursi
            """
        ).fetchall()
        data = [dict(r) for r in rows]
        return sorted(data, key=lambda x: _kunci_urut_kursi(x["nomor_kursi"]))


def kursi_terpakai(
    id_rute: int, tanggal: date | str, jam: time | str
) -> list[dict[str, Any]]:
    tanggal_str = tanggal.isoformat() if isinstance(tanggal, date) else str(tanggal)
    jam_str = jam.strftime("%H:%M") if isinstance(jam, time) else str(jam)
    with koneksi() as conn:
        rows = conn.execute(
            """
            SELECT k.id_kursi, k.nomor_kursi, p.kode_pemesanan, pl.nama_pelanggan
            FROM detail_pemesanan dp
            JOIN pemesanan p ON p.id_pemesanan = dp.id_pemesanan
            JOIN kursi k ON k.id_kursi = dp.id_kursi
            JOIN pelanggan pl ON pl.id_pelanggan = p.id_pelanggan
            WHERE p.id_rute = ? AND p.tanggal_keberangkatan = ?
              AND p.jam_keberangkatan = ? AND p.status_pemesanan = 'aktif'
            """,
            (id_rute, tanggal_str, jam_str),
        ).fetchall()
        return sorted([dict(r) for r in rows], key=lambda x: _kunci_urut_kursi(x["nomor_kursi"]))


def kursi_tersedia(
    id_rute: int, tanggal: date | str, jam: time | str
) -> list[dict[str, Any]]:
    semua = daftar_kursi(hanya_aktif=True)
    terpakai = {k["id_kursi"] for k in kursi_terpakai(id_rute, tanggal, jam)}
    return [k for k in semua if k["id_kursi"] not in terpakai]


# ---------------------------------------------------------------------------
# Pemesanan
# ---------------------------------------------------------------------------


def _parse_tanggal(nilai: date | datetime | str) -> date:
    if isinstance(nilai, datetime):
        return nilai.date()
    if isinstance(nilai, date):
        return nilai
    try:
        return datetime.strptime(str(nilai), "%Y-%m-%d").date()
    except ValueError:
        raise KesalahanBisnis("Format tanggal keberangkatan tidak valid.") from None


def _parse_jam(nilai: time | datetime | str) -> time:
    if isinstance(nilai, datetime):
        return nilai.time().replace(second=0, microsecond=0)
    if isinstance(nilai, time):
        return nilai.replace(second=0, microsecond=0)
    try:
        return datetime.strptime(str(nilai), "%H:%M").time()
    except ValueError:
        raise KesalahanBisnis("Format jam keberangkatan tidak valid.") from None


def _buat_pemesanan_internal(
    conn: sqlite3.Connection,
    id_pelanggan: int,
    id_rute: int,
    tanggal: date | str,
    jam: time | str,
    id_kursi: Sequence[int],
    validasi_waktu: bool = True,
    catat_log: bool = True,
    aktor: str | None = None,
) -> dict[str, Any]:
    tanggal_date = _parse_tanggal(tanggal)
    jam_time = _parse_jam(jam)
    daftar_id = [int(x) for x in id_kursi]

    if not daftar_id:
        raise KesalahanBisnis("Pilih minimal satu kursi untuk pemesanan.")
    if len(set(daftar_id)) != len(daftar_id):
        raise KesalahanBisnis("Kursi yang dipilih tidak boleh sama dalam satu pemesanan.")

    pelanggan = conn.execute(
        "SELECT * FROM pelanggan WHERE id_pelanggan = ?", (id_pelanggan,)
    ).fetchone()
    if not pelanggan:
        raise KesalahanBisnis("Pelanggan belum terdaftar. Pilih atau tambahkan pelanggan dulu.")

    rute = conn.execute(
        "SELECT * FROM rute WHERE id_rute = ?", (id_rute,)
    ).fetchone()
    if not rute:
        raise KesalahanBisnis("Rute tidak ditemukan.")
    if not rute["aktif"]:
        raise KesalahanBisnis(
            f"Rute {rute['kode_rute']} sedang nonaktif sehingga tidak dapat dipesan."
        )

    jadwal = conn.execute(
        "SELECT * FROM jadwal WHERE id_rute = ? AND jam_keberangkatan = ? "
        "AND aktif = 1",
        (id_rute, jam_time.strftime("%H:%M")),
    ).fetchone()
    if not jadwal:
        tersedia = conn.execute(
            "SELECT jam_keberangkatan FROM jadwal WHERE id_rute = ? AND aktif = 1 "
            "ORDER BY urut_keberangkatan",
            (id_rute,),
        ).fetchall()
        daftar_jam = ", ".join(f"{r['jam_keberangkatan']} WIB" for r in tersedia)
        raise KesalahanBisnis(
            f"Jadwal pukul {jam_time.strftime('%H:%M')} WIB tidak tersedia untuk rute "
            f"{rute['kota_asal']} - {rute['kota_tujuan']}. "
            + (f"Pilih salah satu jadwal: {daftar_jam}." if daftar_jam else "")
        )

    keberangkatan = datetime.combine(tanggal_date, jam_time)
    if validasi_waktu and keberangkatan <= datetime.now():
        raise KesalahanBisnis(
            f"Jadwal {keberangkatan.strftime('%d-%m-%Y %H:%M')} sudah terlewati. "
            "Pilih tanggal dan jam keberangkatan yang akan datang."
        )

    placeholders = ",".join("?" for _ in daftar_id)
    kursi_rows = conn.execute(
        f"SELECT * FROM kursi WHERE id_kursi IN ({placeholders})", daftar_id
    ).fetchall()
    if len(kursi_rows) != len(daftar_id):
        raise KesalahanBisnis("Ada kursi yang tidak ditemukan di database.")
    nonaktif = [r["nomor_kursi"] for r in kursi_rows if not r["status_aktif"]]
    if nonaktif:
        raise KesalahanBisnis(
            "Kursi berikut sedang nonaktif dan tidak dapat dipilih: "
            + ", ".join(sorted(nonaktif, key=_kunci_urut_kursi))
            + "."
        )

    terpakai = conn.execute(
        f"""
        SELECT k.nomor_kursi
        FROM detail_pemesanan dp
        JOIN pemesanan p ON p.id_pemesanan = dp.id_pemesanan
        JOIN kursi k ON k.id_kursi = dp.id_kursi
        WHERE p.id_rute = ? AND p.tanggal_keberangkatan = ?
          AND p.jam_keberangkatan = ? AND p.status_pemesanan = 'aktif'
          AND dp.id_kursi IN ({placeholders})
        """,
        [id_rute, tanggal_date.isoformat(), jam_time.strftime("%H:%M"), *daftar_id],
    ).fetchall()
    if terpakai:
        nomor = ", ".join(sorted((r["nomor_kursi"] for r in terpakai), key=_kunci_urut_kursi))
        raise KesalahanBisnis(
            f"Kursi {nomor} sudah dipesan pada rute, tanggal, dan jam tersebut. "
            "Silakan pilih kursi lain."
        )

    harga = int(rute["harga_tiket"])
    jumlah = len(daftar_id)
    total = harga * jumlah
    kode = _kode_berikutnya(conn, "pemesanan", "PSN")

    cur = conn.execute(
        """
        INSERT INTO pemesanan
            (kode_pemesanan, id_pelanggan, id_rute, tanggal_keberangkatan,
             jam_keberangkatan, jumlah_pesan_tiket, harga_saat_pemesanan, total_harga,
             dibuat_oleh)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            kode,
            id_pelanggan,
            id_rute,
            tanggal_date.isoformat(),
            jam_time.strftime("%H:%M"),
            jumlah,
            harga,
            total,
            aktor,
        ),
    )
    id_pemesanan = int(cur.lastrowid)

    for kid in daftar_id:
        conn.execute(
            "INSERT INTO detail_pemesanan (id_pemesanan, id_kursi, harga_satuan) "
            "VALUES (?, ?, ?)",
            (id_pemesanan, kid, harga),
        )

    if catat_log:
        _catat_log(
            conn,
            "TAMBAH",
            "PEMESANAN",
            kode,
            f"Pemesanan {kode} untuk {pelanggan['nama_pelanggan']} rute "
            f"{rute['kota_asal']} - {rute['kota_tujuan']} "
            f"({jadwal['kode_jadwal']}) tanggal "
            f"{tanggal_date.strftime('%d-%m-%Y')} pukul {jam_time.strftime('%H:%M')} "
            f"sebanyak {jumlah} tiket.",
            aktor=aktor,
        )

    return _ambil_detail_pemesanan(conn, id_pemesanan)


def buat_pemesanan(
    id_pelanggan: int,
    id_rute: int,
    tanggal: date | str,
    jam: time | str,
    id_kursi: Sequence[int],
    aktor: str | None = None,
    id_user: int | None = None,
) -> dict[str, Any]:
    konteks = _KONTEKS_AKTOR.get()
    if konteks is None or konteks[0] not in ("admin", "pelanggan"):
        raise KesalahanBisnis("Akses ditolak: hanya Admin atau Pelanggan yang dapat memesan.")
    if konteks[0] == "pelanggan":
        _wajib_pelanggan_sesi(id_user)
    with koneksi() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if id_user is not None:
            pemilik = conn.execute(
                "SELECT id_pelanggan FROM pengguna WHERE id_user = ? "
                "AND role = 'pelanggan' AND aktif = 1 AND disetujui = 1",
                (id_user,),
            ).fetchone()
            if not pemilik or pemilik["id_pelanggan"] != id_pelanggan:
                raise KesalahanBisnis(
                    "Pelanggan hanya dapat memesan menggunakan profil miliknya."
                )
        return _buat_pemesanan_internal(
            conn, id_pelanggan, id_rute, tanggal, jam, id_kursi, aktor=aktor
        )


def _ambil_detail_pemesanan(
    conn: sqlite3.Connection, id_pemesanan: int
) -> dict[str, Any]:
    row = conn.execute(
        """
        SELECT p.*,
               pl.kode_pelanggan, pl.nama_pelanggan, pl.nomor_telepon,
               r.kode_rute, r.kota_asal, r.kota_tujuan,
               r.harga_tiket AS harga_tiket_saat_ini, r.aktif AS rute_aktif,
               j.kode_jadwal, j.urut_keberangkatan
        FROM pemesanan p
        JOIN pelanggan pl ON pl.id_pelanggan = p.id_pelanggan
        JOIN rute r ON r.id_rute = p.id_rute
        LEFT JOIN jadwal j ON j.id_rute = p.id_rute
                           AND j.jam_keberangkatan = p.jam_keberangkatan
        WHERE p.id_pemesanan = ?
        """,
        (id_pemesanan,),
    ).fetchone()
    if not row:
        raise KesalahanBisnis("Pemesanan tidak ditemukan.")
    data = dict(row)
    kursi_rows = conn.execute(
        """
        SELECT k.id_kursi, k.nomor_kursi, dp.harga_satuan
        FROM detail_pemesanan dp
        JOIN kursi k ON k.id_kursi = dp.id_kursi
        WHERE dp.id_pemesanan = ?
        """,
        (id_pemesanan,),
    ).fetchall()
    data["kursi"] = sorted([dict(r) for r in kursi_rows], key=lambda x: _kunci_urut_kursi(x["nomor_kursi"]))
    data["nomor_kursi"] = ", ".join(k["nomor_kursi"] for k in data["kursi"])
    return data


def ambil_pemesanan(
    id_pemesanan: int, id_pelanggan: int | None = None
) -> dict[str, Any]:
    with koneksi() as conn:
        if id_pelanggan is not None:
            owned = conn.execute(
                "SELECT 1 FROM pemesanan WHERE id_pemesanan = ? AND id_pelanggan = ?",
                (id_pemesanan, id_pelanggan),
            ).fetchone()
            if not owned:
                raise KesalahanBisnis("Pemesanan tidak ditemukan.")
        return _ambil_detail_pemesanan(conn, id_pemesanan)


def daftar_pemesanan(
    cari: str = "",
    id_rute: int | None = None,
    status: str | None = None,
    tanggal_dari: date | str | None = None,
    tanggal_sampai: date | str | None = None,
    batas: int | None = None,
    id_pelanggan: int | None = None,
) -> list[dict[str, Any]]:
    kondisi: list[str] = []
    params: list[Any] = []

    if cari.strip():
        pola = f"%{cari.strip()}%"
        kondisi.append(
            """(
                p.kode_pemesanan LIKE ? OR pl.kode_pelanggan LIKE ?
                OR pl.nama_pelanggan LIKE ? OR pl.nomor_telepon LIKE ?
                OR r.kode_rute LIKE ? OR r.kota_asal LIKE ? OR r.kota_tujuan LIKE ?
                OR j.kode_jadwal LIKE ?
                OR EXISTS (
                    SELECT 1 FROM detail_pemesanan dx
                    JOIN kursi kx ON kx.id_kursi = dx.id_kursi
                    WHERE dx.id_pemesanan = p.id_pemesanan
                      AND kx.nomor_kursi LIKE ?
                )
            )"""
        )
        params.extend([pola] * 9)
    if id_rute is not None:
        kondisi.append("p.id_rute = ?")
        params.append(id_rute)
    if id_pelanggan is not None:
        kondisi.append("p.id_pelanggan = ?")
        params.append(id_pelanggan)
    if status is not None:
        if status not in ("aktif", "batal"):
            raise KesalahanBisnis("Filter status pemesanan tidak valid.")
        kondisi.append("p.status_pemesanan = ?")
        params.append(status)
    if tanggal_dari:
        kondisi.append("p.tanggal_keberangkatan >= ?")
        params.append(
            tanggal_dari.isoformat() if isinstance(tanggal_dari, date) else str(tanggal_dari)
        )
    if tanggal_sampai:
        kondisi.append("p.tanggal_keberangkatan <= ?")
        params.append(
            tanggal_sampai.isoformat() if isinstance(tanggal_sampai, date) else str(tanggal_sampai)
        )

    where = f"WHERE {' AND '.join(kondisi)}" if kondisi else ""
    limit = f"LIMIT {int(batas)}" if batas else ""

    with koneksi() as conn:
        rows = conn.execute(
            f"""
            SELECT p.*, pl.kode_pelanggan, pl.nama_pelanggan, pl.nomor_telepon,
                   r.kode_rute, r.kota_asal, r.kota_tujuan,
                   j.kode_jadwal, j.urut_keberangkatan
            FROM pemesanan p
            JOIN pelanggan pl ON pl.id_pelanggan = p.id_pelanggan
            JOIN rute r ON r.id_rute = p.id_rute
            LEFT JOIN jadwal j ON j.id_rute = p.id_rute
                               AND j.jam_keberangkatan = p.jam_keberangkatan
            {where}
            ORDER BY p.tanggal_keberangkatan ASC, p.jam_keberangkatan ASC,
                     p.id_pemesanan DESC
            {limit}
            """,
            params,
        ).fetchall()
        data: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            kursi_rows = conn.execute(
                """
                SELECT k.nomor_kursi
                FROM detail_pemesanan dp
                JOIN kursi k ON k.id_kursi = dp.id_kursi
                WHERE dp.id_pemesanan = ?
                """,
                (item["id_pemesanan"],),
            ).fetchall()
            nomor = sorted((r["nomor_kursi"] for r in kursi_rows), key=_kunci_urut_kursi)
            item["nomor_kursi"] = ", ".join(nomor)
            data.append(item)
        return data


def batalkan_pemesanan(
    id_pemesanan: int,
    alasan: str,
    aktor: str | None = None,
    id_user: int | None = None,
) -> dict[str, Any]:
    aktor_sesi = _KONTEKS_AKTOR.get()
    if aktor_sesi is None or aktor_sesi[0] not in ("admin", "pelanggan"):
        raise KesalahanBisnis("Akses ditolak: role tidak diizinkan membatalkan pemesanan.")
    if aktor_sesi[0] == "pelanggan":
        _wajib_pelanggan_sesi(id_user)
    with koneksi() as conn:
        alasan = alasan.strip()
        if len(alasan) < 3:
            raise KesalahanBisnis("Alasan pembatalan minimal 3 karakter.")
        if len(alasan) > 500:
            raise KesalahanBisnis("Alasan pembatalan maksimal 500 karakter.")
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            """
            SELECT p.*, pl.nama_pelanggan, r.kota_asal, r.kota_tujuan,
                   j.kode_jadwal
            FROM pemesanan p
            JOIN pelanggan pl ON pl.id_pelanggan = p.id_pelanggan
            JOIN rute r ON r.id_rute = p.id_rute
            LEFT JOIN jadwal j ON j.id_rute = p.id_rute
                               AND j.jam_keberangkatan = p.jam_keberangkatan
            WHERE p.id_pemesanan = ?
            """,
            (id_pemesanan,),
        ).fetchone()
        if not row:
            raise KesalahanBisnis(
                "Pemesanan tidak ditemukan."
            )
        if id_user is not None:
            pemilik = conn.execute(
                "SELECT id_pelanggan FROM pengguna WHERE id_user = ? "
                "AND role = 'pelanggan' AND aktif = 1 AND disetujui = 1",
                (id_user,),
            ).fetchone()
            if not pemilik or pemilik["id_pelanggan"] != row["id_pelanggan"]:
                raise KesalahanBisnis("Pemesanan ini bukan milik akun Anda.")
            waktu_berangkat = datetime.strptime(
                f"{row['tanggal_keberangkatan']} {row['jam_keberangkatan']}",
                "%Y-%m-%d %H:%M",
            )
            if waktu_berangkat <= datetime.now():
                raise KesalahanBisnis(
                    "Pemesanan hanya dapat dibatalkan sebelum waktu keberangkatan."
                )
        if row["status_pemesanan"] == "batal":
            raise KesalahanBisnis("Pemesanan ini sudah dibatalkan sebelumnya.")
        kursi_rows = conn.execute(
            """
            SELECT k.nomor_kursi FROM detail_pemesanan dp
            JOIN kursi k ON k.id_kursi = dp.id_kursi
            WHERE dp.id_pemesanan = ?
            """,
            (id_pemesanan,),
        ).fetchall()
        nomor = sorted((r["nomor_kursi"] for r in kursi_rows), key=_kunci_urut_kursi)
        data = dict(row)
        data["nomor_kursi"] = ", ".join(nomor)
        data["status_pemesanan"] = "batal"
        data["dibatalkan_oleh"] = aktor
        data["dibatalkan_pada"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        data["alasan_pembatalan"] = alasan

        conn.execute(
            "UPDATE pemesanan SET status_pemesanan = 'batal', dibatalkan_oleh = ?, "
            "dibatalkan_pada = ?, alasan_pembatalan = ? "
            "WHERE id_pemesanan = ?",
            (aktor, data["dibatalkan_pada"], alasan, id_pemesanan),
        )
        _catat_log(
            conn,
            "BATAL",
            "PEMESANAN",
            row["kode_pemesanan"],
            f"Membatalkan pemesanan {row['kode_pemesanan']} milik "
            f"{row['nama_pelanggan']} rute {row['kota_asal']} - {row['kota_tujuan']} "
            f"({row['kode_jadwal'] or '-'}) "
            f"tanggal {row['tanggal_keberangkatan']} pukul {row['jam_keberangkatan']} "
            f"kursi {data['nomor_kursi']}. Kursi dikembalikan ke status tersedia. "
            f"Alasan pembatalan: {alasan}. "
            "Pengembalian dana dilakukan di luar sistem.",
            aktor=aktor,
        )
        return data


# ---------------------------------------------------------------------------
# Ringkasan dashboard & log
# ---------------------------------------------------------------------------


def ringkasan_dashboard() -> dict[str, Any]:
    with koneksi() as conn:
        def scalar(query: str, params: Iterable[Any] = ()) -> int:
            row = conn.execute(query, tuple(params)).fetchone()
            return int(row[0] or 0)

        hari_ini = date.today().isoformat()
        tujuh_hari = (date.today() + timedelta(days=7)).isoformat()

        total_pelanggan = scalar("SELECT COUNT(*) FROM pelanggan")
        total_rute = scalar("SELECT COUNT(*) FROM rute")
        rute_aktif = scalar("SELECT COUNT(*) FROM rute WHERE aktif = 1")
        total_jadwal = scalar("SELECT COUNT(*) FROM jadwal")
        jadwal_aktif = scalar("SELECT COUNT(*) FROM jadwal WHERE aktif = 1")
        total_kursi = scalar("SELECT COUNT(*) FROM kursi")
        kursi_aktif = scalar("SELECT COUNT(*) FROM kursi WHERE status_aktif = 1")
        total_pemesanan = scalar(
            "SELECT COUNT(*) FROM pemesanan WHERE status_pemesanan = 'aktif'"
        )
        total_tiket = scalar(
            "SELECT COALESCE(SUM(jumlah_pesan_tiket), 0) FROM pemesanan "
            "WHERE status_pemesanan = 'aktif'"
        )
        total_pendapatan = scalar(
            "SELECT COALESCE(SUM(total_harga), 0) FROM pemesanan "
            "WHERE status_pemesanan = 'aktif'"
        )
        pemesanan_hari_ini = scalar(
            "SELECT COUNT(*) FROM pemesanan WHERE status_pemesanan = 'aktif' "
            "AND tanggal_keberangkatan = ?",
            (hari_ini,),
        )
        tiket_hari_ini = scalar(
            "SELECT COALESCE(SUM(jumlah_pesan_tiket), 0) FROM pemesanan "
            "WHERE status_pemesanan = 'aktif' AND tanggal_keberangkatan = ?",
            (hari_ini,),
        )
        pemesanan_7_hari = scalar(
            "SELECT COUNT(*) FROM pemesanan WHERE status_pemesanan = 'aktif' "
            "AND tanggal_keberangkatan BETWEEN ? AND ?",
            (hari_ini, tujuh_hari),
        )
        tiket_7_hari = scalar(
            "SELECT COALESCE(SUM(jumlah_pesan_tiket), 0) FROM pemesanan "
            "WHERE status_pemesanan = 'aktif' "
            "AND tanggal_keberangkatan BETWEEN ? AND ?",
            (hari_ini, tujuh_hari),
        )
        jadwal_mendatang = scalar(
            "SELECT COUNT(*) FROM (SELECT DISTINCT id_rute, tanggal_keberangkatan, "
            "jam_keberangkatan FROM pemesanan WHERE status_pemesanan = 'aktif' "
            "AND tanggal_keberangkatan >= ?)",
            (hari_ini,),
        )

        rata_rata = int(total_pendapatan / total_pemesanan) if total_pemesanan else 0
        return {
            "total_pelanggan": total_pelanggan,
            "total_rute": total_rute,
            "rute_aktif": rute_aktif,
            "total_jadwal": total_jadwal,
            "jadwal_aktif": jadwal_aktif,
            "total_kursi": total_kursi,
            "kursi_aktif": kursi_aktif,
            "total_pemesanan": total_pemesanan,
            "total_tiket": total_tiket,
            "total_pendapatan": total_pendapatan,
            "pemesanan_hari_ini": pemesanan_hari_ini,
            "tiket_hari_ini": tiket_hari_ini,
            "pemesanan_7_hari": pemesanan_7_hari,
            "tiket_7_hari": tiket_7_hari,
            "jadwal_mendatang": jadwal_mendatang,
            "rata_rata_transaksi": rata_rata,
        }


def ringkasan_periode(tanggal_dari: date, tanggal_sampai: date) -> dict[str, Any]:
    """Hitung KPI transaksi aktif untuk rentang tanggal dibuatnya transaksi."""
    if tanggal_sampai < tanggal_dari:
        raise KesalahanBisnis("Tanggal awal tidak boleh setelah tanggal akhir.")

    with koneksi() as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS jumlah_transaksi,
                COALESCE(SUM(jumlah_pesan_tiket), 0) AS jumlah_tiket,
                COALESCE(SUM(total_harga), 0) AS pendapatan
            FROM pemesanan
            WHERE status_pemesanan = 'aktif'
              AND substr(dibuat_pada, 1, 10) BETWEEN ? AND ?
            """,
            (tanggal_dari.isoformat(), tanggal_sampai.isoformat()),
        ).fetchone()
        rute_rows = conn.execute(
            """
            SELECT r.kode_rute,
                   r.kota_asal || ' - ' || r.kota_tujuan AS rute,
                   COUNT(p.id_pemesanan) AS jumlah_transaksi,
                   COALESCE(SUM(p.jumlah_pesan_tiket), 0) AS jumlah_tiket,
                   COALESCE(SUM(p.total_harga), 0) AS pendapatan
            FROM pemesanan p
            JOIN rute r ON r.id_rute = p.id_rute
            WHERE p.status_pemesanan = 'aktif'
              AND substr(p.dibuat_pada, 1, 10) BETWEEN ? AND ?
            GROUP BY r.id_rute
            ORDER BY jumlah_tiket DESC, pendapatan DESC, r.kode_rute
            """,
            (tanggal_dari.isoformat(), tanggal_sampai.isoformat()),
        ).fetchall()

        jumlah_transaksi = int(row["jumlah_transaksi"] or 0)
        pendapatan = int(row["pendapatan"] or 0)
        rata_rata = int(pendapatan / jumlah_transaksi) if jumlah_transaksi else 0
        return {
            "jumlah_transaksi": jumlah_transaksi,
            "jumlah_tiket": int(row["jumlah_tiket"] or 0),
            "pendapatan": pendapatan,
            "rata_rata_transaksi": rata_rata,
            "rute": [dict(item) for item in rute_rows],
        }


def prioritas_keberangkatan(hari: int = 7, limit: int = 5) -> list[dict[str, Any]]:
    """Daftar seluruh jadwal aktif dekat, termasuk yang belum memiliki pesanan."""
    hari_ini = date.today().isoformat()
    tanggal_akhir = (date.today() + timedelta(days=hari)).isoformat()
    with koneksi() as conn:
        kapasitas = int(
            conn.execute(
                "SELECT COUNT(*) FROM kursi WHERE status_aktif = 1"
            ).fetchone()[0]
        )
        rows = conn.execute(
            """
            WITH RECURSIVE tanggal(tanggal_keberangkatan) AS (
                SELECT ?
                UNION ALL
                SELECT date(tanggal_keberangkatan, '+1 day')
                FROM tanggal
                WHERE tanggal_keberangkatan < ?
            )
            SELECT r.id_rute, tanggal.tanggal_keberangkatan,
                   j.jam_keberangkatan,
                   r.kode_rute, r.kota_asal, r.kota_tujuan,
                   j.kode_jadwal,
                   COALESCE(SUM(p.jumlah_pesan_tiket), 0) AS tiket_terjual,
                   COUNT(DISTINCT p.id_pemesanan) AS jumlah_transaksi
            FROM rute r
            JOIN jadwal j ON j.id_rute = r.id_rute AND j.aktif = 1
            CROSS JOIN tanggal
            LEFT JOIN pemesanan p
                   ON p.id_rute = r.id_rute
                  AND p.tanggal_keberangkatan = tanggal.tanggal_keberangkatan
                  AND p.jam_keberangkatan = j.jam_keberangkatan
                  AND p.status_pemesanan = 'aktif'
            WHERE r.aktif = 1
            GROUP BY r.id_rute, tanggal.tanggal_keberangkatan, j.id_jadwal
            ORDER BY tiket_terjual ASC, tanggal.tanggal_keberangkatan ASC,
                     j.jam_keberangkatan ASC, r.kode_rute ASC
            LIMIT ?
            """,
            (hari_ini, tanggal_akhir, limit),
        ).fetchall()
        prioritas = []
        for row in rows:
            item = dict(row)
            item["kapasitas"] = kapasitas
            item["kursi_kosong"] = max(kapasitas - int(item["tiket_terjual"]), 0)
            prioritas.append(item)
        return prioritas


def rute_terpopuler(limit: int = 5) -> list[dict[str, Any]]:
    with koneksi() as conn:
        rows = conn.execute(
            """
            SELECT r.kode_rute, r.kota_asal || ' - ' || r.kota_tujuan AS rute,
                   COUNT(p.id_pemesanan) AS jumlah_pemesanan,
                   COALESCE(SUM(p.jumlah_pesan_tiket), 0) AS jumlah_tiket,
                   COALESCE(SUM(p.total_harga), 0) AS pendapatan
            FROM rute r
            JOIN pemesanan p ON p.id_rute = r.id_rute
                             AND p.status_pemesanan = 'aktif'
            GROUP BY r.id_rute
            ORDER BY jumlah_tiket DESC, pendapatan DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def keberangkatan_mendatang(limit: int = 6) -> list[dict[str, Any]]:
    with koneksi() as conn:
        rows = conn.execute(
            """
            SELECT p.id_rute, p.tanggal_keberangkatan, p.jam_keberangkatan,
                   r.kode_rute, r.kota_asal, r.kota_tujuan, r.harga_tiket,
                   j.kode_jadwal, j.urut_keberangkatan,
                   COUNT(DISTINCT p.id_pemesanan) AS jumlah_pemesanan,
                   SUM(p.jumlah_pesan_tiket) AS tiket_terjual
            FROM pemesanan p
            JOIN rute r ON r.id_rute = p.id_rute
            LEFT JOIN jadwal j ON j.id_rute = p.id_rute
                               AND j.jam_keberangkatan = p.jam_keberangkatan
            WHERE p.status_pemesanan = 'aktif'
              AND p.tanggal_keberangkatan >= date('now', 'localtime')
            GROUP BY p.id_rute, p.tanggal_keberangkatan, p.jam_keberangkatan
            ORDER BY p.tanggal_keberangkatan ASC, p.jam_keberangkatan ASC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def pemesanan_terbaru(limit: int = 6) -> list[dict[str, Any]]:
    with koneksi() as conn:
        rows = conn.execute(
            """
            SELECT p.*, pl.kode_pelanggan, pl.nama_pelanggan, pl.nomor_telepon,
                   r.kode_rute, r.kota_asal, r.kota_tujuan,
                   j.kode_jadwal
            FROM pemesanan p
            JOIN pelanggan pl ON pl.id_pelanggan = p.id_pelanggan
            JOIN rute r ON r.id_rute = p.id_rute
            LEFT JOIN jadwal j ON j.id_rute = p.id_rute
                               AND j.jam_keberangkatan = p.jam_keberangkatan
            ORDER BY p.dibuat_pada DESC, p.id_pemesanan DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        data: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            kursi_rows = conn.execute(
                """
                SELECT k.nomor_kursi
                FROM detail_pemesanan dp
                JOIN kursi k ON k.id_kursi = dp.id_kursi
                WHERE dp.id_pemesanan = ?
                """,
                (item["id_pemesanan"],),
            ).fetchall()
            nomor = sorted((r["nomor_kursi"] for r in kursi_rows), key=_kunci_urut_kursi)
            item["nomor_kursi"] = ", ".join(nomor)
            data.append(item)
        return data


def pendapatan_per_tanggal(limit: int = 10) -> list[dict[str, Any]]:
    with koneksi() as conn:
        rows = conn.execute(
            """
            SELECT tanggal_keberangkatan,
                   COALESCE(SUM(total_harga), 0) AS pendapatan,
                   COALESCE(SUM(jumlah_pesan_tiket), 0) AS tiket
            FROM pemesanan
            WHERE status_pemesanan = 'aktif'
            GROUP BY tanggal_keberangkatan
            ORDER BY tanggal_keberangkatan DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]


def jadwal_padat(limit: int = 5) -> list[dict[str, Any]]:
    """Jadwal dengan okupansi kursi tertinggi (kursi aktif dipakai sebagai basis)."""
    with koneksi() as conn:
        kapasitas = conn.execute(
            "SELECT COUNT(*) AS n FROM kursi WHERE status_aktif = 1"
        ).fetchone()["n"]
        rows = conn.execute(
            """
            SELECT p.id_rute, p.tanggal_keberangkatan, p.jam_keberangkatan,
                   r.kode_rute, r.kota_asal, r.kota_tujuan,
                   j.kode_jadwal, j.urut_keberangkatan,
                   SUM(p.jumlah_pesan_tiket) AS tiket
            FROM pemesanan p
            JOIN rute r ON r.id_rute = p.id_rute
            LEFT JOIN jadwal j ON j.id_rute = p.id_rute
                               AND j.jam_keberangkatan = p.jam_keberangkatan
            WHERE p.status_pemesanan = 'aktif'
              AND p.tanggal_keberangkatan >= date('now', 'localtime')
            GROUP BY p.id_rute, p.tanggal_keberangkatan, p.jam_keberangkatan
            ORDER BY tiket DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        hasil = []
        for row in rows:
            item = dict(row)
            item["kapasitas"] = kapasitas
            item["persentase"] = (
                min(100, round(item["tiket"] / kapasitas * 100)) if kapasitas else 0
            )
            hasil.append(item)
        return hasil


def daftar_log(
    cari: str = "", entitas: str | None = None, batas: int = 200
) -> list[dict[str, Any]]:
    kondisi: list[str] = []
    params: list[Any] = []
    if cari.strip():
        pola = f"%{cari.strip()}%"
        kondisi.append(
            "(referensi LIKE ? OR aktor LIKE ? OR keterangan LIKE ? "
            "OR aksi LIKE ? OR entitas LIKE ?)"
        )
        params.extend([pola, pola, pola, pola, pola])
    if entitas:
        kondisi.append("entitas = ?")
        params.append(entitas)
    where = f"WHERE {' AND '.join(kondisi)}" if kondisi else ""
    with koneksi() as conn:
        rows = conn.execute(
            f"SELECT * FROM log_aktivitas {where} ORDER BY id_log DESC LIMIT ?",
            [*params, int(batas)],
        ).fetchall()
        return [dict(r) for r in rows]
