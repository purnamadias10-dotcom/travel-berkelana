"""Pengujian autentikasi: hashing bcrypt, sesi login, dan CRUD pengguna.

Jalankan dari folder proyek:
    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

_TMP = tempfile.TemporaryDirectory()
os.environ.setdefault("BERKELANA_DB", str(Path(_TMP.name) / "berkelana_auth_test.db"))

import auth  # noqa: E402  (environment harus diset sebelum import)
import database as db  # noqa: E402


class BasisUji(unittest.TestCase):
    def setUp(self) -> None:
        self._env_asli = os.environ.get("BERKELANA_DB")
        os.environ["BERKELANA_DB"] = str(Path(_TMP.name) / f"auth_{self.id()}.db")
        path = Path(os.environ["BERKELANA_DB"])
        for suffix in ("", "-wal", "-shm"):
            berkas = Path(str(path) + suffix)
            if berkas.exists():
                berkas.unlink()
        db.init_db(seed=False)
        self._konteks = db.konteks_otorisasi("admin", None)
        self._konteks.__enter__()

        self.session: dict = {}
        self._st_asli = auth.st
        auth.st = SimpleNamespace(session_state=self.session)

    def tearDown(self) -> None:
        auth.st = self._st_asli
        self._konteks.__exit__(None, None, None)
        if self._env_asli is None:
            os.environ.pop("BERKELANA_DB", None)
        else:
            os.environ["BERKELANA_DB"] = self._env_asli

    def akun(self, username: str = "athifah", password: str = "rahasia123") -> dict:
        return auth.buat_akun(username, password)


class UjiHashing(unittest.TestCase):
    def test_hash_tidak_sama_dengan_password(self) -> None:
        hash_pw = auth.hash_password("rahasia123")
        self.assertNotIn("rahasia123", hash_pw)
        self.assertTrue(hash_pw.startswith("$2b$"))

    def test_salt_acak_menghasilkan_hash_berbeda(self) -> None:
        self.assertNotEqual(
            auth.hash_password("rahasia123"),
            auth.hash_password("rahasia123"),
        )

    def test_verify_password(self) -> None:
        hash_pw = auth.hash_password("rahasia123")
        self.assertTrue(auth.verify_password("rahasia123", hash_pw))
        self.assertFalse(auth.verify_password("rahasiaSalah", hash_pw))

    def test_verify_password_hash_rusak_tidak_melempar(self) -> None:
        self.assertFalse(auth.verify_password("rahasia123", "bukan-hash"))

    def test_tolak_password_terlalu_pendek(self) -> None:
        with self.assertRaises(auth.KesalahanAutentikasi):
            auth.hash_password("pendek1")

    def test_tolak_password_lebih_dari_72_byte(self) -> None:
        with self.assertRaises(auth.KesalahanAutentikasi):
            auth.hash_password("a" * 73)


class UjiPengguna(BasisUji):
    def test_setup_owner_lalu_admin_awal_hanya_sekali(self) -> None:
        owner = db.buat_owner_awal("owner", auth.hash_password("rahasia123"))
        with db.konteks_otorisasi("pemilik", owner["id_user"]):
            admin = auth.buat_admin_awal(
                owner["id_user"], "admin1", "rahasia456"
            )
        self.assertEqual(owner["role"], "pemilik")
        self.assertEqual(admin["role"], "admin")
        with db.konteks_otorisasi("pemilik", owner["id_user"]):
            with self.assertRaises(db.KesalahanBisnis):
                auth.buat_admin_awal(owner["id_user"], "admin2", "rahasia789")

    def test_setup_owner_menggunakan_secret_dari_environment(self) -> None:
        env_lama = os.environ.get("BERKELANA_OWNER_SETUP_CODE")
        os.environ["BERKELANA_OWNER_SETUP_CODE"] = "kode-rahasia-test"
        try:
            with self.assertRaises(auth.KesalahanAutentikasi):
                auth.buat_owner_awal("salah", "owner", "rahasia123")
            owner = auth.buat_owner_awal(
                "kode-rahasia-test", "owner", "rahasia123"
            )
            self.assertEqual(owner["role"], "pemilik")
        finally:
            if env_lama is None:
                os.environ.pop("BERKELANA_OWNER_SETUP_CODE", None)
            else:
                os.environ["BERKELANA_OWNER_SETUP_CODE"] = env_lama

    def test_tolak_role_tidak_valid(self) -> None:
        with self.assertRaises(db.KesalahanBisnis):
            auth.buat_akun("diza", "rahasia456", "operator")

    def test_pendaftaran_mandiri_menunggu_persetujuan_admin(self) -> None:
        self.akun("admin1")
        pending = auth.daftar_mandiri(
            "pelanggan1", "rahasia456", "Siti Aminah", "081298765432"
        )
        self.assertEqual(pending["role"], "pelanggan")
        self.assertFalse(pending["disetujui"])
        with self.assertRaisesRegex(
            auth.KesalahanAutentikasi, "menunggu persetujuan Admin"
        ):
            auth.login("pelanggan1", "rahasia456")
        self.assertFalse(auth.sudah_login())

        disetujui = db.setujui_pengguna(
            pending["id_user"],
            aktor="admin1",
            role="pelanggan",
        )
        self.assertTrue(disetujui["disetujui"])
        self.assertEqual(disetujui["role"], "pelanggan")
        self.assertIsNotNone(disetujui["id_pelanggan"])
        auth.login("pelanggan1", "rahasia456")
        self.assertEqual(auth.role_sekarang(), "pelanggan")
        log_setuju = next(
            log for log in db.daftar_log(entitas="PENGGUNA")
            if log["aksi"] == "SETUJUI"
        )
        self.assertEqual(log_setuju["aktor"], "admin1")

    def test_satu_profil_pelanggan_tidak_boleh_dipakai_banyak_akun(self) -> None:
        db.tambah_pelanggan("Andi Pratama", "081234567890")
        akun = auth.daftar_mandiri(
            "andi1", "rahasia456", "Andi Pratama", "081234567890"
        )
        db.setujui_pengguna(akun["id_user"])
        with self.assertRaisesRegex(db.KesalahanBisnis, "sudah terhubung"):
            auth.daftar_mandiri(
                "andi2", "rahasia789", "Andi Pratama", "081234567890"
            )

    def test_ubah_role_pengguna(self) -> None:
        pengguna = self.akun("athifah")
        auth.buat_akun("diza", "rahasia456", "admin")
        berubah = db.atur_role_pengguna(pengguna["id_user"], "pemilik")
        self.assertEqual(berubah["role"], "pemilik")

    def test_admin_aktif_terakhir_tidak_bisa_turun_role(self) -> None:
        pengguna = self.akun("athifah")
        with self.assertRaises(db.KesalahanBisnis):
            db.atur_role_pengguna(pengguna["id_user"], "pemilik")

    def test_migrasi_role_supervisor_lama_ke_pemilik(self) -> None:
        self.akun("athifah")
        pemilik = auth.buat_akun("diza", "rahasia456", "pemilik")
        with db.koneksi() as conn:
            conn.execute("ALTER TABLE pengguna RENAME TO pengguna_baru")
            conn.execute(
                """
                CREATE TABLE pengguna (
                    id_user INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'admin'
                        CHECK (role IN ('admin', 'petugas', 'supervisor')),
                    aktif INTEGER NOT NULL DEFAULT 1,
                    dibuat_pada TEXT NOT NULL,
                    login_terakhir TEXT
                )
                """
            )
            conn.execute(
                """
                INSERT INTO pengguna
                    (id_user, username, password_hash, role, aktif, dibuat_pada,
                     login_terakhir)
                SELECT id_user, username, password_hash,
                       CASE WHEN id_user = ? THEN 'supervisor' ELSE role END,
                       aktif, dibuat_pada, login_terakhir
                FROM pengguna_baru
                """,
                (pemilik["id_user"],),
            )
            conn.execute(
                """
                INSERT INTO pengguna
                    (username, password_hash, role, aktif, dibuat_pada)
                VALUES ('petugas_lama', 'hash-lama', 'petugas', 1, '2024-01-01')
                """
            )
            conn.execute("DROP TABLE pengguna_baru")
        db.init_db(seed=False)
        self.assertEqual(db.ambil_pengguna(pemilik["id_user"])["role"], "pemilik")
        self.assertTrue(db.ambil_pengguna(pemilik["id_user"])["disetujui"])
        self.assertEqual(db.cari_pengguna("petugas_lama")["role"], "admin")

    def test_buat_akun_hash_password(self) -> None:
        pengguna = self.akun()
        tersimpan = db.cari_pengguna("athifah")
        self.assertIsNotNone(tersimpan)
        self.assertNotEqual(tersimpan["password_hash"], "rahasia123")
        self.assertTrue(auth.verify_password("rahasia123", tersimpan["password_hash"]))
        self.assertEqual(pengguna["username"], "athifah")

    def test_tolak_username_ganda_serta_huruf_besar(self) -> None:
        self.akun()
        with self.assertRaises(db.KesalahanBisnis):
            self.akun(username="ATHIFAH")

    def test_tolak_username_pola_terlarang(self) -> None:
        for username in ("ab", "spasi username", "nama@domai"):
            with self.assertRaises(db.KesalahanBisnis):
                self.akun(username=username)

    def test_ganti_password_mengubah_hash(self) -> None:
        pengguna = self.akun()
        with db.konteks_otorisasi("admin", pengguna["id_user"]):
            auth.ganti_password(pengguna["id_user"], "rahasia123", "rahasia456")
        tersimpan = db.ambil_pengguna(pengguna["id_user"])
        self.assertTrue(auth.verify_password("rahasia456", tersimpan["password_hash"]))
        self.assertFalse(auth.verify_password("rahasia123", tersimpan["password_hash"]))

    def test_ganti_password_menolak_password_lama_salah(self) -> None:
        pengguna = self.akun()
        with db.konteks_otorisasi("admin", pengguna["id_user"]):
            with self.assertRaises(auth.KesalahanAutentikasi):
                auth.ganti_password(pengguna["id_user"], "salahbanget", "rahasia456")

    def test_ganti_password_menolak_password_baru_sama_lama(self) -> None:
        pengguna = self.akun()
        with db.konteks_otorisasi("admin", pengguna["id_user"]):
            with self.assertRaises(auth.KesalahanAutentikasi):
                auth.ganti_password(pengguna["id_user"], "rahasia123", "rahasia123")

    def test_akun_terakhir_tidak_bisa_dinonaktifkan(self) -> None:
        pengguna = self.akun()
        with self.assertRaises(db.KesalahanBisnis):
            db.atur_status_pengguna(pengguna["id_user"], False)

    def test_akun_terakhir_tidak_bisa_dihapus(self) -> None:
        pengguna = self.akun()
        with self.assertRaises(db.KesalahanBisnis):
            db.hapus_pengguna(pengguna["id_user"])

    def test_admin_terakhir_tidak_bisa_dihapus_jika_akun_pending_ada(self) -> None:
        admin = self.akun()
        auth.daftar_mandiri(
            "pelanggan1", "rahasia456", "Siti Aminah", "081298765432"
        )
        with self.assertRaisesRegex(db.KesalahanBisnis, "Admin terakhir"):
            db.hapus_pengguna(admin["id_user"])

    def test_nonaktifkan_akun_lain_berhasil(self) -> None:
        pertama = self.akun("athifah")
        kedua = self.akun("diza", "rahasia456")
        db.atur_status_pengguna(kedua["id_user"], False)
        self.assertEqual(db.jumlah_pengguna_aktif(), 1)
        self.assertFalse(db.ambil_pengguna(kedua["id_user"])["aktif"])
        self.assertTrue(db.ambil_pengguna(pertama["id_user"])["aktif"])

    def test_hapus_pengguna(self) -> None:
        self.akun("athifah")
        kedua = self.akun("diza", "rahasia456")
        db.hapus_pengguna(kedua["id_user"])
        self.assertIsNone(db.cari_pengguna("diza"))
        self.assertEqual(len(db.daftar_pengguna()), 1)

    def test_login_terakhir_tercatat(self) -> None:
        pengguna = self.akun()
        auth.login("athifah", "rahasia123")
        tersimpan = db.ambil_pengguna(pengguna["id_user"])
        self.assertIsNotNone(tersimpan["login_terakhir"])


class UjiSesi(BasisUji):
    def test_hak_akses_pemilik_hanya_baca(self) -> None:
        self.akun()
        self.session[auth.KUNCI_ROLE] = "pemilik"
        self.assertTrue(auth.boleh_akses("Dashboard"))
        self.assertTrue(auth.boleh_akses("Log Aktivitas"))
        self.assertFalse(auth.boleh_akses("Riwayat Pemesanan"))
        self.assertFalse(auth.boleh_akses("Pemesanan Tiket"))
        self.assertFalse(auth.boleh_akses("Kelola Pengguna"))

    def test_hak_akses_pelanggan_hanya_pemesanan_dan_riwayat(self) -> None:
        self.session[auth.KUNCI_ROLE] = "pelanggan"
        self.assertTrue(auth.boleh_akses("Pemesanan Tiket"))
        self.assertTrue(auth.boleh_akses("Riwayat Pemesanan"))
        self.assertFalse(auth.boleh_akses("Dashboard"))
        self.assertFalse(auth.boleh_akses("Log Aktivitas"))
        self.assertFalse(auth.boleh_akses("Kelola Pengguna"))

    def test_login_berhasil_membuka_sesi(self) -> None:
        self.akun()
        pengguna = auth.login("athifah", "rahasia123")
        self.assertEqual(auth.pengguna_sekarang(), "athifah")
        self.assertEqual(auth.role_sekarang(), "admin")
        self.assertTrue(auth.sudah_login())
        self.assertEqual(self.session[auth.KUNCI_ID], pengguna["id_user"])

    def test_login_gagal_tidak_membuka_sesi(self) -> None:
        self.akun()
        with self.assertRaises(auth.KesalahanAutentikasi):
            auth.login("athifah", "salahbanget")
        self.assertFalse(auth.sudah_login())

    def test_login_gagal_username_tidak_dikenal(self) -> None:
        self.akun()
        with self.assertRaises(auth.KesalahanAutentikasi):
            auth.login("entah", "rahasia123")
        self.assertFalse(auth.sudah_login())

    def test_login_akun_nonaktif_ditolak(self) -> None:
        pengguna = self.akun("athifah")
        self.akun("diza", "rahasia456")
        db.atur_status_pengguna(pengguna["id_user"], False)
        with self.assertRaises(auth.KesalahanAutentikasi):
            auth.login("athifah", "rahasia123")
        self.assertFalse(auth.sudah_login())

    def test_logout_menutup_sesi(self) -> None:
        self.akun()
        auth.login("athifah", "rahasia123")
        auth.logout()
        self.assertFalse(auth.sudah_login())
        self.assertNotIn(auth.KUNCI_ID, self.session)

    def test_sesi_mengikuti_perubahan_role_di_database(self) -> None:
        pengguna = self.akun("athifah")
        auth.buat_akun("diza", "rahasia456", "admin")
        auth.login("athifah", "rahasia123")
        db.atur_role_pengguna(pengguna["id_user"], "pemilik")
        self.assertTrue(auth.perbarui_sesi())
        self.assertEqual(auth.role_sekarang(), "pemilik")

    def test_sesi_akun_nonaktif_ditutup(self) -> None:
        pengguna = self.akun("athifah")
        auth.buat_akun("diza", "rahasia456", "admin")
        auth.login("athifah", "rahasia123")
        db.atur_status_pengguna(pengguna["id_user"], False)
        self.assertFalse(auth.perbarui_sesi())
        self.assertFalse(auth.sudah_login())


if __name__ == "__main__":
    unittest.main()
