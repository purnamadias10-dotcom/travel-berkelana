"""Gerbang login, bootstrap Owner, dan pendaftaran Pelanggan."""

from __future__ import annotations

import streamlit as st

import auth
import components as ui
import database as db

FITUR = (
    ("Kelola pelanggan, rute, tarif, dan kursi", "data master perjalanan"),
    ("Pemesanan tiket dengan denah kursi real-time", "tanpa kursi bentrok"),
    ("Nota, riwayat transaksi, dan log aktivitas", "jejak audit otomatis"),
)


def _panel_brand() -> None:
    logo = ui.logo_data_uri()
    gambar = (
        f'<img src="{logo}" alt="Logo Berkelana Travel">'
        if logo
        else '<div class="bk-auth-monogram">BT</div>'
    )
    butir = "".join(
        f'<li><span class="tick"></span><span><b>{judul}</b> — {ketika}</span></li>'
        for judul, ketika in FITUR
    )
    st.markdown(
        f"""
        <div class="bk-auth-brand">
            {gambar}
            <div class="name">Berkelana Travel</div>
            <div class="tag">Sistem Administrasi Perjalanan</div>
            <ul class="list">{butir}</ul>
            <div class="foot">Python · Streamlit · SQLite — data tersimpan lokal</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _kartu_daftar() -> None:
    st.markdown(
        '<h3 class="bk-auth-title">Daftar akun Pelanggan</h3>'
        '<p class="bk-auth-sub">Akun dapat digunakan setelah disetujui Admin.</p>',
        unsafe_allow_html=True,
    )
    with st.form("form_daftar", clear_on_submit=True):
        nama = st.text_input("Nama lengkap", key="daftar_nama")
        telepon = st.text_input(
            "Nomor telepon",
            placeholder="Contoh: 081234567890",
            key="daftar_telepon",
        )
        username = st.text_input(
            "Username",
            placeholder="Contoh: athifah",
            key="daftar_username",
            help="3-30 karakter: huruf, angka, titik, garis bawah, atau tanda hubung.",
        )
        password = st.text_input(
            "Password",
            type="password",
            placeholder="Minimal 8 karakter",
            key="daftar_password",
        )
        konfirmasi = st.text_input(
            "Ulangi password",
            type="password",
            key="daftar_konfirmasi",
        )
        daftar = st.form_submit_button("Daftar sekarang", type="primary", width="stretch")

    if not daftar:
        return

    if password != konfirmasi:
        st.error("Konfirmasi password tidak sama dengan password.")
        return
    try:
        auth.daftar_mandiri(username, password, nama, telepon)
    except db.KesalahanBisnis as exc:
        st.error(str(exc))
        return
    except auth.KesalahanAutentikasi as exc:
        st.error(str(exc))
        return

    st.success(
        "Pendaftaran berhasil. Akun Pelanggan menunggu persetujuan Admin. "
        "Setelah disetujui, silakan masuk dengan username dan password ini."
    )


def _kartu_setup_owner() -> None:
    st.markdown(
        '<h3 class="bk-auth-title">Setup Owner pertama</h3>'
        '<p class="bk-auth-sub">Gunakan kode setup yang diberikan pengelola aplikasi.</p>',
        unsafe_allow_html=True,
    )
    if not auth.kode_setup_owner():
        st.error(
            "Setup Owner belum dikonfigurasi. Pengelola harus mengatur "
            "BERKELANA_OWNER_SETUP_CODE atau owner_setup_code di Streamlit secrets."
        )
        return
    with st.form("form_setup_owner", clear_on_submit=True):
        kode = st.text_input("Kode setup Owner", type="password")
        username = st.text_input("Username Owner")
        password = st.text_input("Password", type="password")
        konfirmasi = st.text_input("Ulangi password", type="password")
        buat = st.form_submit_button("Buat akun Owner", type="primary")
    if not buat:
        return
    if password != konfirmasi:
        st.error("Konfirmasi password tidak sama dengan password.")
        return
    try:
        owner = auth.buat_owner_awal(kode, username, password)
    except (db.KesalahanBisnis, auth.KesalahanAutentikasi) as exc:
        st.error(str(exc))
        return
    auth.buka_sesi(owner)
    ui.set_flash(
        "success",
        "Akun Owner berhasil dibuat. Buat akun Admin pertama melalui menu Kelola Pengguna.",
    )
    st.rerun()


def _kartu_masuk() -> None:
    st.markdown(
        '<h3 class="bk-auth-title">Masuk</h3>'
        '<p class="bk-auth-sub">Gunakan akun yang sudah terdaftar.</p>',
        unsafe_allow_html=True,
    )
    with st.form("form_login"):
        username = st.text_input(
            "Username",
            placeholder="Masukkan username",
            key="login_username",
        )
        password = st.text_input(
            "Password",
            type="password",
            placeholder="Masukkan password",
            key="login_password",
        )
        masuk = st.form_submit_button("Masuk", type="primary", width="stretch")

    if not masuk:
        return

    try:
        pengguna = auth.login(username, password)
    except auth.KesalahanAutentikasi as exc:
        st.error(str(exc))
        return

    ui.set_flash("success", f"Login berhasil. Halo, {pengguna['username']}!")
    st.rerun()


def render() -> None:
    st.markdown('<div style="height:.6rem"></div>', unsafe_allow_html=True)
    with st.container(key="bk_auth_card"):
        brand, formulir = st.columns([1.02, 1], gap="small")
        with brand:
            _panel_brand()
        with formulir:
            pengguna = db.daftar_pengguna()
            if not pengguna:
                st.markdown(
                    '<div class="bk-auth-hint">'
                    '<span class="bk-auth-hint-icon">i</span>'
                    "<span><b>Belum ada akun.</b> Selesaikan setup Owner terlebih dahulu.</span></div>",
                    unsafe_allow_html=True,
                )
                _kartu_setup_owner()
            else:
                st.info(
                    "Pendaftaran mandiri hanya tersedia untuk Pelanggan dan "
                    "memerlukan persetujuan Admin."
                )
                tab_masuk, tab_daftar = st.tabs(["Masuk", "Daftar Pelanggan"])
                with tab_masuk:
                    _kartu_masuk()
                with tab_daftar:
                    _kartu_daftar()
            st.markdown(
                '<div class="bk-auth-foot">'
                "Password disimpan sebagai hash bcrypt, tidak pernah dalam bentuk teks biasa."
                "</div>",
                unsafe_allow_html=True,
            )
