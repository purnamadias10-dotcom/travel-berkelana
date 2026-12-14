# Rancangan Akses dan Dasbor

## 1. Matriks hak akses

| Tindakan | Admin / Petugas Loket | Owner / Pemilik | Pelanggan | Alasan bisnis |
|---|:---:|:---:|:---:|---|
| Lihat data master | Ya | Tidak | Terbatas | Petugas mengoperasikan pelanggan/rute/kursi |
| Catat pemesanan baru | Ya | Tidak | Ya | Pelanggan memesan profilnya sendiri; Admin dapat mencatat atas nama pelanggan |
| Ubah data master | Ya | Tidak | Tidak | Pemilik tidak mencampuri operasi harian |
| Batalkan transaksi | Tidak dari menu Petugas | Tidak | Pelanggan hanya miliknya, sebelum keberangkatan | Pembatalan operasional saat ini disediakan pada riwayat; aksi terlarang ditolak server |
| Kelola akun | Ya | Terbatas Admin pertama | Tidak | Admin mengelola akun; Owner hanya membuat Admin pertama |
| Baca dasbor Owner | Tidak | Ya | Tidak | Pemilik mengambil keputusan bisnis |
| Unduh CSV ringkasan | Tidak | Ya | Tidak | Hanya data ringkasan pemilik |
| Unduh riwayat detail | Ya | Tidak | Miliknya | Pemilik tidak boleh melihat transaksi terperinci |
| Ganti sandi sendiri | Ya | Ya | Ya | Setiap pengguna mengelola kredensial sendiri |

Catatan: implementasi kode saat ini memakai nama internal role `admin`, `pemilik`, dan `pelanggan`. Dalam dokumen dan demo dapat dipaparkan sebagai Petugas Loket, Pengambil Keputusan/Owner, dan Pelanggan.

## 2. Penolakan akses sisi server

### Skenario A
- Akun/role: `Owner` / `pemilik`
- Tindakan: mengubah rute
- Hasil: ditolak `Akses ditolak: role tidak diizinkan melakukan tindakan ini`
- Data tetap sama: tarif, kota, dan status rute tidak berubah.

### Skenario B
- Akun/role: `Pelanggan`
- Tindakan: menambah rute atau kursi
- Hasil: ditolak oleh dekorator role pada lapisan database
- Data tetap sama: jumlah rute dan kursi tidak berubah.

### Skenario C
- Akun/role: `Owner`
- Tindakan: membatalkan transaksi
- Hasil: ditolak
- Data tetap sama: status pemesanan tetap aktif.

## 3. Empat pertanyaan dasbor

| Pertanyaan | Jawaban |
|---|---|
| 1. Siapa pembaca dan keputusan apa yang diambil? | Owner membaca dasbor untuk menilai pendapatan, tiket aktif, rute, dan jadwal yang perlu ditindaklanjuti. |
| 2. Apa definisi dan sumber tiap KPI? | KPI periode dihitung dari transaksi aktif pada rentang tanggal; KPI kondisi dihitung dari seluruh data saat ini. Transaksi batal tidak dihitung. Sumber dasbor dan CSV memakai fungsi rekap yang sama. |
| 3. Kapan periode dipakai dan bagaimana pembanding setara? | Filter memilih rentang awal/akhir; pembanding memakai rentang setara. Bulan berjalan dibandingkan dengan jumlah hari berjalan yang setara. Periode kosong dan pembanding nol ditangani tanpa pembagian nol atau persentase karangan. |
| 4. Tindakan apa yang dipilih? | Owner mengevaluasi rute sepi, jadwal mendekat dengan kursi kosong terbanyak, lalu melakukan promosi atau penyesuaian jadwal. |

## 4. KPI

### KPI periode
- Jumlah transaksi aktif
- Jumlah tiket aktif
- Pendapatan aktif
- Rekap rute periode

### KPI kondisi saat ini
- Total pemesanan aktif
- Total tiket terjual aktif
- Total pendapatan aktif
- Rute aktif
- Kursi siap dijual
- Prioritas keberangkatan mendekat

Nilai kondisi saat ini tidak boleh berubah ketika filter periode dasbor berubah.
