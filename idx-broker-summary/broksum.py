"""IDX Broker Summary (Bandarmology) & Smart Money Flow analyzer."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from shared.fetcher import fetch_quote  # noqa: E402
from shared.rules_idx import LOT_SIZE, round_to_tick  # noqa: E402

BROKERS_FILE: Path = Path(__file__).resolve().parent / "brokers.json"


def load_broker_directory(path: Path | None = None) -> dict[str, dict[str, str]]:
    """Load IDX broker classification directory from brokers.json."""
    target = path or BROKERS_FILE
    if not target.exists():
        raise FileNotFoundError(f"Broker directory not found at {target}")
    with target.open("r", encoding="utf-8") as fh:
        payload = json.load(fh)
    brokers = payload.get("brokers", {})
    if not isinstance(brokers, dict):
        raise ValueError("Invalid brokers.json format: 'brokers' must be an object.")
    return brokers


def _normalize_entries(raw_list: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_list, list):
        return []
    normalized: list[dict[str, Any]] = []
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        code = str(item.get("broker", "")).strip().upper()
        if not code:
            continue
        net_lot = abs(float(item.get("net_lot", 0) or 0))
        net_val = abs(float(item.get("net_val", 0) or 0))
        avg_price = float(item.get("avg_price", 0) or 0)
        if net_val == 0 and net_lot > 0 and avg_price > 0:
            net_val = net_lot * LOT_SIZE * avg_price
        if avg_price == 0 and net_lot > 0 and net_val > 0:
            avg_price = net_val / (net_lot * LOT_SIZE)
        normalized.append(
            {
                "broker": code,
                "net_lot": int(round(net_lot)),
                "net_val": round(net_val, 2),
                "avg_price": round(avg_price, 2),
            }
        )
    return normalized


def _sum_top_n(entries: list[dict[str, Any]], n: int) -> dict[str, Any]:
    subset = entries[:n]
    return {
        "lots": sum(e["net_lot"] for e in subset),
        "value_idr": round(sum(e["net_val"] for e in subset), 2),
    }


def _classify_accumulation(top3_buy_val: float, top3_sell_val: float, top5_buy_val: float, top5_sell_val: float) -> dict[str, Any]:
    """Classify Broker Summary concentration into Big/Normal Accumulation, Neutral, or Distribution."""
    if top3_sell_val > 0:
        top3_ratio = round(top3_buy_val / top3_sell_val, 2)
    else:
        top3_ratio = 999.0 if top3_buy_val > 0 else 1.0

    if top5_sell_val > 0:
        top5_ratio = round(top5_buy_val / top5_sell_val, 2)
    else:
        top5_ratio = 999.0 if top5_buy_val > 0 else 1.0

    composite = (top3_ratio * 0.6) + (top5_ratio * 0.4)

    if composite >= 1.75:
        status = "Big Accumulation"
    elif composite >= 1.20:
        status = "Normal Accumulation"
    elif composite <= 0.57:
        status = "Big Distribution"
    elif composite <= 0.83:
        status = "Normal Distribution"
    else:
        status = "Neutral"

    return {
        "status": status,
        "top3_buy_sell_ratio": top3_ratio,
        "top5_buy_sell_ratio": top5_ratio,
        "composite_ratio": round(composite, 2),
    }


def analyze_broker_summary(
    payload: dict[str, Any],
    ticker_override: str | None = None,
    strict: bool = True,
) -> dict[str, Any]:
    """Analyze Top Buyer & Top Seller data against brokers.json and latest IDX close price."""
    try:
        brokers_db = load_broker_directory()
    except (FileNotFoundError, ValueError) as exc:
        return {"status": "error", "error_code": "BROKER_DB_ERROR", "message": str(exc)}

    buyers = _normalize_entries(payload.get("top_buyers") or payload.get("buyers"))
    sellers = _normalize_entries(payload.get("top_sellers") or payload.get("sellers"))

    if not buyers and not sellers:
        return {
            "status": "error",
            "error_code": "EMPTY_BROKER_DATA",
            "message": "Input must contain non-empty 'top_buyers' or 'top_sellers' arrays.",
        }

    top_buy = {
        "top_1": _sum_top_n(buyers, 1),
        "top_3": _sum_top_n(buyers, 3),
        "top_5": _sum_top_n(buyers, 5),
    }
    top_sell = {
        "top_1": _sum_top_n(sellers, 1),
        "top_3": _sum_top_n(sellers, 3),
        "top_5": _sum_top_n(sellers, 5),
    }

    concentration = _classify_accumulation(
        top_buy["top_3"]["value_idr"],
        top_sell["top_3"]["value_idr"],
        top_buy["top_5"]["value_idr"],
        top_sell["top_5"]["value_idr"],
    )

    # Smart Money Flow by broker category.
    flow_by_category: dict[str, dict[str, float | int]] = {
        "institutional_foreign": {"buy_lot": 0, "sell_lot": 0, "net_lot": 0, "net_val_idr": 0.0},
        "local_mm_insti": {"buy_lot": 0, "sell_lot": 0, "net_lot": 0, "net_val_idr": 0.0},
        "retail": {"buy_lot": 0, "sell_lot": 0, "net_lot": 0, "net_val_idr": 0.0},
        "unknown": {"buy_lot": 0, "sell_lot": 0, "net_lot": 0, "net_val_idr": 0.0},
    }

    enriched_buyers: list[dict[str, Any]] = []
    for entry in buyers:
        info = brokers_db.get(entry["broker"], {})
        cat = info.get("category", "unknown")
        flow_by_category[cat]["buy_lot"] += entry["net_lot"]
        flow_by_category[cat]["net_lot"] += entry["net_lot"]
        flow_by_category[cat]["net_val_idr"] = round(
            float(flow_by_category[cat]["net_val_idr"]) + entry["net_val"], 2
        )
        enriched_buyers.append({**entry, "category": cat, "broker_name": info.get("name", "")})

    enriched_sellers: list[dict[str, Any]] = []
    for entry in sellers:
        info = brokers_db.get(entry["broker"], {})
        cat = info.get("category", "unknown")
        flow_by_category[cat]["sell_lot"] += entry["net_lot"]
        flow_by_category[cat]["net_lot"] -= entry["net_lot"]
        flow_by_category[cat]["net_val_idr"] = round(
            float(flow_by_category[cat]["net_val_idr"]) - entry["net_val"], 2
        )
        enriched_sellers.append({**entry, "category": cat, "broker_name": info.get("name", "")})

    smart_money_net_lot = int(
        flow_by_category["institutional_foreign"]["net_lot"]
        + flow_by_category["local_mm_insti"]["net_lot"]
    )
    smart_money_net_val = round(
        float(flow_by_category["institutional_foreign"]["net_val_idr"])
        + float(flow_by_category["local_mm_insti"]["net_val_idr"]),
        2,
    )
    retail_net_lot = int(flow_by_category["retail"]["net_lot"])
    retail_net_val = float(flow_by_category["retail"]["net_val_idr"])

    if smart_money_net_val > 0 and retail_net_val < 0:
        ownership_shift = "Institusi Akumulasi / Ritel Distribusi (Bullish Smart Money Flow)"
    elif smart_money_net_val < 0 and retail_net_val > 0:
        ownership_shift = "Institusi Distribusi / Ritel Menampung (Bearish Smart Money Flow)"
    elif smart_money_net_val > 0:
        ownership_shift = "Net Inflow Institusi"
    elif smart_money_net_val < 0:
        ownership_shift = "Net Outflow Institusi"
    else:
        ownership_shift = "Berimbang / Netral"

    # Weighted Average Price of Top 3 Buyers.
    top3_buyers = buyers[:3]
    total_top3_lots = sum(b["net_lot"] for b in top3_buyers)
    if total_top3_lots > 0:
        weighted_raw = sum(b["net_lot"] * b["avg_price"] for b in top3_buyers) / total_top3_lots
        top3_weighted_avg = round_to_tick(weighted_raw, "nearest") if weighted_raw > 0 else None
    else:
        top3_weighted_avg = None

    ticker = ticker_override or payload.get("ticker")
    market_comparison: dict[str, Any] = {"ticker": ticker, "status": "not_requested"}
    if ticker:
        quote_res = fetch_quote(str(ticker), strict=strict)
        if quote_res.get("status") == "ok":
            last_close = round_to_tick(float(quote_res["quote"]["close"]), "nearest")
            if top3_weighted_avg:
                diff_idr = last_close - top3_weighted_avg
                diff_pct = round((diff_idr / top3_weighted_avg) * 100.0, 2)
                if diff_pct <= -1.0:
                    position = "BELOW_TOP3_AVG"
                elif diff_pct <= 3.0:
                    position = "NEAR_TOP3_AVG"
                else:
                    position = "ABOVE_TOP3_AVG"
            else:
                diff_idr = None
                diff_pct = None
                position = "UNKNOWN"

            market_comparison = {
                "status": "ok",
                "ticker": quote_res["ticker"],
                "last_close": last_close,
                "date": quote_res["quote"]["date"],
                "top3_buyer_weighted_avg": top3_weighted_avg,
                "diff_vs_avg_idr": diff_idr,
                "diff_vs_avg_pct": diff_pct,
                "price_position": position,
            }
        else:
            market_comparison = {
                "status": "error",
                "ticker": str(ticker),
                "error_code": quote_res.get("error_code"),
                "message": quote_res.get("message"),
                "top3_buyer_weighted_avg": top3_weighted_avg,
            }

    return {
        "status": "ok",
        "ticker": market_comparison.get("ticker"),
        "top_buy_summary": top_buy,
        "top_sell_summary": top_sell,
        "concentration": concentration,
        "smart_money_flow": {
            "by_category": flow_by_category,
            "smart_money_net_lot": smart_money_net_lot,
            "smart_money_net_val_idr": smart_money_net_val,
            "retail_net_lot": retail_net_lot,
            "retail_net_val_idr": retail_net_val,
            "ownership_shift": ownership_shift,
        },
        "top3_buyer_weighted_avg_price": top3_weighted_avg,
        "market_comparison": market_comparison,
        "top_buyers": enriched_buyers,
        "top_sellers": enriched_sellers,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Analyze IDX Broker Summary (Top Buyer/Seller concentration & Smart Money Flow)."
    )
    parser.add_argument("--data", type=str, help="JSON string containing top_buyers and top_sellers.")
    parser.add_argument("--file", type=str, help="Path to JSON file containing top_buyers and top_sellers.")
    parser.add_argument("--ticker", type=str, help="Optional IDX ticker to compare vs latest close price.")
    parser.add_argument(
        "--no-strict",
        action="store_true",
        help="Skip local idx_tickers.json validation when fetching quote.",
    )
    parser.add_argument("--json", action="store_true", help="Output result as JSON.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if not args.data and not args.file:
        parser.error("Provide either --data '<json>' or --file <path>.")

    try:
        if args.file:
            with Path(args.file).open("r", encoding="utf-8") as fh:
                payload = json.load(fh)
        else:
            payload = json.loads(args.data)
    except (OSError, json.JSONDecodeError) as exc:
        err = {"status": "error", "error_code": "INVALID_JSON_INPUT", "message": str(exc)}
        if args.json:
            print(json.dumps(err, indent=2))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1

    result = analyze_broker_summary(
        payload=payload,
        ticker_override=args.ticker,
        strict=not args.no_strict,
    )

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        if result["status"] != "ok":
            print(f"Error [{result.get('error_code')}]: {result.get('message')}", file=sys.stderr)
            return 1
        c = result["concentration"]
        sm = result["smart_money_flow"]
        print(f"Broker Summary ({result.get('ticker') or 'N/A'}) -> {c['status']} (Top3 Ratio: {c['top3_buy_sell_ratio']})")
        print(f"Smart Money Flow: {sm['ownership_shift']} (Insti Net Lot: {sm['smart_money_net_lot']:+,d}, Retail Net Lot: {sm['retail_net_lot']:+,d})")
        print(f"Top 3 Buyer Weighted Avg Price: Rp{result['top3_buyer_weighted_avg_price']}")

    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
