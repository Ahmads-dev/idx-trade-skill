"""IDX momentum & volume anomaly scanner."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

# Ensure project root is importable when run directly as a script.
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from shared.fetcher import fetch_batch_ohlcv, get_universe_tickers  # noqa: E402
from shared.rules_idx import calculate_ara_arb, round_to_tick  # noqa: E402


def compute_rsi(closes: list[float], period: int = 14) -> float | None:
    """Compute Wilder's RSI(14) from a sequence of closing prices."""
    if len(closes) < period + 1:
        return None

    deltas = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gains = [max(d, 0.0) for d in deltas]
    losses = [abs(min(d, 0.0)) for d in deltas]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(deltas)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period

    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return round(100.0 - (100.0 / (1.0 + rs)), 2)


def analyze_ticker_momentum(payload: dict[str, Any]) -> dict[str, Any] | None:
    """Calculate RVOL, daily % change, transaction value, and RSI(14) for one ticker."""
    records = payload.get("records", [])
    if len(records) < 2:
        return None

    closes = [float(r["close"]) for r in records]
    volumes = [int(r["volume"]) for r in records]

    latest = records[-1]
    prev = records[-2]

    last_close = float(latest["close"])
    prev_close = float(prev["close"])
    latest_vol = int(latest["volume"])

    if prev_close <= 0 or last_close <= 0:
        return None

    # Use up to 20 prior sessions for RVOL baseline so today's spike is measured fairly.
    prior_vols = volumes[-21:-1] if len(volumes) > 1 else volumes
    avg_vol_20 = sum(prior_vols) / len(prior_vols) if prior_vols else 0.0
    rvol = round(latest_vol / avg_vol_20, 2) if avg_vol_20 > 0 else 0.0

    pct_change = round(((last_close - prev_close) / prev_close) * 100.0, 2)
    daily_value_idr = round(last_close * latest_vol, 2)
    rsi_14 = compute_rsi(closes, period=14)
    ara_arb = calculate_ara_arb(prev_close)

    # Composite momentum score prioritizing RVOL, price change, and healthy RSI.
    rsi_component = ((rsi_14 - 50.0) * 0.5) if rsi_14 is not None else 0.0
    momentum_score = round((rvol * 25.0) + (pct_change * 5.0) + rsi_component, 2)

    meta = payload.get("meta", {})
    return {
        "ticker": payload["ticker"],
        "yf_ticker": payload["yf_ticker"],
        "name": meta.get("name", ""),
        "sector": meta.get("sector", ""),
        "board": meta.get("board", ""),
        "date": latest["date"],
        "close": round_to_tick(last_close, "nearest"),
        "prev_close": round_to_tick(prev_close, "nearest"),
        "pct_change": pct_change,
        "volume": latest_vol,
        "avg_vol_20": int(round(avg_vol_20)),
        "rvol": rvol,
        "daily_value_idr": daily_value_idr,
        "rsi_14": rsi_14,
        "ara": ara_arb["ara"],
        "arb": ara_arb["arb"],
        "momentum_score": momentum_score,
    }


def scan_market(
    universe: str = "lq45",
    min_vol_ratio: float = 2.0,
    min_value_idr: float = 5_000_000_000.0,
    top_n: int = 15,
    strict: bool = True,
) -> dict[str, Any]:
    """Scan an IDX universe for momentum and volume anomalies."""
    try:
        tickers = get_universe_tickers(universe)
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "error",
            "error_code": "UNIVERSE_ERROR",
            "message": str(exc),
        }

    if not tickers:
        return {
            "status": "error",
            "error_code": "EMPTY_UNIVERSE",
            "message": f"No tickers found for universe '{universe}'.",
        }

    # Fetch 3mo daily data so 20-day avg volume and RSI(14) have sufficient lookback.
    batch = fetch_batch_ohlcv(tickers, period="3mo", interval="1d", strict=strict)
    if batch.get("succeeded", 0) == 0:
        return {
            "status": "error",
            "error_code": "FETCH_FAILED",
            "message": "Failed to fetch market data for all target tickers.",
            "errors": batch.get("errors", {}),
        }

    matches: list[dict[str, Any]] = []
    for _, ticker_payload in batch.get("data", {}).items():
        metrics = analyze_ticker_momentum(ticker_payload)
        if metrics is None:
            continue
        if metrics["rvol"] >= min_vol_ratio and metrics["daily_value_idr"] >= min_value_idr:
            matches.append(metrics)

    matches.sort(key=lambda item: (item["momentum_score"], item["daily_value_idr"]), reverse=True)
    if top_n > 0:
        matches = matches[:top_n]

    return {
        "status": "ok",
        "universe": universe,
        "filters": {
            "min_vol_ratio": min_vol_ratio,
            "min_value_idr": min_value_idr,
            "top_n": top_n,
        },
        "scanned_count": len(tickers),
        "succeeded_count": batch["succeeded"],
        "failed_count": batch["failed"],
        "matched_count": len(matches),
        "results": matches,
        "errors": batch.get("errors", {}),
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scan IDX stocks for short-term momentum and volume anomalies."
    )
    parser.add_argument(
        "--universe",
        type=str,
        default="lq45",
        help="Target universe: lq45, idx80, all, or comma-separated tickers (e.g. BBCA,BBRI,BMRI).",
    )
    parser.add_argument(
        "--min-vol-ratio",
        type=float,
        default=2.0,
        help="Minimum Relative Volume (RVOL) vs 20-day average (default: 2.0).",
    )
    parser.add_argument(
        "--min-value",
        type=float,
        default=5_000_000_000.0,
        help="Minimum daily transaction value in IDR (default: 5,000,000,000).",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=15,
        help="Maximum number of ranked results to return (default: 15).",
    )
    parser.add_argument(
        "--no-strict",
        action="store_true",
        help="Allow custom tickers not listed in shared/idx_tickers.json.",
    )
    parser.add_argument("--json", action="store_true", help="Output result as JSON.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    result = scan_market(
        universe=args.universe,
        min_vol_ratio=args.min_vol_ratio,
        min_value_idr=args.min_value,
        top_n=args.top,
        strict=not args.no_strict,
    )

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        if result["status"] != "ok":
            print(f"Error [{result.get('error_code')}]: {result.get('message')}", file=sys.stderr)
            return 1
        print(
            f"IDX Scanner ({result['universe']}) - {result['matched_count']} matches "
            f"from {result['succeeded_count']}/{result['scanned_count']} tickers:"
        )
        for item in result["results"]:
            print(
                f"  {item['ticker']:4s} | Rp{item['close']:>6,d} ({item['pct_change']:+5.2f}%) "
                f"| RVOL {item['rvol']:4.2f}x | RSI {str(item['rsi_14']):>5s} "
                f"| Val Rp{item['daily_value_idr']/1e9:6.2f}B | Score {item['momentum_score']}"
            )

    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
