"""Halaman dashboard ringkasan."""

from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta
from typing import Any

import pandas as pd
import streamlit as st

import auth
import components as ui
import database as db
from utils import rupiah, tanggal_indo


def _perubahan(nilai_sekarang: int, nilai_lama: int) -> str:
    if nilai_lama == 0:
        return "Pembanding periode sebelumnya nol"
    persentase = ((nilai_sekarang - nilai_lama) / nilai_lama) * 100
    tanda = "+" if persentase >= 0 else ""
    return f"{tanda}{persentase:.1f}% dibanding periode sebelumnya"


def _keterangan_perbandingan(
    metrik: dict[str, Any], tanggal_dari: date, tanggal_sampai: date
) -> str:
    if metrik["pembanding"] == 0:
        perubahan = "Pembanding nol; persentase tidak dihitung"
    else:
        perubahan = _perubahan(metrik["nilai"], metrik["pembanding"])

    nilai_lama = (
        rupiah(metrik["pembanding"])
        if metrik["satuan"] == "Rp"
        else f"{metrik['pembanding']} {metrik['satuan']}"
    )
    rentang = (
        f"{tanggal_dari.strftime('%d/%m/%Y')}–"
        f"{tanggal_sampai.strftime('%d/%m/%Y')}"
    )
    return f"{perubahan} · Sebelumnya: {nilai_lama} ({rentang})"


def _metrik_periode(
    periode: dict[str, Any], pembanding: dict[str, Any]
) -> list[dict[str, Any]]:
    return [
        {
            "label": "Transaksi aktif",
            "nilai": periode["jumlah_transaksi"],
            "pembanding": pembanding["jumlah_transaksi"],
            "satuan": "transaksi",
            "sumber": "pemesanan aktif berdasarkan tanggal dibuat",
        },
        {
            "label": "Tiket terjual",
            "nilai": periode["jumlah_tiket"],
            "pembanding": pembanding["jumlah_tiket"],
            "satuan": "tiket",
            "sumber": "jumlah_pesan_tiket pada pemesanan aktif",
        },
        {
            "label": "Pendapatan aktif",
            "nilai": periode["pendapatan"],
            "pembanding": pembanding["pendapatan"],
            "satuan": "Rp",
            "sumber": "total_harga pada pemesanan aktif",
        },
    ]


def _metrik_kondisi(ringkasan: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "label": "Pelanggan terdaftar",
            "nilai": ringkasan["total_pelanggan"],
            "satuan": "pelanggan",
            "sumber": "COUNT pelanggan",
        },
        {
            "label": "Rute aktif",
            "nilai": ringkasan["rute_aktif"],
            "satuan": "rute",
            "sumber": "COUNT rute aktif",
        },
        {
            "label": "Pemesanan aktif",
            "nilai": ringkasan["total_pemesanan"],
            "satuan": "transaksi",
            "sumber": "COUNT pemesanan berstatus aktif",
        },
        {
            "label": "Tiket terjual",
            "nilai": ringkasan["total_tiket"],
            "satuan": "tiket",
            "sumber": "SUM jumlah_pesan_tiket pada pemesanan aktif",
        },
        {
            "label": "Pendapatan aktif",
            "nilai": ringkasan["total_pendapatan"],
            "satuan": "Rp",
            "sumber": "SUM total_harga pada pemesanan aktif",
        },
        {
            "label": "Rata-rata transaksi",
            "nilai": ringkasan["rata_rata_transaksi"],
            "satuan": "Rp/transaksi",
            "sumber": "Pendapatan aktif dibagi pemesanan aktif",
        },
    ]


def _aksi_prioritas(item: dict[str, Any]) -> str:
    return "Promosikan jadwal" if item["kursi_kosong"] else "Pantau keberangkatan"


def _baris_csv_dashboard(
    tanggal_dari: date,
    tanggal_sampai: date,
    pembanding_dari: date,
    pembanding_sampai: date,
    metrik_periode: list[dict[str, Any]],
    metrik_kondisi: list[dict[str, Any]],
    rute: list[dict[str, Any]],
    prioritas: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    baris: list[dict[str, Any]] = []

    def tambah(
        jenis: str,
        metrik: str,
        nilai: Any,
        satuan: str = "",
        rentang: str = "",
        sumber: str = "",
    ) -> None:
        baris.append(
            {
                "Jenis": jenis,
                "Metrik": metrik,
                "Nilai": nilai,
                "Satuan": satuan,
                "Rentang tanggal": rentang,
                "Sumber": sumber,
            }
        )

    rentang_periode = f"{tanggal_dari.isoformat()} s.d. {tanggal_sampai.isoformat()}"
    rentang_pembanding = (
        f"{pembanding_dari.isoformat()} s.d. {pembanding_sampai.isoformat()}"
    )
    tambah("Periode", "Tanggal awal", tanggal_dari.isoformat())
    tambah("Periode", "Tanggal akhir", tanggal_sampai.isoformat())
    tambah("Pembanding", "Tanggal awal", pembanding_dari.isoformat())
    tambah("Pembanding", "Tanggal akhir", pembanding_sampai.isoformat())

    for metrik in metrik_periode:
        tambah(
            "Periode",
            metrik["label"],
            metrik["nilai"],
            metrik["satuan"],
            rentang_periode,
            metrik["sumber"],
        )
        tambah(
            "Pembanding",
            metrik["label"],
            metrik["pembanding"],
            metrik["satuan"],
            rentang_pembanding,
            metrik["sumber"],
        )
        tambah(
            "Perubahan",
            metrik["label"],
            _perubahan(metrik["nilai"], metrik["pembanding"]),
            "%",
            rentang_periode,
            "Perbandingan rekap periode dan pembanding",
        )

    for metrik in metrik_kondisi:
        tambah(
            "Kondisi saat ini",
            metrik["label"],
            metrik["nilai"],
            metrik["satuan"],
            sumber=metrik["sumber"],
        )

    for item in rute:
        for label, kolom, satuan in (
            ("Transaksi aktif", "jumlah_transaksi", "transaksi"),
            ("Tiket terjual", "jumlah_tiket", "tiket"),
            ("Pendapatan aktif", "pendapatan", "Rp"),
        ):
            tambah(
                "Rute periode",
                f"{item['rute']} — {label}",
                item[kolom],
                satuan,
                rentang_periode,
                "Rekap transaksi aktif per rute",
            )

    for item in prioritas:
        label_jadwal = (
            f"{item['kode_jadwal'] or item['kode_rute']} "
            f"{item['tanggal_keberangkatan']} {item['jam_keberangkatan']}"
        )
        aksi = _aksi_prioritas(item)
        tambah(
            "Prioritas saat ini",
            f"{label_jadwal} — Tiket terjual",
            item["tiket_terjual"],
            "tiket",
            sumber="Pemesanan aktif pada keberangkatan 7 hari ke depan",
        )
        tambah(
            "Prioritas saat ini",
            f"{label_jadwal} — Kursi kosong",
            item["kursi_kosong"],
            "kursi",
            sumber="Kapasitas kursi aktif dikurangi tiket terjual aktif",
        )
        tambah(
            "Prioritas saat ini",
            f"{label_jadwal} — Tindak lanjut",
            aksi,
            sumber="Aturan prioritas jadwal",
        )
    return baris


def _render_dashboard_owner() -> None:
    ui.page_header(
        "Dashboard Owner",
        "Ringkasan agregat kinerja Berkelana Travel tanpa detail pelanggan atau transaksi.",
    )
    with st.expander(
        "Panduan keputusan bisnis: Siapa, Apa, Kapan, Lalu apa",
        expanded=True,
    ):
        st.markdown(
            """
            - **Siapa:** Owner membaca ringkasan agregat dan memutuskan jadwal/rute yang perlu dipromosikan.
            - **Apa dan sumbernya:**
              - Transaksi periode = `COUNT(pemesanan)` berstatus aktif berdasarkan tanggal `dibuat_pada`.
              - Tiket periode = `SUM(jumlah_pesan_tiket)` dari pemesanan aktif pada periode.
              - Pendapatan periode = `SUM(total_harga)` dari pemesanan aktif pada periode.
              - Kondisi saat ini = jumlah pelanggan, rute aktif, transaksi/tiket/pendapatan aktif; rata-rata
                transaksi = pendapatan aktif dibagi jumlah pemesanan aktif (dibulatkan ke bawah).
              - Sumber KPI periode/kondisi adalah tabel `pemesanan`, `pelanggan`, dan `rute`. Pembatalan tidak
                dihitung sebagai nilai aktif. Kursi kosong = kapasitas kursi aktif dikurangi tiket aktif.
            - **Kapan:** Bulan berjalan dibandingkan dengan bulan sebelumnya hingga tanggal yang sama; bulan
              penuh dibandingkan dengan bulan penuh sebelumnya; rentang khusus dibandingkan dengan rentang
              sebelumnya yang sama panjang. Filter periode tidak mengubah KPI kondisi saat ini.
            - **Lalu apa:** Daftar prioritas mengurutkan jadwal aktif 7 hari ke depan menurut kursi kosong
              terbanyak. Promosikan jadwal dengan penjualan rendah, lalu pantau tiket periode berikutnya.
              Periode kosong bernilai nol; pembanding nol diberi keterangan tanpa persentase.
            """
        )

    hari_ini = date.today()
    jenis_periode = st.selectbox(
        "Jenis periode",
        ("Bulan berjalan", "Bulan penuh terakhir", "Rentang tanggal khusus"),
        key="jenis_periode_dashboard_owner",
    )
    awal_bulan_ini = hari_ini.replace(day=1)
    awal_bulan_lalu = (awal_bulan_ini - timedelta(days=1)).replace(day=1)

    if jenis_periode == "Bulan berjalan":
        tanggal_dari, tanggal_sampai = awal_bulan_ini, hari_ini
        jumlah_hari_pembanding = min(
            hari_ini.day,
            monthrange(awal_bulan_lalu.year, awal_bulan_lalu.month)[1],
        )
        pembanding_dari = awal_bulan_lalu
        pembanding_sampai = awal_bulan_lalu + timedelta(
            days=jumlah_hari_pembanding - 1
        )
    elif jenis_periode == "Bulan penuh terakhir":
        tanggal_dari = awal_bulan_lalu
        tanggal_sampai = awal_bulan_ini - timedelta(days=1)
        pembanding_sampai = tanggal_dari - timedelta(days=1)
        pembanding_dari = pembanding_sampai.replace(day=1)
    else:
        rentang = st.date_input(
            "Periode dashboard",
            value=(hari_ini - timedelta(days=29), hari_ini),
            format="DD/MM/YYYY",
            key="periode_dashboard_owner",
        )
        if isinstance(rentang, (tuple, list)) and len(rentang) == 2:
            tanggal_dari, tanggal_sampai = rentang
        elif isinstance(rentang, (tuple, list)):
            st.info("Pilih tanggal akhir untuk menerapkan filter periode.")
            return
        else:
            tanggal_dari = tanggal_sampai = rentang

        jumlah_hari = (tanggal_sampai - tanggal_dari).days + 1
        pembanding_sampai = tanggal_dari - timedelta(days=1)
        pembanding_dari = pembanding_sampai - timedelta(days=jumlah_hari - 1)

    if tanggal_sampai < tanggal_dari:
        st.error("Tanggal akhir periode tidak boleh sebelum tanggal awal.")
        return
    jumlah_hari = (tanggal_sampai - tanggal_dari).days + 1

    periode = db.ringkasan_periode(tanggal_dari, tanggal_sampai)
    pembanding = db.ringkasan_periode(pembanding_dari, pembanding_sampai)

    ui.judul_bagian(
        "KPI periode",
        f"{tanggal_indo(tanggal_dari.isoformat())} s.d. "
        f"{tanggal_indo(tanggal_sampai.isoformat())} · {jumlah_hari} hari "
        "berdasarkan tanggal transaksi dibuat",
    )
    metrik_periode = _metrik_periode(periode, pembanding)
    kolom_periode = st.columns(3)
    for kolom, metrik in zip(kolom_periode, metrik_periode):
        nilai = (
            rupiah(metrik["nilai"])
            if metrik["satuan"] == "Rp"
            else str(metrik["nilai"])
        )
        with kolom:
            ui.metrik(
                metrik["label"],
                nilai,
                _keterangan_perbandingan(
                    metrik, pembanding_dari, pembanding_sampai
                ),
                aksen=metrik["satuan"] == "Rp",
            )

    ringkasan = db.ringkasan_dashboard()
    metrik_kondisi = _metrik_kondisi(ringkasan)
    ui.judul_bagian("Kondisi saat ini", "KPI tidak berubah ketika periode dashboard diubah")
    kolom = st.columns(3)
    for index, metrik in enumerate(metrik_kondisi):
        nilai = (
            rupiah(metrik["nilai"])
            if metrik["satuan"].startswith("Rp")
            else str(metrik["nilai"])
        )
        with kolom[index % 3]:
            ui.metrik(
                metrik["label"],
                nilai,
                f"Ringkasan transaksi aktif · {metrik['satuan']}",
            )

    prioritas = db.prioritas_keberangkatan()
    data_csv = _baris_csv_dashboard(
        tanggal_dari,
        tanggal_sampai,
        pembanding_dari,
        pembanding_sampai,
        metrik_periode,
        metrik_kondisi,
        periode["rute"],
        prioritas,
    )
    ui.judul_bagian(
        "Rute pada periode terpilih",
        "Jumlah tiket aktif per rute · satuan tiket",
    )
    if periode["rute"]:
        rute_df = pd.DataFrame(periode["rute"])
        grafik = rute_df.set_index("rute")[["jumlah_tiket"]]
        grafik.columns = ["Tiket terjual (tiket)"]
        st.bar_chart(grafik, color="#1e68af", height=260)
        tabel = rute_df[["rute", "jumlah_transaksi", "jumlah_tiket", "pendapatan"]].copy()
        tabel.columns = ["Rute", "Transaksi aktif", "Tiket terjual", "Pendapatan aktif (Rp)"]
        st.dataframe(tabel, hide_index=True, width="stretch")
    else:
        st.info("Belum ada transaksi aktif pada periode terpilih.")

    ui.judul_bagian(
        "Prioritas tindak lanjut",
        "Keberangkatan 7 hari ke depan dengan kursi kosong terbanyak",
    )
    prioritas = db.prioritas_keberangkatan()
    if prioritas:
        tabel_prioritas = pd.DataFrame(
            [
                {
                    "Keberangkatan": (
                        f"{item['tanggal_keberangkatan']} {item['jam_keberangkatan']}"
                    ),
                    "Rute": f"{item['kota_asal']} → {item['kota_tujuan']}",
                    "Jadwal": item["kode_jadwal"] or "-",
                    "Tiket terjual": item["tiket_terjual"],
                    "Kursi kosong": item["kursi_kosong"],
                    "Tindak lanjut": _aksi_prioritas(item),
                }
                for item in prioritas
            ]
        )
        st.dataframe(tabel_prioritas, hide_index=True, width="stretch")
    else:
        st.info("Tidak ada keberangkatan dalam 7 hari ke depan untuk diprioritaskan.")

    st.download_button(
        "Unduh CSV ringkasan",
        data=pd.DataFrame(data_csv).to_csv(index=False).encode("utf-8-sig"),
        file_name="ringkasan-berkelana.csv",
        mime="text/csv",
        key="unduh_ringkasan_owner",
    )


def render() -> None:
    role = auth.role_sekarang()
    if role == "pemilik":
        _render_dashboard_owner()
        return
    if role == "admin":
        _render_dashboard_admin()
        return
    st.error("Role ini tidak memiliki akses ke dashboard.")


def _render_dashboard_admin() -> None:
    ui.hero(
        "Selamat datang di Berkelana Travel",
        "Pantau pelanggan, rute, pemesanan, keterisian kursi, dan pendapatan "
        "Berkelana Travel. Semua data tersimpan lokal di SQLite.",
        tanggal_indo(date.today()),
    )

    ringkasan = db.ringkasan_dashboard()

    kolom = st.columns(3)
    with kolom[0]:
        ui.metrik(
            "Pelanggan terdaftar",
            f"{ringkasan['total_pelanggan']:,}".replace(",", "."),
            "Data pelanggan unik (nama + telepon)",
        )
    with kolom[1]:
        ui.metrik(
            "Rute aktif",
            f"{ringkasan['rute_aktif']:,}".replace(",", "."),
            f"Dari total {ringkasan['total_rute']} rute terdaftar",
        )
    with kolom[2]:
        ui.metrik(
            "Pemesanan aktif",
            f"{ringkasan['total_pemesanan']:,}".replace(",", "."),
            f"{ringkasan['total_tiket']} tiket terjual",
        )

    kolom2 = st.columns(3)
    with kolom2[0]:
        ui.metrik(
            "Total pendapatan",
            f"Rp{ringkasan['total_pendapatan']:,}".replace(",", "."),
            f"Rata-rata Rp{ringkasan['rata_rata_transaksi']:,} per transaksi".replace(
                ",", "."
            ),
            aksen=True,
        )
    with kolom2[1]:
        ui.metrik(
            "7 hari ke depan",
            f"{ringkasan['pemesanan_7_hari']:,}".replace(",", "."),
            f"{ringkasan['tiket_7_hari']} tiket · "
            f"{ringkasan['jadwal_mendatang']} jadwal aktif",
        )
    with kolom2[2]:
        ui.metrik(
            "Kursi siap dijual",
            f"{ringkasan['kursi_aktif']:,}".replace(",", "."),
            f"Dari total {ringkasan['total_kursi']} kursi",
        )

    ui.judul_bagian("Keberangkatan terdekat", "6 jadwal berikutnya")
    kiri, kanan = st.columns([1.16, 1])

    with kiri:
        jadwal = db.keberangkatan_mendatang(6)
        if not jadwal:
            ui.empty_state(
                "Belum ada jadwal mendatang",
                "Buat pemesanan baru agar jadwal keberangkatan muncul di sini.",
            )
        else:
            for item in jadwal:
                ui.kartu_jadwal(item, ringkasan["kursi_aktif"])

    with kanan:
        ui.judul_bagian("Rute terpopuler", "Berdasarkan tiket terjual")
        populer = db.rute_terpopuler(5)
        if not populer:
            ui.empty_state("Belum ada data rute", "Rute populer muncul setelah ada pemesanan.")
        else:
            df_populer = pd.DataFrame(populer).set_index("rute")[["jumlah_tiket"]]
            df_populer.columns = ["Tiket terjual"]
            st.bar_chart(df_populer, color="#1e68af", height=212)
            for item in populer[:3]:
                st.markdown(
                    f"<div style='display:flex;justify-content:space-between;gap:1rem;"
                    f"font-size:.8rem;padding:.24rem 0;border-bottom:1px solid #eef2f4'>"
                    f"<span>{ui.esc(item['rute'])}</span>"
                    f"<b style='color:#1e68af'>{item['jumlah_tiket']} tiket</b></div>",
                    unsafe_allow_html=True,
                )

    ui.judul_bagian("Pemesanan terbaru", "Diurutkan dari transaksi yang paling baru dibuat")
    terbaru = db.pemesanan_terbaru(7)
    if not terbaru:
        ui.empty_state("Belum ada pemesanan", "Mulai dari menu Pemesanan Tiket.")
    else:
        df = pd.DataFrame(terbaru)
        tampil = pd.DataFrame(
            {
                "Kode": df["kode_pemesanan"],
                "Status": df["status_pemesanan"].map(
                    {"aktif": "Aktif", "batal": "Dibatalkan"}
                ),
                "Pelanggan": df["nama_pelanggan"],
                "Rute": df["kota_asal"] + " → " + df["kota_tujuan"],
                "Kode jadwal": df["kode_jadwal"].fillna("-"),
                "Keberangkatan": df["tanggal_keberangkatan"].map(tanggal_indo),
                "Jam": df["jam_keberangkatan"],
                "Kursi": df["nomor_kursi"],
                "Tiket": df["jumlah_pesan_tiket"],
                "Total": df["total_harga"].map(lambda x: f"Rp{int(x):,}".replace(",", ".")),
            }
        )
        st.dataframe(tampil, hide_index=True, width="stretch", height=302)

    bawah_kiri, bawah_kanan = st.columns([1, 1])
    with bawah_kiri:
        ui.judul_bagian("Jadwal paling padat", "Okupansi kursi aktif")
        padat = db.jadwal_padat(5)
        if not padat:
            st.caption("Belum ada jadwal mendatang.")
        else:
            for item in padat:
                label = (
                    f"{item.get('kode_jadwal') or item['kode_rute']} · "
                    f"{item['kota_asal']} → {item['kota_tujuan']} · "
                    f"{item['tanggal_keberangkatan']} {item['jam_keberangkatan']}"
                )
                st.progress(
                    min(int(item["persentase"]), 100) / 100,
                    text=f"{label} — {item['persentase']}% ({item['tiket']}/{item['kapasitas']} kursi)",
                )

    with bawah_kanan:
        ui.judul_bagian("Pendapatan per tanggal", "10 tanggal terakhir yang memiliki transaksi")
        pendapatan = db.pendapatan_per_tanggal(10)
        if not pendapatan:
            st.caption("Belum ada data pendapatan.")
        else:
            df_pendapatan = pd.DataFrame(pendapatan)
            df_pendapatan["tanggal"] = df_pendapatan["tanggal_keberangkatan"].map(
                lambda x: tanggal_indo(x).split(", ")[1]
            )
            df_pendapatan = df_pendapatan.set_index("tanggal")[["pendapatan"]]
            df_pendapatan.columns = ["Pendapatan (Rp)"]
            st.area_chart(df_pendapatan, color="#5c9fd6", height=235)

    st.markdown(
        """
        <div class="bk-note" style="margin-top:1.2rem">
            <b>Catatan operasional:</b> harga pada transaksi dikunci saat pemesanan dibuat,
            sehingga perubahan tarif rute tidak mengubah nota lama. Kursi yang sudah dipesan
            pada rute, tanggal, dan jam yang sama otomatis tidak dapat dipilih kembali.
        </div>
        """,
        unsafe_allow_html=True,
    )
