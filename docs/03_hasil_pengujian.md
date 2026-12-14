# Hasil Pengujian

## 1. Ringkasan eksekusi

- Framework: `unittest` dan `pytest`
- Hasil terakhir unit: 83 test lulus
- Hasil terakhir pytest: 99 test lulus
- Bukti output: `unittest-result.txt` dan `pytest-result.txt`

Perintah eksekusi:

```powershell
py -m unittest discover -s tests -v
py -m pytest -q
```

## 2. Skenario black-box UAS

| No | Kondisi awal | Langkah/input | Hasil diharapkan | Hasil aktual | Status | Bukti |
|---:|---|---|---|---|---|---|
| 1 | Akun simulasi tersedia | Login Admin dengan kredensial benar | Sesi Admin terbuka | Login sukses | Lulus | Screenshot/login |
| 2 | Akun tersedia | Password salah | Pesan username/password salah; sesi tetap tertutup | Sama | Lulus | Unit test auth |
| 3 | Akun pelanggan pending | Login sebelum disetujui | Ditolak menunggu persetujuan Admin | Sama | Lulus | Unit test auth |
| 4 | Akun aktif | Ganti password lama benar dan baru valid | Hash berubah; password lama tidak berlaku | Sama | Lulus | Unit test auth |
| 5 | Akun aktif | Ganti password lama salah | Ditolak | Ditolak | Lulus | Unit test auth |
| 6 | Database berisi rute | Login Admin, ubah data master | Berhasil untuk izin Admin | Berhasil | Lulus | Screenshot + unit test |
| 7 | Database berisi rute | Owner mencoba ubah rute | Ditolak; data rute sama | Ditolak; data tidak berubah | Lulus | `test_uas_pytest.py` |
| 8 | Database berisi rute | Pelanggan mencoba tambah rute | Ditolak sisi database | Jumlah rute tetap | Lulus | `test_uas_pytest.py` |
| 9 | Owner login | Membuka riwayat detail transaksi | Menu ditolak/semestinya tidak tersedia | Tidak tersedia | Lulus | Hak akses auth |
| 10 | Pemesanan aktif tersedia | Owner mencoba membatalkan pemesanan | Ditolak; status tetap aktif | Sama | Lulus | Unit test database |
| 11 | Pemesanan aktif | Admin/Pengawas membatalkan dengan alasan | Status batal, kursi kembali, pembatal/waktu/alasan tersimpan | Sama | Lulus | Unit test pemesanan |
| 12 | Pemesanan aktif | Pelanggan mencoba membatalkan pesanan orang lain | Ditolak | Data tetap sama | Lulus | Unit test batas akun |
| 13 | Rentang periode berisi transaksi aktif/batal | Ubah periode dashboard | KPI periode berubah; KPI saat ini tetap | Logika teruji | Lulus | Unit test dashboard |
| 14 | Rentang kosong | Pilih periode tahun/kini tanpa data | Angka nol dengan keterangan jelas | Nol; tanpa pembagian nol | Lulus | Unit test periode kosong |
| 15 | Pembanding bernilai nol | Bandingkan periode | Keterangan pembanding nol; persentase tidak diarang | Sama | Lulus | Unit test pembanding nol |
| 16 | Data periode tersedia | Bandingkan kartu, tabel rute, prioritas, dan CSV | Angka berasal dari rekap yang sama; batal tidak dihitung | Konsisten | Lulus | Unit test CSV |
| 17 | Folder baru | Kloning/virtual environment/pasang requirements | Aplikasi dapat dijalankan | Sebagian dicatat pada README; validasi lokal | Perlu bukti screenshot | Terminal/lokal |
| 18 | Database kosong | Hapus database lalu jalankan aplikasi | Database, kursi, rute, jadwal, dan data simulasi dibuat | Sebagian ditetapkan fungsi init_db | Lulus unit | Unit test data contoh |
| 19 | URL live terbuka | Login tiap role dan uji alur | Tanpa traceback; peran terpisah; CSV dapat diunduh | Menunggu deployment | Belum/bukti live | Screenshot URL live |
| 20 | Repo publik | Periksa `.gitignore` dan commit | Tidak ada `.venv`, cache, database, atau secret | Konfigurasi `.gitignore` aktif | Perlu peninjauan GitHub | Repo GitHub |

Satu tabel wajib minimal 15; skenario di atas lebih lengkap. Tambahkan screenshot aktual pada kolom bukti saat tersedia.

## 3. Cakupan pengujian otomatis

- Hash bcrypt dan salt acak
- Login berhasil/gagal
- Akun nonaktif dan pending
- Ganti password
- Pembatasan role dan sesi
- Soft-cancel dan jejak pembatalan
- Kursi ganda dan trigger SQLite
- Rekap periode dan pembanding nol
- Data simulasi lintas periode
- KPI/CSV/daftar prioritas
