---
name: idx-ipo-radar
description: Menganalisis klasifikasi pemesanan e-IPO BEI (ritel <= Rp100 juta vs non-ritel), estimasi penjatahan terpusat (pooling allotment), dan simulasi return ARA/ARB hari pertama listing.
---

# `idx-ipo-radar` — Simulator Penjatahan & Return e-IPO BEI

Gunakan skill ini ketika pengguna ingin menghitung estimasi penjatahan saham **e-IPO** di BEI berdasarkan nominal pemesanan, porsi *pooling*, dan rasio *oversubscription*, serta proyeksi profit/loss hari pertama *listing*.

## Perintah CLI

Jalankan skrip dengan flag `--json`:

```bash
python idx-ipo-radar/ipo_calc.py --price 250 --order-lot 300 --pool-shares 50000000 --oversub 20 --json
```

### Parameter
- `--price <HARGA_IPO>`: Harga penawaran IPO dalam Rupiah (wajib).
- `--order-lot <LOT>`: Jumlah pesanan dalam satuan Lot (1 Lot = 100 lembar).
- `--pool-shares <LEMBAR_POOLING>`: Total lembar saham pada porsi penjatahan terpusat (*pooling*).
- `--oversub <RASIO_OVERSUB>`: Estimasi rasio *oversubscription* pada *pooling* (misalnya `20` untuk 20x).
- `--buy-fee <float>`: Fee beli pasar perdana (default: `0.0`).
- `--sell-fee <float>`: Fee jual di pasar sekunder (default: `0.0025` / 0,25%).

## Cara Menyajikan Hasil ke Pengguna
1. Jika `status == "error"`, laporkan `error_code` dan `message`.
2. Tampilkan klasifikasi pesanan dari `classification`: **Ritel** (`<= Rp100 juta`, alokasi pool 1/3) atau **Non-Ritel** (`> Rp100 juta`, alokasi pool 2/3).
3. Tampilkan `allotment_estimate`: estimasi **Lot** yang didapat, persentase penjatahan, modal terpakai, dan estimasi dana *refund*.
4. Sajikan tabel `day1_scenarios` (**ARA Hari ke-1**, **+10%**, **Flat**, **-10%**, **ARB Hari ke-1**) lengkap dengan harga target, biaya jual, dan estimasi profit/loss bersih.
