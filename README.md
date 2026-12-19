# REMIND.me

Web app pengingat deadline tugas kuliah. Pengguna memasukkan tugas dan deadline,
lalu aplikasi mengirim email saat deadline mendekat (H-3, H-1, 3 jam sebelum).

## Menjalankan
Butuh Python 3.10 atau lebih baru.

    pip install -r requirements.txt
    python app.py

Buka http://127.0.0.1:5000. Di Mac/Linux, gunakan `python3` dan `pip3`.

## Mengaktifkan email asli
1. Aktifkan Verifikasi 2 Langkah di akun Google pengirim.
2. Buat App Password di pengaturan akun Google.
3. Salin `.env.example` menjadi `.env`, isi SMTP_USER dan SMTP_PASSWORD.
4. Jalankan ulang aplikasi, lalu klik "Kirim email tes".

File `.env` berisi kata sandi. Jangan diunggah ke GitHub (sudah ada di .gitignore).

Tanpa `.env`, email hanya dicetak di terminal (mode simulasi). Pengingat yang sudah
diproses dalam mode simulasi tidak dikirim ulang setelah email diaktifkan.

## Skenario demo
1. Daftar akun dengan email yang bisa kamu buka.
2. Klik "Kirim email tes".
3. Tambah tugas dengan deadline 2 jam dari sekarang.
4. Tunggu sekitar 1 menit lalu muat ulang: satu email masuk, label "3 jam sebelum"
   tertulis terkirim, dan jadwal yang sudah lewat tertulis dilewati.
5. Tandai selesai.

## Membuka dari HP
Isi `HOST=0.0.0.0` di `.env`, hubungkan HP dan laptop ke Wi-Fi yang sama, lalu buka
`http://ALAMAT-IP-LAPTOP:5000`. Lakukan hanya di jaringan yang kamu percaya, karena
koneksinya belum memakai HTTPS.

## Pengujian

    python -m unittest -v

## Struktur
| File | Isi |
|---|---|
| app.py | halaman web: akun dan tugas |
| reminder.py | aturan pengingat dan penjadwal |
| mailer.py | pengiriman email SMTP |
| db.py | tabel SQLite |
| config.py | pembaca file .env |
| templates/, static/ | tampilan |
| tests/ | pengujian otomatis |

## Keterbatasan
- Email hanya terkirim selama program berjalan. Untuk pemakaian 24 jam, perlu server.
- Alamat email pendaftar belum diverifikasi.
- Belum ada fitur lupa kata sandi.
- Semua waktu memakai WIB.
- Tugas diinput manual, belum tersambung ke Collabor UPJ.
- Memakai server bawaan Flask, cocok untuk demo, bukan untuk produksi.

---

## Bagian analisis algoritma (INF203, revisi naskah JITUS)

Folder ini juga memuat bahan eksperimen untuk naskah *Analisis Efisiensi Algoritma Penjadwalan Pengingat
Tenggat Tugas pada REMIND.me: Perbandingan Periodic Scan dan Min-Heap*.

| Berkas | Isi |
|---|---|
| `reminder.py` | **Baseline** periodic scan (tidak diubah) |
| `scheduling.py` | Model murni (tanpa SQL): `ScanScheduler` dan `HeapScheduler` (min-heap + versioning + lazy invalidation) |
| `heap_reminder.py` | Adaptor SQLite untuk heap (**usulan pembanding**, bukan fitur aplikasi) |
| `tests/` | 60 uji: kasus batas, invarian, uji pembeda acak scan vs heap, uji SQL, uji kegagalan |
| `benchmarks/` | Pembangkit dataset, benchmark lapis 1 (memori) dan lapis 2 (SQLite), simulasi SMTP, cakupan, analisis |
| `results/` | CSV mentah, ringkasan statistik, grafik, cakupan |

### Menjalankan dari lingkungan bersih (Python >= 3.12)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt            # Flask
pip install -r requirements-bench.txt      # matplotlib + pillow (hanya untuk grafik)
python3 -m unittest                        # 60 uji, ~10 detik
python3 benchmarks/mutation_check.py       # uji mutasi pada HeapScheduler
python3 benchmarks/coverage_report.py      # cakupan baris dan cabang (sys.monitoring)
```

Benchmark (tiap perintah < 5 menit; hasil ditambahkan ke `results/*.csv`; hapus CSV lama bila mengulang):

```bash
python3 benchmarks/bench_l1.py --mode cycle  --n 100 1000 10000 --reps 30
python3 benchmarks/bench_l1.py --mode cycle  --n 100000 --rho 0 0.01 --reps 30
python3 benchmarks/bench_l1.py --mode cycle  --n 100000 --rho 0.5 1.0 --reps 30
python3 benchmarks/bench_l1.py --mode update --n 1000 10000 --reps 30
python3 benchmarks/bench_l1.py --mode update --n 100000 --reps 30
python3 benchmarks/bench_l2.py --n 100 1000 10000 --reps 30        # database di /dev/shm (tmpfs)
python3 benchmarks/bench_l2.py --n 100000 --rho 0 0.01 --reps 10   # lalu 0.5 dan 1.0 pada panggilan terpisah
python3 benchmarks/commit_cost.py
python3 benchmarks/sim_smtp.py --seeds 10                          # SIMULASI, bukan pengukuran
python3 benchmarks/fault_report.py
python3 benchmarks/analyze.py && python3 benchmarks/diagrams.py    # ringkasan statistik dan grafik
```

Format CSV mentah: `algorithm, N, due_ratio, seed, repetition, phase, elapsed_ns, event_count, memory_bytes,
edit_ratio, heap_len`. Seed dataset = `20261219 + repetition` (sama untuk kedua algoritma pada satu repetisi).

### Batasan yang perlu dipahami

* Tidak ada email nyata yang dikirim pada pengujian maupun benchmark; pengiriman memakai fungsi pengganti.
* Heap mengasumsikan satu proses pekerja dan setiap perubahan tugas diikuti `refresh_task()`.
  Dua pekerja pada baseline menghasilkan email ganda (lihat `results/two_workers.csv`).
* Jaminan pengiriman adalah *at-least-once*, bukan *exactly-once*: SMTP dan SQLite bukan satu transaksi.
* Benchmark lapis 2 memakai tmpfs agar yang terukur adalah CPU+SQL; biaya commit disk diukur terpisah.
* Jangan mengunggah `.env`, folder `data/`, atau kredensial SMTP ke repositori publik (sudah ada di `.gitignore`).
