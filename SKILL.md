---
name: idx-trader-skill
description: Orchestrator dan router utama untuk riset pasar, pemindaian momentum, analisis teknikal Entry/TP/SL, manajemen risiko berbasis Lot, e-IPO, berita katalis, backtesting, Broker Summary, dan valuasi fundamental saham Bursa Efek Indonesia (BEI / IDX).
---

# `idx-trader-skill` — Router & Orchestrator Analisis Saham BEI (IDX)

Gunakan skill utama ini sebagai titik masuk (*router*) untuk menangani seluruh permintaan terkait analisis, *screening*, kalkulasi risiko, maupun riset saham **Bursa Efek Indonesia (BEI / IDX)**. Selalu jalankan skrip Python lokal yang sesuai dengan flag `--json`, lalu baca output JSON secara akurat tanpa mengarang atau menebak angka.

---

## Aturan Dasar Mekanisme Bursa Efek Indonesia (BEI)

1. **Format Ticker & Auto-Suffix `.JK`:** Gunakan kode 4 huruf kapital (contoh: `BBCA`, `BBRI`, `BUMI`, `ANDA`). Modul `shared/fetcher.py` otomatis menambahkan akhiran `.JK` untuk kueri Yahoo Finance dan mendukung fallback dinamis untuk emiten baru IPO.
2. **Satuan Lot:** `1 Lot = 100 lembar saham`. Seluruh perhitungan jumlah pembelian wajib dibulatkan ke bawah (*floor*) ke kelipatan 100 lembar.
3. **Fraksi Harga (*Tick Size*):** Seluruh level harga (`Entry`, `TP`, `SL`, `Support`, `Resistance`) wajib mengikuti fraksi BEI:
   - `< Rp200`: kelipatan **Rp1**
   - `Rp200 – < Rp500`: kelipatan **Rp2**
   - `Rp500 – < Rp2.000`: kelipatan **Rp5**
   - `Rp2.000 – < Rp5.000`: kelipatan **Rp10**
   - `>= Rp5.000`: kelipatan **Rp25**
4. **Batas Auto Rejection (ARA / ARB Simetris):**
   - `Rp50 – Rp200`: **35%**
   - `> Rp200 – Rp5.000`: **25%**
   - `> Rp5.000`: **20%**
   - Papan Pemantauan Khusus / *Full Call Auction* (`--fca`): **10%**
5. **Biaya Transaksi Default:** Fee beli **0,15%** (`0.0015`) dan fee jual **0,25%** (`0.0025`, sudah termasuk PPh final penjualan saham 0,1%).

---

## Routing Sub-Skill & Contoh Perintah CLI (`--json`)

Pilih sub-skill di bawah ini sesuai maksud pengguna, baca `SKILL.md` sub-skill terkait bila perlu detail tambahan, dan jalankan perintah CLI dengan `--json`:

| Kebutuhan Pengguna | Sub-Skill | Perintah CLI (`--json`) |
| --- | --- | --- |
| Cari saham momentum, RVOL tinggi, atau screening harian (`lq45`, `idx80`, `all`, kustom) | `idx-scanner` ([SKILL.md](./idx-scanner/SKILL.md)) | `python idx-scanner/scan.py --universe lq45 --min-vol-ratio 2.0 --json` |
| Analisis teknikal, titik Entry, TP1, TP2, SL, EMA, VWAP, atau saham baru IPO (`< 15` candle) | `idx-entry-exit` ([SKILL.md](./idx-entry-exit/SKILL.md)) | `python idx-entry-exit/analyze.py --ticker BBCA --tf 1d --json` |
| Hitung jumlah Lot optimal, modal terpakai, fee broker, dan rasio Risk-to-Reward | `idx-budget-risk` ([SKILL.md](./idx-budget-risk/SKILL.md)) | `python idx-budget-risk/risk_calc.py --capital 50000000 --risk-pct 1.5 --entry 9500 --sl 9200 --tp 10100 --json` |
| Cek berita terbaru & katalis aksi korporasi (Dividen, RUPS, Right Issue, UMA/Suspensi, MSCI) | `idx-news-catalyst` ([SKILL.md](./idx-news-catalyst/SKILL.md)) | `python idx-news-catalyst/news.py --ticker BBCA --limit 10 --json` |
| Simulasi penjatahan e-IPO (*pooling allotment*) & skenario ARA/ARB Hari ke-1 | `idx-ipo-radar` ([SKILL.md](./idx-ipo-radar/SKILL.md)) | `python idx-ipo-radar/ipo_calc.py --price 250 --order-lot 300 --pool-shares 50000000 --oversub 20 --json` |
| Pantau watchlist harga (`above`, `below`, `pct_gain`) dari file JSON | `idx-alerts` ([SKILL.md](./idx-alerts/SKILL.md)) | `python idx-alerts/alerts.py --config idx-alerts/alerts.example.json --json` |
| Simulasi *backtesting* strategi EMA/breakout pada data historis BEI | `idx-timemachine` ([SKILL.md](./idx-timemachine/SKILL.md)) | `python idx-timemachine/replay.py --ticker BBCA --days 60 --tf 15m --json` |
| Analisis tabel Broker Summary (screenshot/teks buyer vs seller), Smart Money Flow, & modal Top 3 Buyer | `idx-broker-summary` ([SKILL.md](./idx-broker-summary/SKILL.md)) | `python idx-broker-summary/broksum.py --file path/to/broksum.json --ticker BBCA --json` |
| Analisis valuasi fundamental (`PER`, `PBV`, `ROE`, `DER`, `Dividend Yield`, `Market Cap`) | `idx-fundamental` ([SKILL.md](./idx-fundamental/SKILL.md)) | `python idx-fundamental/fundamental.py --ticker BBCA --json` |

### Sinkronisasi Daftar Emiten
Jika diperlukan pembaruan daftar ~900+ emiten BEI pada `shared/idx_tickers.json`, jalankan:
```bash
python shared/sync_tickers.py --json
```

---

## Alur Kerja Orkestrasi yang Disarankan
- **Riset Lengkap Satu Saham:** Jalankan `idx-entry-exit` + `idx-fundamental` + `idx-news-catalyst` secara berurutan atau paralel, lalu lanjutkan ke `idx-budget-risk` jika pengguna menyertakan nominal modal.
- **Screening ke Eksekusi:** Mulai dari `idx-scanner` untuk menyaring kandidat likuid, lalu bedah kandidat teratas menggunakan `idx-entry-exit` dan `idx-budget-risk`.
- **Analisis Screenshot / Teks Broker Summary:** Ekstrak terlebih dahulu tabel *Top Buyer* dan *Top Seller* ke JSON, lalu wajib hitung melalui `idx-broker-summary/broksum.py --json` (jangan menghitung manual).

---

## Disclaimer Edukasi
Seluruh hasil analisis, proyeksi harga, simulasi e-IPO, dan *backtesting* dari `idx-trader-skill` disajikan **semata-mata untuk tujuan edukasi dan riset informasi**, bukan merupakan saran keuangan, rekomendasi, maupun ajakan untuk membeli atau menjual efek tertentu. Keputusan investasi dan risiko sepenuhnya berada di tangan pengguna (*Do Your Own Research / DYOR*).
