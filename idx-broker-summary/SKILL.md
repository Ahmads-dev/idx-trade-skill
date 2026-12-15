---
name: idx-broker-summary
description: Menganalisis Broker Summary (Top Buyer vs Top Seller), konsentrasi akumulasi/distribusi, pergeseran kepemilikan (Smart Money Flow), dan rata-rata modal Top 3 Buyer saham BEI.
---

# `idx-broker-summary` — Analisis Broker Summary & Bandarmologi BEI

Gunakan skill ini ketika pengguna mengirimkan data Broker Summary (baik berupa **screenshot gambar tabel Broker Summary** maupun **teks mentah tabel buyer/seller** dari aplikasi sekuritas seperti Stockbit, Ajaib, Mirae, IPOT, atau RTI).

## Aturan Wajib Ekstraksi Data
Jika pengguna mengirimkan **gambar/screenshot** atau **teks mentah** tabel Broker Summary:
1. **Jangan menebak-nebak atau menghitung manual.** Ekstrak terlebih dahulu seluruh baris *Top Buyer* dan *Top Seller* (`broker`, `net_lot`, `net_val`, `avg_price`) ke dalam struktur JSON yang valid.
2. Simpan ke file JSON sementara atau kirim langsung melalui argumen `--data` ke `broksum.py --json` agar kalkulasi dilakukan secara presisi oleh skrip.

### Format JSON Input
```json
{
  "ticker": "BBCA",
  "top_buyers": [
    {"broker": "ZP", "net_lot": 15000, "net_val": 14250000000, "avg_price": 9500},
    {"broker": "AK", "net_lot": 12000, "net_val": 11370000000, "avg_price": 9475},
    {"broker": "BK", "net_lot": 8000, "net_val": 7560000000, "avg_price": 9450}
  ],
  "top_sellers": [
    {"broker": "YP", "net_lot": 14000, "net_val": 13300000000, "avg_price": 9500},
    {"broker": "PD", "net_lot": 9000, "net_val": 8527500000, "avg_price": 9475},
    {"broker": "XL", "net_lot": 6000, "net_val": 5670000000, "avg_price": 9450}
  ]
}
```

## Perintah CLI

```bash
python idx-broker-summary/broksum.py --file path/to/broksum.json --ticker BBCA --json
```
Atau langsung via string JSON:
```bash
python idx-broker-summary/broksum.py --ticker BBCA --data "{\"top_buyers\":[...],\"top_sellers\":[...]}" --json
```

## Cara Menyajikan Hasil ke Pengguna
1. Laporkan status konsentrasi dari `concentration.status` (`Big Accumulation`, `Normal Accumulation`, `Neutral`, `Normal Distribution`, atau `Big Distribution`) beserta perbandingan **Top 1 / Top 3 / Top 5** Buyer vs Seller.
2. Jelaskan **Smart Money Flow** (`smart_money_flow.ownership_shift`): apakah terjadi akumulasi oleh `institutional_foreign` / `local_mm_insti` sementara `retail` menjual, atau sebaliknya.
3. Bandingkan `top3_buyer_weighted_avg_price` dengan `market_comparison.last_close` (selisih Rp dan %) untuk menunjukkan apakah harga pasar saat ini masih di bawah/dekat modal Top 3 Buyer atau sudah jauh di atasnya.
