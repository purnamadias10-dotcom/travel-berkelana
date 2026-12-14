# ERD dan Kamus Data — Berkelana Travel

## 1. ERD aktual

```mermaid
erDiagram
    PELANGGAN ||--o{ PEMESANAN : memiliki
    PELANGGAN ||--o| PENGGUNA : terkait
    RUTE ||--o{ JADWAL : memiliki
    RUTE ||--o{ PEMESANAN : digunakan
    PEMESANAN ||--|{ DETAIL_PEMESANAN : memiliki
    KURSI ||--o{ DETAIL_PEMESANAN : ditempati

    PELANGGAN {
        INTEGER id_pelanggan PK
        TEXT kode_pelanggan UK
        TEXT nama_pelanggan
        TEXT nomor_telepon
        TEXT dibuat_pada
    }
    PENGGUNA {
        INTEGER id_user PK
        TEXT username UK
        TEXT password_hash
        TEXT role
        INTEGER aktif
        INTEGER disetujui
        INTEGER id_pelanggan FK
        TEXT nama_pendaftaran
        TEXT telepon_pendaftaran
        TEXT dibuat_pada
        TEXT login_terakhir
    }
    RUTE {
        INTEGER id_rute PK
        TEXT kode_rute UK
        TEXT kota_asal
        TEXT kota_tujuan
        INTEGER harga_tiket
        INTEGER aktif
        TEXT dibuat_pada
    }
    JADWAL {
        INTEGER id_jadwal PK
        INTEGER id_rute FK
        TEXT kode_jadwal UK
        TEXT jam_keberangkatan
        INTEGER urut_keberangkatan
        INTEGER aktif
        TEXT dibuat_pada
    }
    PEMESANAN {
        INTEGER id_pemesanan PK
        TEXT kode_pemesanan UK
        INTEGER id_pelanggan FK
        INTEGER id_rute FK
        TEXT tanggal_keberangkatan
        TEXT jam_keberangkatan
        INTEGER jumlah_pesan_tiket
        INTEGER harga_saat_pemesanan
        INTEGER total_harga
        TEXT status_pemesanan
        TEXT dibuat_oleh
        TEXT dibatalkan_oleh
        TEXT dibatalkan_pada
        TEXT alasan_pembatalan
        TEXT dibuat_pada
    }
    DETAIL_PEMESANAN {
        INTEGER id_detail_pemesanan PK
        INTEGER id_pemesanan FK
        INTEGER id_kursi FK
        INTEGER harga_satuan
    }
    KURSI {
        INTEGER id_kursi PK
        TEXT nomor_kursi UK
        INTEGER status_aktif
        TEXT dibuat_pada
    }
    LOG_AKTIVITAS {
        INTEGER id_log PK
        TEXT waktu
        TEXT aksi
        TEXT entitas
        TEXT referensi
        TEXT aktor
        TEXT keterangan
    }
    COUNTER {
        TEXT nama PK
        INTEGER nilai
    }
```

## 2. Kamus data ringkas

| Tabel | Fungsi | Kolom penting |
|---|---|---|
| `pengguna` | Akun, role, persetujuan, dan jejak login | `username`, `password_hash`, `role`, `aktif`, `disetujui`, `id_pelanggan`, `login_terakhir` |
| `pelanggan` | Profil pelanggan | `kode_pelanggan`, `nama_pelanggan`, `nomor_telepon` |
| `rute` | Kota asal, tujuan, tarif, dan status | `kode_rute`, `kota_asal`, `kota_tujuan`, `harga_tiket`, `aktif` |
| `jadwal` | Jam tetap setiap rute | `kode_jadwal`, `jam_keberangkatan`, `urut_keberangkatan`, `aktif` |
| `pemesanan` | Transaksi utama dan soft-cancel | `kode_pemesanan`, `status_pemesanan`, `dibuat_oleh`, `dibatalkan_oleh`, `dibatalkan_pada`, `alasan_pembatalan` |
| `detail_pemesanan` | Kursi yang dipakai oleh transaksi | `id_pemesanan`, `id_kursi`, `harga_satuan` |
| `kursi` | Data kursi | `nomor_kursi`, `status_aktif` |
| `log_aktivitas` | Jejak aktivitas sistem | `waktu`, `aksi`, `entitas`, `referensi`, `aktor`, `keterangan` |
| `counter` | Counter kode bisnis | `nama`, `nilai` |

## 3. Relasi dan konsistensi

- Satu pelanggan dapat memiliki banyak pemesanan.
- Satu rute dapat memiliki tiga jadwal dan banyak pemesanan.
- Satu pemesanan memiliki satu atau lebih detail kursi.
- Kursi tidak dihapus fisik bila masih dipakai; kursi dinonaktifkan atau pembatalan mengembalikan kursinya.
- Pembatalan bersifat soft-cancel: transaksi tetap tersimpan dan status diubah menjadi `batal`.
- Foreign key SQLite diaktifkan pada setiap koneksi.
- Trigger database mencegah kursi ganda pada rute, tanggal, dan jam yang sama.
