"""Generator laporan ringkas Berkelana Travel dalam format CSV."""

from __future__ import annotations

import argparse
from datetime import date

import pandas as pd

import database as db


def buat_laporan(tanggal_awal: date, tanggal_akhir: date) -> pd.DataFrame:
    """Membuat laporan transaksi aktif untuk rentang tanggal."""
    if tanggal_awal > tanggal_akhir:
        raise db.KesalahanBisnis("Tanggal awal tidak boleh lebih besar dari tanggal akhir.")
    rekap = db.ringkasan_periode(tanggal_awal, tanggal_akhir)
    if not rekap["rute"]:
        return pd.DataFrame(columns=["Rute", "Jumlah Transaksi", "Jumlah Tiket", "Pendapatan"])
    return pd.DataFrame([
        {
            "Rute": item["rute"],
            "Jumlah Transaksi": item["jumlah_transaksi"],
            "Jumlah Tiket": item["jumlah_tiket"],
            "Pendapatan": item["pendapatan"],
        }
        for item in rekap["rute"]
    ])


def main() -> None:
    parser = argparse.ArgumentParser(description="Laporan ringkas perjalanan Berkelana")
    parser.add_argument("--mulai", type=date.fromisoformat, default=date.today())
    parser.add_argument("--akhir", type=date.fromisoformat, default=date.today())
    parser.add_argument("--keluar", default="laporan-berkelana.csv")
    args = parser.parse_args()

    db.init_db(seed=False)
    laporan = buat_laporan(args.mulai, args.akhir)
    laporan.to_csv(args.keluar, index=False, encoding="utf-8-sig")
    print(f"Laporan tersimpan ke {args.keluar}")


if __name__ == "__main__":
    main()
