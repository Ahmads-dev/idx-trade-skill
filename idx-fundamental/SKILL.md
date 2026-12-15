---
name: idx-fundamental
description: Menganalisis valuasi fundamental saham BEI (PER Trailing & Forward, PBV, ROE, DER, Dividend Yield, Market Cap) dari yfinance ticker.info serta menilai apakah valuasinya Murah, Wajar, atau Mahal.
---

# `idx-fundamental` — Analisis Valuasi Fundamental Emiten BEI

Gunakan skill ini ketika pengguna menanyakan fundamental atau valuasi suatu saham BEI (seperti PER, PBV, ROE, DER, *Dividend Yield*, *Market Cap*, atau apakah harga saham saat ini tergolong murah/wajar/mahal).

## Perintah CLI

Jalankan skrip dengan flag `--json`:

```bash
python idx-fundamental/fundamental.py --ticker BBCA --json
```

### Parameter
- `--ticker <KODE>`: Kode emiten BEI 4 huruf (wajib, contoh: `BBCA`, `BBRI`, `ADRO`).
- `--no-strict`: Gunakan jika menganalisis emiten yang belum terdaftar di `shared/idx_tickers.json`.

## Cara Menyajikan Hasil ke Pengguna
1. Jika `status == "error"`, laporkan `error_code` dan `message` tanpa mengarang angka.
2. Tampilkan tabel metrik fundamental dari `metrics`:
   - **Harga Saat Ini** (`current_price` dalam Rp, sudah disesuaikan fraksi harga BEI)
   - **PER Trailing & Forward** (`per_trailing`, `per_forward`)
   - **PBV** (`pbv`)
   - **ROE** (`roe_pct`%)
   - **DER** (`der_ratio`x / `der_pct`%)
   - **Dividend Yield** (`dividend_yield_pct`%)
   - **Market Cap** (`market_cap_trillion_idr` Triliun Rp)
3. Sajikan kesimpulan valuasi dari `valuation` (**Undervalued**, **Fair Value**, atau **Overvalued** berdasarkan benchmark `PBV < 1` dan `PER < 15`) beserta poin-poin alasan (`reasons`).
4. Jika array `warnings` tidak kosong (misalnya `INCOMPLETE_FINANCIAL_DATA`), sampaikan peringatan bahwa data laporan keuangan di Yahoo Finance tidak lengkap dan sebutkan metrik yang kosong.
5. Catatan: Untuk sektor perbankan/keuangan, ingatkan pengguna bahwa **DER** tinggi adalah hal wajar karena struktur dana pihak ketiga (DPK), sehingga penilaian utama lebih tepat bertumpu pada **PBV**, **PER**, dan **ROE**.
