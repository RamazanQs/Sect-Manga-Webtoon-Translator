# Webtoon Ceviri

Aplikasi Windows sederhana untuk menerjemahkan halaman webtoon dan membacanya dari atas ke bawah.

[English](README.md) | [Türkçe](README_TR.md) | [简体中文](README_ZH.md) | [Español](README_ES.md) | [Français](README_FR.md) | [Русский](README_RU.md) | [日本語](README_JA.md) | [한국어](README_KO.md) | [Português](README_PT.md) | Indonesia | [Tiếng Việt](README_VI.md)

## Tentang proyek ini

Proyek ini dibuat dengan bantuan kecerdasan buatan.

Proyek ini terinspirasi dari [BallonsTranslator](https://github.com/dmMaze/BallonsTranslator) dan memakai kode proyek itu. BallonsTranslator adalah proyek sumber terbuka yang terpisah. Aplikasi ini bukan rilis resmi BallonsTranslator.

Penulisnya bukan pengembang perangkat lunak. Ini aplikasi sederhana untuk menyelesaikan masalah yang dialami penulis dan pembaca lain: mendapatkan satu bab, menerjemahkannya, lalu membaca hasilnya tanpa halaman berantakan.

Terjemahan mesin bisa salah. Jika Anda membagikan halaman terjemahan dan belum ada orang yang memeriksanya, tuliskan bahwa itu terjemahan mesin.

## Demo

Cara memakai aplikasi. Halaman dibuka, halaman yang dipilih dipratinjau, dan halaman bisa diedit:

![Membuka halaman, melihat pratinjau terjemahan, dan mengedit halaman](docs/kullanim.gif)

Hasil terjemahan. Halaman kiri adalah asli. Halaman kanan adalah terjemahan mesin:

![Halaman asli di samping halaman terjemahan](docs/sonuc.gif)

Membaca bab yang disimpan dari atas ke bawah. Tekan F untuk beralih antara terjemahan dan asli:

![Membaca bab dan beralih dengan F](docs/okuma.gif)

Gambar ini adalah contoh dari bab yang diterjemahkan mesin.

## Fungsinya

- Membuka PDF, gambar, atau folder halaman.
- Menampilkan halaman agar urutannya bisa diubah atau halaman bisa dihapus.
- Pratinjau hanya menerjemahkan halaman yang dipilih.
- Menerjemahkan semua halaman dan menyimpan hasilnya.
- Membuat pembaca vertikal, `oku.html`. Tombol `F` berganti antara halaman asli dan terjemahan.
- Juga bisa menyimpan halaman terjemahan sebagai PDF.
- Menyertakan ekstensi Webtoon PDF Downloader untuk menyimpan gambar webtoon sebagai PDF.

Paket lengkap sudah berisi mesin terjemahan. BallonsTranslator tidak perlu dipasang terpisah.

## Persyaratan

- Windows 10 atau Windows 11, 64-bit
- Paket lengkap, dengan folder `motor` di samping aplikasi
- GPU NVIDIA bersifat opsional. Jika CUDA tidak ada, terjemahan memakai CPU dan lebih lambat.

Paket Windows ini tidak berjalan di macOS.

## Menjalankan aplikasi

1. Simpan `Launch Webtoon Translator.bat`, `app`, `fonts`, dan `motor` bersama-sama.
2. Klik dua kali `Launch Webtoon Translator.bat`.
3. Saat pertama dibuka, tunggu sampai mesin dan model selesai diunduh. Pembukaan berikutnya tidak mengunduh ulang. Program terjemahan lain tidak diperlukan.

Paket kecil mengunduh mesin saat pertama dibuka, jadi berkasnya tetap kecil. GitHub tidak dapat menyimpan berkas lebih dari 100 MB di repositori biasa. Sumber di repositori ini adalah aplikasi, ekstensi, font, dan kode mesin yang sudah diubah. Unduh paket Windows yang bisa dijalankan dari halaman [Releases](https://github.com/RamazanQs/Sect-Manga-Webtoon-Translator/releases).

## Menyimpan bab sebagai PDF

Anda bisa memakai PDF yang sudah ada.

Jika bab terbuka di peramban, Anda bisa memakai ekstensi yang disertakan atau ekstensi web-ke-PDF maupun Save as PDF apa pun.

### Ekstensi bawaan: Webtoon PDF Downloader

1. Buka `chrome://extensions` di Chrome, atau `edge://extensions` di Edge.
2. Nyalakan mode pengembang.
3. Pilih Muat yang belum dikemas.
4. Pilih folder `Webtoon PDF Downloader`.
5. Buka bab webtoon.
6. Klik ekstensi.
7. Klik Cari gambar, lalu Simpan gambar terpilih sebagai PDF.
8. Simpan halaman ini sebagai PDF juga bisa dipakai. Jika gambar webtoon ditemukan, setiap halaman PDF memakai ukuran gambar itu.

PDF disimpan di folder Unduhan dengan nama judul halaman.

### Ekstensi PDF lain

Anda juga bisa memakai ekstensi web-ke-PDF, Save as PDF, atau cetak ke PDF apa pun. Simpan bab sebagai PDF, lalu buka PDF itu di Webtoon Ceviri. Ekstensi bawaan tidak wajib.

## Menerjemahkan

1. Klik Pilih PDF, atau pilih gambar atau folder.
2. Periksa urutan halaman. Klik nomor halaman untuk mengubah urutan. Pakai tombol tempat sampah untuk menghapus halaman.
3. Pilih satu halaman dan klik Pratinjau untuk menerjemahkan halaman itu saja.
4. Jika pratinjau sudah sesuai, klik Terjemahkan dan simpan.
5. Tunggu sampai selesai. Proses pertama bisa lebih lama.

Pengaturan:

- Bahasa aplikasi dan bahasa terjemahan
- Font, dengan contoh langsung
- Kunci API Yandex bersifat opsional. Jika kosong, aplikasi memakai terjemahan Yandex tanpa kunci.
- ChatGPT dan Gemini memerlukan kunci API Anda sendiri
- Glosarium bersifat opsional. Satu baris satu entri: `sumber->terjemahan`

## Membaca hasil

1. Buka folder keluaran.
2. Buka `oku.html` untuk membaca bab dari atas ke bawah.
3. Tekan `F`, atau pakai tombol, untuk berganti antara terjemahan dan halaman asli.
4. Jika PDF diminta, PDF terjemahan ada di folder yang sama.

Jika satu halaman salah, buka Edit halaman, perbaiki, lalu simpan halaman itu lagi.

## Lisensi

BallonsTranslator memakai GNU General Public License v3. Karena aplikasi ini menyertakan dan mengubah mesin itu, proyek ini diterbitkan dengan lisensi yang sama. Lihat [LICENSE](LICENSE).

## Kredit

- [BallonsTranslator](https://github.com/dmMaze/BallonsTranslator) oleh dmMaze, mesin terjemahan komik yang menjadi dasar aplikasi ini.
- Font yang disertakan dipakai untuk penataan teks terjemahan. Saat dibagikan ulang, sertakan lisensi asli setiap font.
