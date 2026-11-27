# LembarLensa

LembarLensa menyusun foto kegiatan praktikum atau tangkapan layar tugas menjadi lembar dokumentasi PDF A4. Editor berjalan di browser, dengan satu proyek tersimpan di perangkat yang menjalankan aplikasi.

![Editor LembarLensa dengan lima foto sintetis dan pratinjau A4](docs/desktop.jpg)

[Tampilan awal](docs/kosong.jpg) · [Pratinjau di layar 390 px](docs/ponsel.jpg) · [Pesan saat satu foto rusak](docs/validasi.jpg)

## Fitur

1. Tambahkan beberapa JPG atau PNG sekaligus, atau mulai dari lima foto sintetis melalui **Muat contoh**.
2. Tulis judul lembar dan keterangan foto, lalu atur urutannya dengan **Naik** dan **Turun**. Pilih foto untuk membuka halaman pratinjaunya.
3. Pilih susunan **2 × 2** atau **3 × 3**, periksa setiap halaman, lalu tekan **Unduh PDF**.
4. Buka kembali proyek yang sama setelah browser atau aplikasi ditutup. Perubahan dari tab lain memunculkan pesan dan memuat revisi terbaru.

## Menjalankan

Pasang Python 3.12 atau lebih baru. Ekstrak arsip dan buka terminal sekali di folder `lembarlensa` untuk memasang dependensi.

**Windows**

```powershell
py -3 -m pip install -r requirements.txt
py -3 app.py --open
```

Untuk pemakaian berikutnya, klik dua kali `Mulai-Windows.bat`. Jika terminal sudah menjalankan aplikasi, cukup buka `http://127.0.0.1:8765/` di browser.

**Linux dan macOS**

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python app.py --open
```

Biarkan terminal terbuka selama memakai editor. Aplikasi memakai loopback `127.0.0.1` dan menyimpan data secara default di `~/.lembarlensa/proyek.sqlite3`. Untuk membuka proyek terpisah, gunakan `--data ./dokumentasi-baru.sqlite3`. Gunakan `--port 8766` bila port bawaan sedang dipakai. Di Windows, jalankan opsi tersebut dengan `py -3 app.py`.

## Contoh

Klik **Muat contoh** pada proyek kosong. Lima foto sintetis berjudul *Dokumentasi ruang praktik* menghasilkan dua halaman pada susunan 2 × 2. Halaman pertama memuat empat foto dan halaman kedua memuat *Catatan serah terima*. Ubah ke 3 × 3 lalu tekan **Terapkan** untuk menempatkan kelima foto pada satu halaman. Berkas contoh juga tersedia dalam folder `examples/`.

## Jaminan dan batas penggunaan

**Impor berlangsung utuh.** Semua foto dalam satu batch dibaca dan divalidasi sebelum transaksi penyimpanan. Jika satu foto rusak atau revisinya sudah berubah, isi proyek, urutan, dan nomor revisi tetap seperti sebelum percobaan impor tersebut. Tes membandingkan byte PDF sebelum dan sesudah impor yang ditolak.

SQLite memakai `BEGIN IMMEDIATE` dan pemeriksaan nomor revisi untuk mencegah dua tab menimpa perubahan satu sama lain. Pratinjau dan PDF memakai pembagian halaman, posisi, dan pemenggalan teks dari perhitungan yang sama. Font PDF dan browser dapat sedikit berbeda. Ekspor berulang dari snapshot yang sama pada lingkungan dengan versi dependensi yang sama menghasilkan byte PDF yang identik.

- Batas satu proyek ialah 36 foto. Editor menerima maksimal 8 MiB dan 16 megapiksel per foto, serta 32 MiB total per batch.
- Foto JPEG atau PNG statis diputar sesuai orientasi EXIF. PNG transparan diberi latar putih. Salinan yang dipakai aplikasi berukuran maksimal 1.100 piksel pada sisi terpanjang, disimpan ulang sebagai JPEG tanpa metadata asal. Berkas asal tetap tersedia di lokasi semula.
- Judul maksimal 65 karakter dan keterangan maksimal 64 karakter, dengan dukungan karakter Windows-1252 agar dapat dicetak dengan font bawaan PDF.

## Struktur

| Berkas | Peran |
| --- | --- |
| `app.py` | Rute Flask, validasi permintaan, dan unduhan PDF |
| `imaging.py` | Validasi dan normalisasi foto serta teks |
| `storage.py` | Transaksi SQLite, snapshot, dan revisi proyek |
| `sheet.py` | Pembagian halaman A4 dan perenderan PDF dengan ReportLab |
| `web/` | Form, daftar foto, navigasi pratinjau, dan pesan hasil |
| `tests/` | Tes integrasi API dan Chromium |

## Pengujian

Jalankan dari folder proyek dengan Python yang dipakai untuk memasang dependensi.

```sh
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests -v
python -m playwright install chromium
python tests/browser_test.py
```

Jika Chromium sudah tersedia, variabel `LEMBARLENSA_CHROMIUM` dapat menunjuk ke executable-nya. Untuk menyimpan tangkapan layar, arahkan `LEMBARLENSA_SCREENSHOTS` ke folder yang sudah ada.

Pada 28 November 2026, 7 tes API dan 3 tes Chromium lulus di Linux. Cakupannya meliputi impor, keterangan, urutan, PDF A4, pemulihan dari SQLite, batch rusak, orientasi foto, dan konflik dua tab. Tes Chromium menjalankan HTTP lokal sungguhan, mengunduh PDF, dan memeriksa lebar tampilan 1.366, 390, serta 320 piksel. Peluncur Windows disertakan. Pengujian langsung di Windows belum dilakukan.
