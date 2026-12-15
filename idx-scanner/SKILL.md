---
name: idx-scanner
description: Memindai saham Bursa Efek Indonesia (BEI / IDX) untuk menemukan anomali volume (RVOL) dan momentum jangka pendek yang likuid.
---

# `idx-scanner` — Pemindai Momentum & Anomali Volume BEI

Gunakan skill ini ketika pengguna ingin mencari saham Indonesia yang sedang mengalami lonjakan volume, momentum naik, atau *watchlist* harian dari indeks `LQ45`, `IDX80`, `all`, atau daftar kode emiten kustom.

## Perintah CLI

Jalankan skrip dengan flag `--json` agar seluruh angka dapat dibaca secara presisi:

```bash
python idx-scanner/scan.py --universe lq45 --min-vol-ratio 2.0 --json
```

### Parameter Opsional
- `--universe <lq45|idx80|all|KODE1,KODE2>`: Target emiten (default: `lq45`). Untuk daftar kustom, pisahkan kode 4 huruf dengan koma (contoh: `BBCA,BBRI,BMRI,ADRO`).
- `--min-vol-ratio <float>`: Rasio minimal volume hari ini terhadap rata-rata volume 20 hari (default: `2.0`). Jika pasar sepi dan tidak ada hasil, turunkan ke `1.2` atau `1.5`.
- `--min-value <float>`: Nilai transaksi harian minimal dalam Rupiah (default: `5000000000` / Rp5 miliar) untuk menyaring saham tidak likuid.
- `--top <int>`: Jumlah kandidat teratas yang ditampilkan (default: `15`).
- `--no-strict`: Gunakan jika memindai ticker kustom yang belum terdaftar di `shared/idx_tickers.json`.

## Cara Menyajikan Hasil ke Pengguna
1. Periksa field `status`. Jika `"error"`, sampaikan `error_code` dan `message` secara jujur.
2. Jika `matched_count == 0`, sarankan untuk menurunkan `--min-vol-ratio` (misalnya `1.2`) dan jalankan ulang.
3. Sajikan hasil dalam tabel ringkas berisi: **Kode**, **Harga Penutupan (Rp)**, **Perubahan (%)**, **RVOL**, **RSI(14)**, **Nilai Transaksi (Miliar Rp)**, serta batas **ARA / ARB** hari berjalan.
4. Tawarkan langkah lanjutan ke `idx-entry-exit` untuk menganalisis level *Entry/TP/SL* pada saham pilihan pengguna.
