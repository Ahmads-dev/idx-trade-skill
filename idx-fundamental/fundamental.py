"""IDX fundamental valuation analyzer using yfinance ticker.info."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from shared.fetcher import fetch_ticker_info  # noqa: E402
from shared.rules_idx import round_to_tick  # noqa: E402


def _to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if num != num:  # NaN check
        return None
    return num


def _extract_metrics(info: dict[str, Any]) -> dict[str, Any]:
    raw_price = _to_float(info.get("currentPrice")) or _to_float(info.get("regularMarketPrice"))
    price = round_to_tick(raw_price, "nearest") if raw_price and raw_price > 0 else None

    trailing_eps = _to_float(info.get("trailingEps"))
    forward_eps = _to_float(info.get("forwardEps"))
    book_value = _to_float(info.get("bookValue"))

    per_trailing = _to_float(info.get("trailingPE"))
    if per_trailing is None and raw_price and trailing_eps and trailing_eps > 0:
        per_trailing = raw_price / trailing_eps

    per_forward = _to_float(info.get("forwardPE"))
    if per_forward is None and raw_price and forward_eps and forward_eps > 0:
        per_forward = raw_price / forward_eps

    pbv = _to_float(info.get("priceToBook"))
    if pbv is None and raw_price and book_value and book_value > 0:
        pbv = raw_price / book_value

    roe_raw = _to_float(info.get("returnOnEquity"))
    roe_pct = round(roe_raw * 100.0, 2) if roe_raw is not None else None

    # Yahoo Finance debtToEquity is expressed as a percentage (e.g., 45.2 means 0.452x).
    der_raw = _to_float(info.get("debtToEquity"))
    der_ratio = round(der_raw / 100.0, 2) if der_raw is not None else None
    der_pct = round(der_raw, 2) if der_raw is not None else None

    # Normalize dividend yield across yfinance versions (decimal vs percentage).
    div_rate = _to_float(info.get("dividendRate")) or _to_float(info.get("trailingAnnualDividendRate"))
    div_yield_annual = _to_float(info.get("trailingAnnualDividendYield"))
    div_yield_raw = _to_float(info.get("dividendYield"))

    div_yield_pct: float | None = None
    if div_rate is not None and raw_price and raw_price > 0:
        div_yield_pct = round((div_rate / raw_price) * 100.0, 2)
    elif div_yield_annual is not None:
        div_yield_pct = round(div_yield_annual * 100.0, 2)
    elif div_yield_raw is not None:
        div_yield_pct = round(div_yield_raw * 100.0 if div_yield_raw < 0.5 else div_yield_raw, 2)

    market_cap = _to_float(info.get("marketCap"))
    market_cap_trillion = round(market_cap / 1e12, 2) if market_cap is not None else None

    return {
        "current_price": price,
        "per_trailing": round(per_trailing, 2) if per_trailing is not None else None,
        "per_forward": round(per_forward, 2) if per_forward is not None else None,
        "pbv": round(pbv, 2) if pbv is not None else None,
        "roe_pct": roe_pct,
        "der_ratio": der_ratio,
        "der_pct": der_pct,
        "dividend_yield_pct": div_yield_pct,
        "market_cap_idr": int(market_cap) if market_cap is not None else None,
        "market_cap_trillion_idr": market_cap_trillion,
    }


def _check_missing_data_warnings(metrics: dict[str, Any]) -> list[dict[str, str]]:
    """Generate warnings when Yahoo Finance fundamental fields are incomplete."""
    required_labels = {
        "per_trailing": "PER Trailing",
        "per_forward": "PER Forward",
        "pbv": "PBV",
        "roe_pct": "ROE",
        "der_ratio": "DER",
        "dividend_yield_pct": "Dividend Yield",
        "market_cap_idr": "Market Cap",
    }
    missing = [label for key, label in required_labels.items() if metrics.get(key) is None]
    if not missing:
        return []
    return [
        {
            "code": "INCOMPLETE_FINANCIAL_DATA",
            "message": (
                "Data laporan keuangan di Yahoo Finance tidak lengkap. "
                f"Metrik tidak tersedia: {', '.join(missing)}."
            ),
            "missing_fields": ", ".join(missing),
        }
    ]


def evaluate_valuation(metrics: dict[str, Any]) -> dict[str, Any]:
    """Classify IDX stock valuation as Undervalued, Fair Value, or Overvalued (PBV < 1, PER < 15)."""
    per = metrics["per_trailing"]
    pbv = metrics["pbv"]
    roe = metrics["roe_pct"]
    der = metrics["der_ratio"]
    div_yield = metrics["dividend_yield_pct"]

    if per is None and pbv is None:
        return {
            "label": "Data Tidak Lengkap",
            "category": "UNRATED",
            "score": 0,
            "reasons": ["Data PER dan PBV tidak tersedia dari Yahoo Finance."],
        }

    score = 0
    reasons: list[str] = []

    if per is not None:
        if per <= 0:
            score -= 1
            reasons.append(f"PER Trailing negatif ({per}x) menandakan emiten masih merugi.")
        elif per < 15.0:
            score += 2
            reasons.append(f"PER Trailing {per}x berada di bawah benchmark < 15x (murah).")
        elif per <= 20.0:
            reasons.append(f"PER Trailing {per}x berada pada rentang wajar (15x - 20x).")
        else:
            score -= 2
            reasons.append(f"PER Trailing {per}x tergolong tinggi (> 20x).")

    if pbv is not None:
        if pbv < 1.0:
            score += 2
            reasons.append(f"PBV {pbv}x di bawah nilai buku (< 1.0x).")
        elif pbv <= 2.5:
            reasons.append(f"PBV {pbv}x berada pada rentang wajar (1.0x - 2.5x).")
        else:
            score -= 2
            reasons.append(f"PBV {pbv}x tergolong premium (> 2.5x).")

    if roe is not None:
        if roe >= 15.0:
            score += 1
            reasons.append(f"ROE {roe}% menunjukkan profitabilitas kuat (>= 15%).")
        elif roe < 8.0:
            score -= 1
            reasons.append(f"ROE {roe}% relatif rendah (< 8%).")
        else:
            reasons.append(f"ROE {roe}% berada pada tingkat moderat.")

    if der is not None:
        if der > 2.0:
            score -= 1
            reasons.append(f"DER {der}x relatif tinggi (> 2.0x), perlu perhatian pada beban utang.")
        else:
            reasons.append(f"DER {der}x masih dalam batas terkendali (<= 2.0x).")

    if div_yield is not None and div_yield >= 4.0:
        score += 1
        reasons.append(f"Dividend Yield {div_yield}% menarik untuk investor dividen (>= 4%).")

    if score >= 2:
        label = "Undervalued"
        category = "UNDERVALUED"
    elif score <= -2:
        label = "Overvalued"
        category = "OVERVALUED"
    else:
        label = "Fair Value"
        category = "FAIR_VALUE"

    return {
        "label": label,
        "category": category,
        "score": score,
        "reasons": reasons,
    }


def analyze_fundamental(ticker: str, strict: bool = True) -> dict[str, Any]:
    """Fetch IDX ticker.info and return fundamental metrics with valuation assessment."""
    fetched = fetch_ticker_info(ticker, strict=strict)
    if fetched.get("status") != "ok":
        return fetched

    info = fetched["info"]
    metrics = _extract_metrics(info)
    valuation = evaluate_valuation(metrics)
    warnings = _check_missing_data_warnings(metrics)

    return {
        "status": "ok",
        "ticker": fetched["ticker"],
        "yf_ticker": fetched["yf_ticker"],
        "meta": fetched["meta"],
        "company": {
            "short_name": info.get("shortName") or fetched["meta"].get("name", ""),
            "sector": info.get("sector") or fetched["meta"].get("sector", ""),
            "industry": info.get("industry", ""),
            "currency": info.get("currency", "IDR"),
        },
        "metrics": metrics,
        "valuation": valuation,
        "warnings": warnings,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Analyze IDX stock fundamental valuation (PER, PBV, ROE, DER, Dividend Yield, Market Cap)."
    )
    parser.add_argument("--ticker", type=str, required=True, help="IDX ticker code (e.g. BBCA).")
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

    result = analyze_fundamental(ticker=args.ticker, strict=not args.no_strict)

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        if result["status"] != "ok":
            print(f"Error [{result.get('error_code')}]: {result.get('message')}", file=sys.stderr)
            return 1
        m = result["metrics"]
        v = result["valuation"]
        print(
            f"{result['ticker']} - {result['company']['short_name']} | "
            f"Valuasi: {v['label']} ({v['category']}, skor {v['score']})"
        )
        print(
            f"  Harga: Rp{m['current_price']} | PER (T/F): {m['per_trailing']}x / {m['per_forward']}x | "
            f"PBV: {m['pbv']}x | ROE: {m['roe_pct']}%"
        )
        print(
            f"  DER: {m['der_ratio']}x ({m['der_pct']}%) | Div Yield: {m['dividend_yield_pct']}% | "
            f"Market Cap: Rp{m['market_cap_trillion_idr']}T"
        )
        for reason in v["reasons"]:
            print(f"  - {reason}")

    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
