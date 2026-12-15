# `idx-trader-skill`

Rangkaian **Agent Skills** untuk riset pasar, analisis teknikal, manajemen risiko berbasis Lot, analisis e-IPO, *backtesting*, valuasi fundamental, dan analisis *Broker Summary* khusus **Bursa Efek Indonesia (BEI / IDX)**.

## Fitur & Aturan BEI (`shared/`)
- **Normalisasi Ticker Otomatis (`.JK`)**: Validasi kode 4 huruf kapital terhadap `shared/idx_tickers.json` (50 emiten termasuk 45 konstituen LQ45).
- **Fraksi Harga (*Tick Size*)**: `< Rp200` (Rp1), `Rp200–<500` (Rp2), `Rp500–<2.000` (Rp5), `Rp2.000–<5.000` (Rp10), `>= Rp5.000` (Rp25).
- **Satuan Lot**: `1 Lot = 100 lembar saham`.
- **Batas ARA / ARB Simetris**: `35%` (`Rp50–Rp200`), `25%` (`> Rp200–Rp5.000`), `20%` (`> Rp5.000`), serta dukungan opsi `--fca` (`10%`).
- **Fee Transaksi Default**: Fee beli `0,15%`, fee jual `0,25%` (termasuk PPh final 0,1%).

## Daftar Skill
| Skill | Deskripsi | Perintah Contoh |
| --- | --- | --- |
| `idx-scanner` | Pemindai momentum & anomali volume (RVOL, RSI-14, likuiditas) | `python idx-scanner/scan.py --universe lq45 --min-vol-ratio 2.0 --json` |
| `idx-entry-exit` | Analisis teknikal Entry, TP1, TP2, SL (EMA, VWAP, ATR) | `python idx-entry-exit/analyze.py --ticker BBCA --tf 1d --json` |
| `idx-budget-risk` | *Position sizing* berbasis Lot & verifikasi *Risk-to-Reward* | `python idx-budget-risk/risk_calc.py --capital 50000000 --risk-pct 1.5 --entry 9500 --sl 9200 --tp 10100 --json` |
| `idx-news-catalyst` | Agregasi berita Google News RSS ID & klasifikasi katalis | `python idx-news-catalyst/news.py --ticker BBCA --limit 10 --json` |
| `idx-ipo-radar` | Estimasi penjatahan e-IPO (*pooling*) & simulasi ARA/ARB Hari-1 | `python idx-ipo-radar/ipo_calc.py --price 250 --order-lot 300 --pool-shares 50000000 --oversub 20 --json` |
| `idx-alerts` | Pemantau *watchlist* (`above`, `below`, `pct_gain`) dari JSON | `python idx-alerts/alerts.py --config idx-alerts/alerts.example.json --json` |
| `idx-timemachine` | Simulasi *backtesting* strategi EMA/breakout historis | `python idx-timemachine/replay.py --ticker BBCA --days 60 --tf 15m --json` |
| `idx-fundamental` | Valuasi fundamental (`PER`, `PBV`, `ROE`, `DER`, `Div Yield`, `Market Cap`) | `python idx-fundamental/fundamental.py --ticker BBCA --json` |
| `idx-broker-summary` | Analisis *Broker Summary*, konsentrasi akumulasi, *Smart Money Flow*, & modal Top 3 Buyer | `python idx-broker-summary/broksum.py --file sample.json --ticker BBCA --json` |

## Instalasi Dependensi

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
