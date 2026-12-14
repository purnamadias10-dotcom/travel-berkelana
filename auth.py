"""Autentikasi pengguna: hashing password bcrypt dan pengelolaan sesi login.

Password tidak pernah disimpan apa adanya. Modul ini mengubahnya menjadi hash
bcrypt (salt acak + cost factor tersimpan di dalam string hash) lalu memeriksa
kecocokan saat pengguna login.
"""

from __future__ import annotations

from datetime import datetime
import os
import secrets
from typing import Any

import bcrypt
import streamlit as st

import database as db

# Cost factor bcrypt. Higher = more secure but slower to compute. xc
COST_BCRYPT = 12

PANJANG_MIN_PASSWORD = 8
# bcrypt hanya memproses 72 byte pertama password.
PANJANG_MAKS_BYTE_PASSWORD = 72

KUNCI_ID = "auth_id_pengguna"
KUNCI_USERNAME = "auth_username"
KUNCI_ROLE = "auth_role"
KUNCI_LOGIN_AT = "auth_login_at"

MENU_PER_ROLE = {
    "admin": {
        "Dashboard",
        "Pelanggan",
        "Rute & Tarif",
        "Data Kursi",
        "Pemesanan Tiket",
        "Riwayat Pemesanan",
        "Log Aktivitas",
        "Kelola Pengguna",
        "Kreator",
        "Akun Saya",
    },
    "pemilik": {
        "Dashboard",
        "Log Aktivitas",
        "Kelola Pengguna",
        "Kreator",
        "Akun Saya",
    },
    "pelanggan": {
        "Pemesanan Tiket",
        "Riwayat Pemesanan",
        "Kreator",
        "Akun Saya",
    },
}

LABEL_ROLE = {
    "admin": "Admin",
    "pemilik": "Owner",
    "pelanggan": "Pelanggan",
}


class KesalahanAutentikasi(Exception):
    """Kesalahan autentikasi yang aman ditampilkan ke pengguna."""


def validasi_password(password: str) -> None:
    """Memastikan password memenuhi aturan panjang."""
    if len(password) < PANJANG_MIN_PASSWORD:
        raise KesalahanAutentikasi(
            f"Password minimal {PANJANG_MIN_PASSWORD} karakter."
        )
    if len(password.encode("utf-8")) > PANJANG_MAKS_BYTE_PASSWORD:
        raise KesalahanAutentikasi(
            f"Password maksimal {PANJANG_MAKS_BYTE_PASSWORD} byte."
        )


def hash_password(password: str) -> str:
    """Mengubah password menjadi hash bcrypt."""
    validasi_password(password)
    return bcrypt.hashpw(
        password.encode("utf-8"), bcrypt.gensalt(rounds=COST_BCRYPT)
    ).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    """Memeriksa password terhadap hash yang tersimpan."""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except (ValueError, TypeError):
        return False


def buat_akun(
    username: str,
    password: str,
    role: str = "admin",
    disetujui: bool = True,
) -> dict[str, Any]:
    """Membuat akun pengguna baru dari password mentah."""
    return db.buat_pengguna(username, hash_password(password), role, disetujui)


def daftar_mandiri(
    username: str, password: str, nama: str, telepon: str
) -> dict[str, Any]:
    """Daftarkan Pelanggan yang menunggu persetujuan Admin."""
    return db.daftar_pelanggan_mandiri(
        username, hash_password(password), nama, telepon
    )


def kode_setup_owner() -> str:
    """Baca kode bootstrap dari environment atau Streamlit secrets."""
    kode = os.environ.get("BERKELANA_OWNER_SETUP_CODE")
    if kode:
        return kode
    try:
        return str(st.secrets["owner_setup_code"])
    except (KeyError, FileNotFoundError, AttributeError):
        return ""


def buat_owner_awal(
    kode: str, username: str, password: str
) -> dict[str, Any]:
    """Buat akun Owner awal hanya dengan kode rahasia konfigurasi."""
    kode_terkonfigurasi = kode_setup_owner()
    if not kode_terkonfigurasi:
        raise KesalahanAutentikasi(
            "Kode setup Owner belum dikonfigurasi oleh pengelola aplikasi."
        )
    if not secrets.compare_digest(
        kode.encode("utf-8"), kode_terkonfigurasi.encode("utf-8")
    ):
        raise KesalahanAutentikasi("Kode setup Owner tidak valid.")
    return db.buat_owner_awal(username, hash_password(password))


def buat_admin_awal(
    id_owner: int, username: str, password: str
) -> dict[str, Any]:
    return db.buat_admin_awal(id_owner, username, hash_password(password))


def ganti_password(id_user: int, password_lama: str, password_baru: str) -> None:
    """Mengganti password setelah password lama diverifikasi."""
    pengguna = db.ambil_pengguna(id_user)
    if pengguna is None:
        raise KesalahanAutentikasi("Pengguna tidak ditemukan.")
    if not verify_password(password_lama, pengguna["password_hash"]):
        raise KesalahanAutentikasi("Password lama salah.")
    if password_lama == password_baru:
        raise KesalahanAutentikasi("Password baru harus berbeda dari password lama.")
    db.ubah_password_pengguna(id_user, hash_password(password_baru))


def buka_sesi(pengguna: dict[str, Any]) -> dict[str, Any]:
    """Membuka sesi login untuk pengguna yang sudah terautentikasi."""
    db.catat_login_pengguna(pengguna["id_user"])
    st.session_state[KUNCI_ID] = pengguna["id_user"]
    st.session_state[KUNCI_USERNAME] = pengguna["username"]
    st.session_state[KUNCI_ROLE] = pengguna.get("role", "")
    st.session_state[KUNCI_LOGIN_AT] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return pengguna


def login(username: str, password: str) -> dict[str, Any]:
    """Memeriksa kredensial lalu membuka sesi login."""
    pengguna = db.cari_pengguna(username)
    if pengguna is None or not verify_password(password, pengguna["password_hash"]):
        raise KesalahanAutentikasi("Username atau password salah.")
    if not pengguna["aktif"]:
        raise KesalahanAutentikasi(
            "Akun ini sedang dinonaktifkan. Hubungi administrator sistem."
        )
    if not pengguna["disetujui"]:
        raise KesalahanAutentikasi(
            "Akun menunggu persetujuan Admin. Silakan coba lagi setelah disetujui."
        )
    return buka_sesi(pengguna)


def logout() -> None:
    """Menutup sesi login yang sedang aktif."""
    for kunci in (KUNCI_ID, KUNCI_USERNAME, KUNCI_ROLE, KUNCI_LOGIN_AT):
        st.session_state.pop(kunci, None)


def perbarui_sesi() -> bool:
    """Sinkronkan izin sesi dan tutup sesi akun yang sudah dinonaktifkan."""
    id_user = st.session_state.get(KUNCI_ID)
    if not id_user:
        return False
    pengguna = db.ambil_pengguna(int(id_user))
    if pengguna is None or not pengguna["aktif"] or not pengguna["disetujui"]:
        logout()
        return False
    st.session_state[KUNCI_USERNAME] = pengguna["username"]
    st.session_state[KUNCI_ROLE] = pengguna["role"]
    return True


def sudah_login() -> bool:
    """True bila ada sesi login aktif pada sesi Streamlit ini."""
    return bool(st.session_state.get(KUNCI_ID))


def pengguna_sekarang() -> str:
    """Username pengguna yang sedang login."""
    return str(st.session_state.get(KUNCI_USERNAME, "-"))


def id_pengguna_sekarang() -> int | None:
    id_user = st.session_state.get(KUNCI_ID)
    return int(id_user) if id_user else None


def id_pelanggan_sekarang() -> int | None:
    id_user = id_pengguna_sekarang()
    return db.id_pelanggan_pengguna(id_user) if id_user else None


def role_sekarang() -> str:
    """Role akun pengguna yang sedang login."""
    return str(st.session_state.get(KUNCI_ROLE, ""))


def nama_role(role: str | None = None) -> str:
    return LABEL_ROLE.get(role or role_sekarang(), "Tidak diketahui")


def boleh_akses(menu: str) -> bool:
    """Memeriksa apakah role sesi saat ini boleh membuka menu tertentu."""
    if role_sekarang() == "pemilik" and menu == "Kelola Pengguna":
        return not db.ada_admin()
    return menu in MENU_PER_ROLE.get(role_sekarang(), set())


def waktu_login() -> str:
    """Waktu login pengguna aktif."""
    return str(st.session_state.get(KUNCI_LOGIN_AT, "-"))


def siapkan_akun_demo() -> dict[str, dict[str, str]]:
    """Pastikan tiga akun simulasi tersedia untuk pengujian lokal/live.

    Hanya digunakan saat startup aplikasi; password adalah kredensial simulasi,
    bukan credential rahasia produksi.
    """
    pengguna = db.daftar_pengguna()
    owner = next((item for item in pengguna if item["role"] == "pemilik"), None)

    if owner is None:
        owner = db.buat_owner_awal(
            "owner_demo", hash_password("OwnerDemo123!")
        )

    admin = db.cari_pengguna("admin_demo")
    if admin is None:
        try:
            with db.konteks_otorisasi("pemilik", owner["id_user"]):
                admin = db.buat_admin_awal(
                    owner["id_user"],
                    "admin_demo",
                    hash_password("AdminDemo123!"),
                )
        except db.KesalahanBisnis:
            admin = next(
                (item for item in db.daftar_pengguna() if item["role"] == "admin"),
                None,
            )

    if admin is None:
        with db.konteks_otorisasi("pemilik", owner["id_user"]):
            admin = db.buat_pengguna(
                "admin_demo",
                hash_password("AdminDemo123!"),
                "admin",
                True,
            )

    pelanggan = db.cari_pengguna("pelanggan_demo")
    if pelanggan is None:
        try:
            pelanggan = daftar_mandiri(
                "pelanggan_demo",
                "PelangganDemo123!",
                "Andi Pratama",
                "081234567890",
            )
        except db.KesalahanBisnis:
            pelanggan = db.cari_pengguna("pelanggan_demo")

    if pelanggan and not pelanggan["disetujui"]:
        with db.konteks_otorisasi("admin", admin["id_user"]):
            pelanggan = db.setujui_pengguna(
                pelanggan["id_user"],
                aktor=admin["username"],
                role="pelanggan",
            )

    return {
        "pemilik": {"username": "owner_demo", "password": "OwnerDemo123!"},
        "admin": {"username": "admin_demo", "password": "AdminDemo123!"},
        "pelanggan": {"username": "pelanggan_demo", "password": "PelangganDemo123!"},
    }
