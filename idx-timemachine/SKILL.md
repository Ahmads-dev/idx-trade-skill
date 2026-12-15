---
name: idx-timemachine
description: Menjalankan simulasi backtesting strategi EMA/breakout pada data historis saham BEI dengan memperhitungkan fraksi harga, satuan Lot, dan fee broker.
---

# `idx-timemachine` — Simulasi Backtesting Saham BEI

Gunakan skill ini ketika pengguna ingin menguji performa historis (*backtest*) strategi *trading* pada suatu saham BEI dengan aturan fraksi harga, pembelian berbasis Lot (100 lembar), serta fee beli/jual BEI.

## Perintah CLI

Jalankan skrip dengan flag `--json`:

```bash
python idx-timemachine/replay.py --ticker BBCA --days 60 --tf 15m --json
```

### Parameter
- `--ticker <KODE>`: Kode emiten BEI 4 huruf (wajib).
- `--days <int>`: Jumlah hari historis (default: `60`). Catatan: untuk `5m` dan `15m`, Yahoo Finance membatasi data maksimal `60` hari.
- `--tf <5m|15m|1h|1d>`: *Timeframe* candlestick (default: `15m`).
- `--capital <IDR>`: Modal awal simulasi dalam Rupiah (default: `100000000` / Rp100 juta).
- `--sl-pct <float>`: Batas *Stop Loss* dalam desimal (default: `0.02` / 2%).
- `--tp-pct <float>`: Target *Take Profit* dalam desimal (default: `0.04` / 4%).
- `--no-strict`: Gunakan jika menguji emiten di luar `shared/idx_tickers.json`.

## Cara Menyajikan Hasil ke Pengguna
1. Jika `status == "error"`, laporkan `error_code` dan `message`.
2. Tampilkan metrik utama dari `summary`:
   - **Total Transaksi** (`total_trades`), **Win Rate** (`win_rate_pct`%), **Profit Factor** (`profit_factor`), dan **Max Drawdown** (`max_drawdown_pct`%).
   - **Total Net PnL** (`total_net_pnl_idr`) dan **Total Return** (`total_return_pct`%) setelah memperhitungkan fee beli (0,15%) dan fee jual (0,25%).
3. Sajikan beberapa contoh transaksi terbaru dari `trades` (tanggal masuk/keluar, harga beli/jual, jumlah Lot, alasan keluar `STOP_LOSS`/`TAKE_PROFIT`/`EMA_CROSS_DOWN`, dan PnL bersih).
4. Ingatkan bahwa hasil *backtest* historis bukan jaminan performa di masa depan.
