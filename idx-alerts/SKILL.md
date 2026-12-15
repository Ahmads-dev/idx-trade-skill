---
name: idx-alerts
description: Memantau watchlist saham BEI dari file konfigurasi JSON dan mendeteksi harga yang menembus target (above, below, atau pct_gain).
---

# `idx-alerts` — Pemantau Watchlist & Peringatan Harga BEI

Gunakan skill ini ketika pengguna ingin memeriksa daftar *watchlist* atau aturan peringatan harga (`above`, `below`, `pct_gain`) dari file JSON konfigurasi.

## Perintah CLI

Jalankan skrip dengan flag `--json`:

```bash
python idx-alerts/alerts.py --config idx-alerts/alerts.example.json --json
```

### Parameter
- `--config <PATH>`: Path ke file JSON konfigurasi alert (default: `idx-alerts/alerts.example.json`).
- `--no-strict`: Gunakan jika ada ticker di watchlist yang belum terdaftar di `shared/idx_tickers.json`.

### Format Konfigurasi JSON
```json
{
  "alerts": [
    {"ticker": "BBCA", "condition": "above", "target": 10000, "note": "Breakout"},
    {"ticker": "BBRI", "condition": "below", "target": 4200, "note": "Support"},
    {"ticker": "ADRO", "condition": "pct_gain", "target": 3.0, "note": "Momentum"}
  ]
}
```

## Cara Menyajikan Hasil ke Pengguna
1. Jika `status == "error"`, laporkan `error_code` dan `message`.
2. Sorot terlebih dahulu daftar pada `triggered` (alert yang aktif/terpenuhi) lengkap dengan harga saat ini, perubahan persentase harian, dan catatan (`note`).
3. Ringkas status `not_triggered` dan laporkan jika ada item pada `errors`.
