---
name: idx-entry-exit
description: Menghitung level Entry, Take Profit (TP1, TP2), dan Stop Loss (SL) teknikal untuk saham BEI dengan pembulatan fraksi harga dan validasi batas ARA/ARB.
---

# `idx-entry-exit` — Analisis Teknikal Entry, TP & SL BEI

Gunakan skill ini ketika pengguna meminta analisis teknikal, titik beli (*entry*), target harga (*TP*), atau *stop loss* untuk suatu emiten BEI pada *timeframe* tertentu (`5m`, `15m`, `1h`, atau `1d`).

## Perintah CLI

Jalankan skrip dengan flag `--json`:

```bash
python idx-entry-exit/analyze.py --ticker BBCA --tf 1d --json
```

### Parameter
- `--ticker <KODE>`: Kode emiten BEI 4 huruf (contoh: `BBCA`, `BBRI`, `ADRO`).
- `--tf <5m|15m|1h|1d>`: *Timeframe* analisis (default: `1d`). Untuk *scalping* / *intraday*, gunakan `5m`, `15m`, atau `1h` (otomatis menghitung VWAP).
- `--fca`: Aktifkan jika saham berada di Papan Pemantauan Khusus / *Full Call Auction* (batas ARA/ARB 10%).
- `--no-strict`: Gunakan jika menganalisis emiten di luar `shared/idx_tickers.json`.

## Cara Menyajikan Hasil ke Pengguna
1. Jika `status == "error"`, laporkan `error_code` dan `message` tanpa mengarang angka.
2. Tampilkan ringkasan tren (`bias`: `BULLISH` / `NEUTRAL` / `BEARISH`), harga terakhir, serta indikator kunci (`EMA 9/21/50`, `VWAP` jika intraday, `ATR 14`, `Support`, `Resistance`).
3. Sajikan **Trading Plan** dengan angka persis dari `plan`:
   - **Entry**, **Stop Loss (SL)**, **TP1** (beserta rasio `rr_tp1`), **TP2** (beserta rasio `rr_tp2`).
   - Pastikan menyebut bahwa seluruh harga sudah disesuaikan dengan fraksi harga BEI dan berada di dalam batas **ARA / ARB** hari berjalan.
4. Tawarkan langkah lanjutan ke `idx-budget-risk` untuk menghitung jumlah **Lot** optimal sesuai modal pengguna.
