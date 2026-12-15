"""IDX technical entry, take-profit, and stop-loss analyzer."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from shared.fetcher import fetch_ohlcv  # noqa: E402
from shared.rules_idx import (  # noqa: E402
    calculate_ara_arb,
    get_tick_size,
    is_within_ara_arb,
    round_to_tick,
)

TIMEFRAME_MAP: dict[str, tuple[str, str]] = {
    "5m": ("5d", "5m"),
    "15m": ("1mo", "15m"),
    "1h": ("3mo", "1h"),
    "1d": ("6mo", "1d"),
}


def compute_ema(values: list[float], period: int) -> float | None:
    """Compute the latest Exponential Moving Average (EMA) value."""
    if not values or len(values) < period:
        return None
    alpha = 2.0 / (period + 1)
    ema = sum(values[:period]) / period
    for price in values[period:]:
        ema = (price * alpha) + (ema * (1.0 - alpha))
    return round(ema, 2)


def compute_atr(records: list[dict[str, Any]], period: int = 14) -> float | None:
    """Compute Average True Range (ATR) over the given period."""
    if len(records) < period + 1:
        return None

    true_ranges: list[float] = []
    for i in range(1, len(records)):
        high = float(records[i]["high"])
        low = float(records[i]["low"])
        prev_close = float(records[i - 1]["close"])
        tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
        true_ranges.append(tr)

    atr = sum(true_ranges[:period]) / period
    for tr in true_ranges[period:]:
        atr = ((atr * (period - 1)) + tr) / period
    return round(atr, 2)


def compute_intraday_vwap(records: list[dict[str, Any]]) -> float | None:
    """Compute VWAP for the latest trading day in intraday records."""
    if not records:
        return None
    latest_day = str(records[-1]["date"])[:10]
    day_bars = [r for r in records if str(r["date"])[:10] == latest_day]
    if not day_bars:
        day_bars = records

    cum_pv = 0.0
    cum_vol = 0
    for bar in day_bars:
        typical = (float(bar["high"]) + float(bar["low"]) + float(bar["close"])) / 3.0
        vol = int(bar["volume"])
        cum_pv += typical * vol
        cum_vol += vol

    if cum_vol <= 0:
        return None
    return round(cum_pv / cum_vol, 2)


def _resolve_prev_close(records: list[dict[str, Any]], tf: str) -> float:
    if tf == "1d":
        return float(records[-2]["close"]) if len(records) >= 2 else float(records[-1]["open"])

    latest_day = str(records[-1]["date"])[:10]
    for bar in reversed(records[:-1]):
        if str(bar["date"])[:10] != latest_day:
            return float(bar["close"])
    return float(records[0]["open"])


def _determine_bias(
    price: float,
    ema9: float | None,
    ema21: float | None,
    ema50: float | None,
    vwap: float | None,
) -> str:
    score = 0
    if ema9 is not None and price > ema9:
        score += 1
    elif ema9 is not None and price < ema9:
        score -= 1

    if ema9 is not None and ema21 is not None:
        score += 1 if ema9 > ema21 else -1

    if ema21 is not None and ema50 is not None:
        score += 1 if ema21 > ema50 else -1

    if vwap is not None:
        score += 1 if price >= vwap else -1

    if score >= 2:
        return "BULLISH"
    if score <= -2:
        return "BEARISH"
    return "NEUTRAL"


def _analyze_ipo_early_listing(
    data: dict[str, Any],
    records: list[dict[str, Any]],
    tf: str,
    is_fca: bool,
) -> dict[str, Any]:
    """Fallback analysis for newly listed IPO stocks with 1-14 candles."""
    last_close = float(records[-1]["close"])
    current_price = round_to_tick(last_close, "nearest")
    prev_close = _resolve_prev_close(records, tf)

    ipo_high = round_to_tick(max(float(r["high"]) for r in records), "up")
    ipo_low = round_to_tick(min(float(r["low"]) for r in records), "down")
    ipo_mid = round_to_tick((ipo_high + ipo_low) / 2.0, "nearest")
    range_pct = round(((ipo_high - ipo_low) / ipo_low) * 100.0, 2) if ipo_low > 0 else 0.0

    ara_arb_today = calculate_ara_arb(prev_close, is_fca=is_fca)
    next_day_ara_arb = calculate_ara_arb(current_price, is_fca=is_fca)

    # Estimate Support/Resistance from IPO range, aligned to IDX ticks.
    support_fib = round_to_tick(ipo_low + 0.382 * (ipo_high - ipo_low), "down")
    support_levels = sorted({ipo_low, support_fib})
    resistance_levels = sorted({ipo_high, next_day_ara_arb["ara"]})

    entry = current_price
    sl = max(next_day_ara_arb["arb"], ipo_low)
    if sl >= entry and entry > next_day_ara_arb["arb"]:
        sl = max(next_day_ara_arb["arb"], round_to_tick(max(1.0, entry - get_tick_size(entry)), "down"))

    risk = max(entry - sl, get_tick_size(entry))
    tp1 = min(next_day_ara_arb["ara"], max(ipo_high, round_to_tick(entry + 1.5 * risk, "up")))
    tp2 = min(next_day_ara_arb["ara"], max(tp1, round_to_tick(entry + 2.5 * risk, "up")))
    actual_risk = entry - sl

    return {
        "status": "ok",
        "analysis_mode": "ipo_early_listing",
        "ticker": data["ticker"],
        "yf_ticker": data["yf_ticker"],
        "timeframe": tf,
        "meta": data["meta"],
        "note": (
            f"Emiten hanya memiliki {len(records)} candle (< 15). "
            "Menggunakan mode ipo_early_listing berbasis rentang harga sejak IPO."
        ),
        "current_price": current_price,
        "prev_close": round_to_tick(prev_close, "nearest"),
        "ara_arb": ara_arb_today,
        "next_day_ara_arb": next_day_ara_arb,
        "ipo_early_listing": {
            "candles_available": len(records),
            "first_date": records[0]["date"],
            "latest_date": records[-1]["date"],
            "high_since_ipo": ipo_high,
            "low_since_ipo": ipo_low,
            "midpoint": ipo_mid,
            "range_pct": range_pct,
            "estimated_support_levels": support_levels,
            "estimated_resistance_levels": resistance_levels,
        },
        "plan": {
            "entry": entry,
            "sl": sl,
            "tp1": tp1,
            "tp2": tp2,
            "risk_per_share": actual_risk,
            "rr_tp1": round((tp1 - entry) / actual_risk, 2) if actual_risk > 0 else 0.0,
            "rr_tp2": round((tp2 - entry) / actual_risk, 2) if actual_risk > 0 else 0.0,
        },
    }


def analyze_entry_exit(
    ticker: str,
    tf: str = "1d",
    is_fca: bool = False,
    strict: bool = True,
) -> dict[str, Any]:
    """Perform technical analysis and generate IDX-compliant Entry/TP/SL levels."""
    if tf not in TIMEFRAME_MAP:
        return {
            "status": "error",
            "ticker": ticker,
            "error_code": "INVALID_TIMEFRAME",
            "message": f"Unsupported timeframe '{tf}'. Choose from: {', '.join(TIMEFRAME_MAP)}.",
        }

    period, interval = TIMEFRAME_MAP[tf]
    data = fetch_ohlcv(ticker, period=period, interval=interval, strict=strict)
    if data.get("status") != "ok":
        return data

    records = data["records"]
    if not records:
        return {
            "status": "error",
            "ticker": data["ticker"],
            "error_code": "INSUFFICIENT_DATA",
            "message": "No candlestick bars returned.",
        }

    if len(records) < 15:
        return _analyze_ipo_early_listing(data, records, tf=tf, is_fca=is_fca)

    closes = [float(r["close"]) for r in records]
    lookback = records[-20:] if len(records) >= 20 else records
    raw_support = min(float(r["low"]) for r in lookback)
    raw_resistance = max(float(r["high"]) for r in lookback)

    support = round_to_tick(raw_support, "down")
    resistance = round_to_tick(raw_resistance, "up")

    ema9 = compute_ema(closes, 9)
    ema21 = compute_ema(closes, 21)
    ema50 = compute_ema(closes, 50)
    atr14 = compute_atr(records, 14) or float(get_tick_size(closes[-1]) * 3)
    vwap = compute_intraday_vwap(records) if tf != "1d" else None

    last_close = closes[-1]
    prev_close = _resolve_prev_close(records, tf)
    ara_arb = calculate_ara_arb(prev_close, is_fca=is_fca)
    ara = ara_arb["ara"]
    arb = ara_arb["arb"]

    current_price = round_to_tick(last_close, "nearest")
    entry = min(ara, max(arb, current_price))

    # Stop Loss: use max of ATR-based stop or just below support, clamped to >= ARB.
    atr_stop = entry - (1.5 * atr14)
    support_stop = (support - get_tick_size(support)) if support < entry else atr_stop
    raw_sl = max(atr_stop, support_stop)
    sl = round_to_tick(max(1.0, raw_sl), "down")
    if sl >= entry and entry > arb:
        sl = round_to_tick(max(1.0, entry - get_tick_size(entry)), "down")
    sl = max(arb, sl)

    risk = max(entry - sl, get_tick_size(entry))

    # Take Profit levels: 1.5R (or resistance if higher) and 2.5R, capped at ARA.
    raw_tp1 = max(entry + (1.5 * risk), float(resistance) if resistance > entry else 0.0)
    raw_tp2 = entry + (2.5 * risk)

    tp1 = min(ara, round_to_tick(raw_tp1, "up"))
    if tp1 <= entry and entry < ara:
        tp1 = min(ara, round_to_tick(entry + get_tick_size(entry), "up"))

    tp2 = min(ara, round_to_tick(raw_tp2, "up"))
    if tp2 < tp1:
        tp2 = tp1

    actual_risk = entry - sl
    rr_tp1 = round((tp1 - entry) / actual_risk, 2) if actual_risk > 0 else 0.0
    rr_tp2 = round((tp2 - entry) / actual_risk, 2) if actual_risk > 0 else 0.0

    bias = _determine_bias(last_close, ema9, ema21, ema50, vwap)

    return {
        "status": "ok",
        "analysis_mode": "standard_technical",
        "ticker": data["ticker"],
        "yf_ticker": data["yf_ticker"],
        "timeframe": tf,
        "meta": data["meta"],
        "bias": bias,
        "current_price": current_price,
        "prev_close": round_to_tick(prev_close, "nearest"),
        "ara_arb": ara_arb,
        "indicators": {
            "ema_9": ema9,
            "ema_21": ema21,
            "ema_50": ema50,
            "vwap": vwap,
            "atr_14": atr14,
            "support_20": support,
            "resistance_20": resistance,
        },
        "plan": {
            "entry": entry,
            "sl": sl,
            "tp1": tp1,
            "tp2": tp2,
            "risk_per_share": actual_risk,
            "rr_tp1": rr_tp1,
            "rr_tp2": rr_tp2,
            "all_levels_within_ara_arb": all(
                is_within_ara_arb(lvl, prev_close, is_fca=is_fca)
                for lvl in (entry, sl, tp1, tp2)
            ),
        },
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Analyze IDX stock technicals and compute tick-aligned Entry/TP/SL."
    )
    parser.add_argument("--ticker", type=str, required=True, help="IDX ticker code (e.g. BBCA).")
    parser.add_argument(
        "--tf",
        type=str,
        default="1d",
        choices=list(TIMEFRAME_MAP.keys()),
        help="Chart timeframe (default: 1d).",
    )
    parser.add_argument(
        "--fca",
        action="store_true",
        help="Apply FCA 10%% ARA/ARB limits.",
    )
    parser.add_argument(
        "--no-strict",
        action="store_true",
        help="Skip local idx_tickers.json validation.",
    )
    parser.add_argument("--json", action="store_true", help="Output result as JSON.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    result = analyze_entry_exit(
        ticker=args.ticker,
        tf=args.tf,
        is_fca=args.fca,
        strict=not args.no_strict,
    )

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        if result["status"] != "ok":
            print(f"Error [{result.get('error_code')}]: {result.get('message')}", file=sys.stderr)
            return 1
        plan = result["plan"]
        if result.get("analysis_mode") == "ipo_early_listing":
            ipo = result["ipo_early_listing"]
            nxt = result["next_day_ara_arb"]
            print(
                f"{result['ticker']} ({result['timeframe']}) [IPO EARLY LISTING: {ipo['candles_available']} bars] | "
                f"Last: Rp{result['current_price']:,d}"
            )
            print(
                f"  IPO High/Low: Rp{ipo['high_since_ipo']:,d} / Rp{ipo['low_since_ipo']:,d} | "
                f"Support: {ipo['estimated_support_levels']} | Resistance: {ipo['estimated_resistance_levels']}"
            )
            print(
                f"  Next-Day ARA/ARB: Rp{nxt['ara']:,d} / Rp{nxt['arb']:,d} | "
                f"Plan Entry: Rp{plan['entry']:,d}, SL: Rp{plan['sl']:,d}, TP1: Rp{plan['tp1']:,d}"
            )
        else:
            print(
                f"{result['ticker']} ({result['timeframe']}) | Bias: {result['bias']} | "
                f"Last: Rp{result['current_price']:,d}"
            )
            print(
                f"  Entry: Rp{plan['entry']:,d} | SL: Rp{plan['sl']:,d} | "
                f"TP1: Rp{plan['tp1']:,d} (1:{plan['rr_tp1']}) | "
                f"TP2: Rp{plan['tp2']:,d} (1:{plan['rr_tp2']})"
            )
            print(
                f"  ARA: Rp{result['ara_arb']['ara']:,d} | ARB: Rp{result['ara_arb']['arb']:,d}"
            )

    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
