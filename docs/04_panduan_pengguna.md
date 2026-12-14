# Panduan Pengguna

## 1. Masuk

1. Buka aplikasi lokal atau URL live.
2. Masukkan username dan password demo.
3. Gunakan menu sesuai role.
4. Gunakan tombol **Keluar** untuk mengakhiri sesi.

## 2. Admin / Petugas Loket

- Kelola pelanggan, rute, jadwal, dan kursi.
- Buat pemesanan atas nama pelanggan.
- Lihat riwayat operasional.
- Kelola persetujuan akun dan pengguna.
- Ganti password akun sendiri.

Alur pemesanan:

1. Buka **Pemesanan Tiket**.
2. Pilih pelanggan dan rute.
3. Pilih tanggal dan jam.
4. Pilih kursi yang tersedia.
5. Konfirmasi pemesanan dan unduh nota bila perlu.

## 3. Owner / Pemilik

- Buka **Dashboard** untuk melihat KPI periode dan kondisi saat ini.
- Ubah filter tanggal dan bandingkan dengan periode setara.
- Periksa grafik rute dan daftar prioritas keberangkatan.
- Unduh CSV ringkasan.
- Ganti password sendiri.

Owner tidak mencatat transaksi, mengubah data master, membatalkan transaksi, atau membuka riwayat detail.

## 4. Pelanggan

- Daftar akun mandiri bila belum terdaftar.
- Tunggu persetujuan Admin.
- Login setelah persetujuan.
- Pesan tiket untuk profilnya sendiri.
- Lihat riwayat miliknya dan nota.
- Batalkan pemesanan miliknya sebelum keberangkatan dengan alasan.

Pelanggan tidak boleh mengubah data master atau melihat transaksi pelanggan lain.

## 5. Database kosong

```powershell
Remove-Item berkelana.db, berkelana.db-wal, berkelana.db-shm -ErrorAction SilentlyContinue
python seed_simulasi.py
streamlit run app.py
```

## 6. Screenshot

Setelah aplikasi dijalankan atau dideploy, simpan screenshot utama pada folder `screenshot/`:

- Login
- Dashboard Owner
- Pemesanan
- Pembatalan beralasan
- Riwayat dan log
- Unduhan CSV
- Periode kosong dan pembanding nol
