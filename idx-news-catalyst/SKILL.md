---
name: idx-news-catalyst
description: Mengumpulkan berita terbaru berbahasa Indonesia dan mengelompokkan katalis aksi korporasi emiten BEI (Dividen, RUPS, Right Issue, Laporan Keuangan, Suspensi/UMA, Rebalancing Indeks).
---

# `idx-news-catalyst` — Radar Berita & Katalis Emiten BEI

Gunakan skill ini ketika pengguna menanyakan berita terbaru, sentimen, atau katalis aksi korporasi suatu emiten BEI (dividen, RUPS, akuisisi/*right issue*, laporan keuangan, suspensi/UMA, atau *rebalancing* MSCI/FTSE/LQ45).

## Perintah CLI

Jalankan skrip dengan flag `--json`:

```bash
python idx-news-catalyst/news.py --ticker BBCA --limit 10 --json
```

### Parameter
- `--ticker <KODE>`: Kode emiten BEI 4 huruf (wajib).
- `--limit <int>`: Jumlah berita maksimal yang diambil dari Google News RSS Indonesia (default: `10`).
- `--no-strict`: Gunakan jika mencari berita emiten di luar `shared/idx_tickers.json`.

## Cara Menyajikan Hasil ke Pengguna
1. Jika `status == "error"`, laporkan `error_code` dan `message` secara jujur.
2. Kelompokkan berita berdasarkan `category_summary` dan `category` pada tiap item di `articles`.
3. Beri perhatian khusus jika terdapat berita kategori **Suspensi / UMA**, **Dividen**, atau **Akuisisi / Right Issue** karena berdampak langsung pada volatilitas dan risiko posisi.
4. Sertakan judul, sumber/tanggal, kategori katalis, dan tautan artikel.
