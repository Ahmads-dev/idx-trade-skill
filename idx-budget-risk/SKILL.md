---
name: idx-budget-risk
description: Menghitung position sizing berbasis Lot BEI (100 lembar), modal terpakai termasuk fee broker, estimasi profit/loss bersih, dan kelayakan Risk-to-Reward.
---

# `idx-budget-risk` — Kalkulator Manajemen Modal & Risiko BEI

Gunakan skill ini ketika pengguna ingin menghitung berapa **Lot** saham BEI yang ideal dibeli berdasarkan modal, batas risiko per transaksi (`risk-pct`), serta level `entry`, `sl`, dan `tp`.

## Perintah CLI

Jalankan skrip dengan flag `--json`:

```bash
python idx-budget-risk/risk_calc.py --capital 50000000 --risk-pct 1.5 --entry 9500 --sl 9200 --tp 10100 --json
```

### Parameter
- `--capital <IDR>`: Total modal trading dalam Rupiah (wajib).
- `--risk-pct <float>`: Persentase risiko maksimal dari total modal per transaksi (default: `1.5`).
- `--entry <HARGA>`: Harga rencana beli (otomatis dibulatkan ke fraksi harga BEI).
- `--sl <HARGA>`: Harga *Stop Loss* (harus lebih rendah dari `entry`).
- `--tp <HARGA>`: Harga *Take Profit* (harus lebih tinggi dari `entry`).
- `--buy-fee <float>`: Fee beli broker (default: `0.0015` / 0,15%).
- `--sell-fee <float>`: Fee jual broker + PPh final (default: `0.0025` / 0,25%).

## Cara Menyajikan Hasil ke Pengguna
1. Jika `status == "error"`, laporkan `error_code` dan `message`.
2. Tampilkan rincian dari `sizing` dan `outcomes`:
   - **Rekomendasi Pembelian**: `recommended_lots` Lot (`shares` lembar)
   - **Total Modal Terpakai**: `capital_used_idr` (termasuk `buy_fee_idr`) dan porsi portofolio (`portfolio_allocation_pct`%)
   - **Estimasi Rugi Bersih (jika kena SL)**: `estimated_net_loss_idr` (sudah termasuk fee jual)
   - **Estimasi Profit Bersih (jika kena TP)**: `estimated_net_profit_idr` (sudah termasuk fee jual)
   - **Rasio Risk-to-Reward**: `1 : gross_risk_reward` (dan bersih `1 : net_risk_reward`)
3. Jika array `warnings` tidak kosong (misalnya `LOW_RISK_REWARD` di bawah `1:1.5`, `OVER_CONCENTRATION` di atas `30%`, atau `INSUFFICIENT_RISK_BUDGET`), sorot peringatan tersebut dengan jelas agar pengguna dapat menyesuaikan rencana transaksi.
