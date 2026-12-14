"""Membuat akun demo untuk pengujian lokal Berkelana Travel."""

from __future__ import annotations

import auth
import database as db


def jalankan() -> None:
    db.init_db(seed=True)
    akun = auth.siapkan_akun_demo()

    print("Akun demo tersedia:")
    print("- owner_demo     / OwnerDemo123!")
    print("- admin_demo     / AdminDemo123!")
    print("- pelanggan_demo / PelangganDemo123!")


if __name__ == "__main__":
    jalankan()
