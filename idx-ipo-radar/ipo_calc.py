"""IDX e-IPO pooling allotment estimator and Day-1 ARA/ARB return simulator."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from shared.rules_idx import (  # noqa: E402
    DEFAULT_SELL_FEE,
    calculate_ara_arb,
    calculate_buy_cost,
    calculate_sell_proceeds,
    lots_to_shares,
    round_to_tick,
    shares_to_lots,
)

RETAIL_THRESHOLD_IDR: int = 100_000_000


def simulate_ipo_allotment(
    price: float,
    order_lot: int,
    pool_shares: int,
    oversub: float,
    buy_fee: float = 0.0,
    sell_fee: float = DEFAULT_SELL_FEE,
    is_fca: bool = False,
) -> dict[str, Any]:
    """Simulate IDX e-IPO centralized pooling allotment and Day-1 listing scenarios."""
    if price <= 0:
        return {"status": "error", "error_code": "INVALID_PRICE", "message": "IPO price must be > 0."}
    if order_lot <= 0:
        return {"status": "error", "error_code": "INVALID_LOT", "message": "order_lot must be > 0."}
    if pool_shares <= 0:
        return {
            "status": "error",
            "error_code": "INVALID_POOL",
            "message": "pool_shares must be > 0.",
        }
    if oversub <= 0:
        return {
            "status": "error",
            "error_code": "INVALID_OVERSUB",
            "message": "oversub ratio must be > 0.",
        }

    ipo_price = round_to_tick(price, direction="nearest")
    order_shares = lots_to_shares(order_lot)
    order_value_idr = ipo_price * order_shares

    is_retail = order_value_idr <= RETAIL_THRESHOLD_IDR
    investor_tier = "RETAIL" if is_retail else "NON_RETAIL"
    tier_pool_share_pct = round((1.0 / 3.0) * 100.0, 2) if is_retail else round((2.0 / 3.0) * 100.0, 2)

    pool_lots = shares_to_lots(pool_shares)
    tier_pool_lots = int(pool_lots * ((1.0 / 3.0) if is_retail else (2.0 / 3.0)))

    if oversub <= 1.0:
        estimated_lots = min(order_lot, pool_lots)
    else:
        proportional_lots = math.floor(order_lot / oversub)
        estimated_lots = min(order_lot, max(1, proportional_lots) if tier_pool_lots > 0 else 0)
        if tier_pool_lots > 0:
            estimated_lots = min(estimated_lots, tier_pool_lots)

    estimated_shares = lots_to_shares(estimated_lots)
    allotment_pct = round((estimated_lots / order_lot) * 100.0, 2)

    cost_info = calculate_buy_cost(ipo_price, estimated_lots, buy_fee=buy_fee)
    allotted_cost_idr = cost_info["total_cost"]
    refund_idr = round((order_value_idr * (1.0 + buy_fee)) - allotted_cost_idr, 2)

    ara_arb = calculate_ara_arb(ipo_price, is_fca=is_fca)
    ara_price = ara_arb["ara"]
    arb_price = ara_arb["arb"]

    raw_targets = [
        ("ARA (Hari ke-1)", ara_price),
        ("+10%", min(ara_price, round_to_tick(ipo_price * 1.10, "nearest"))),
        ("BEP / Flat (0%)", ipo_price),
        ("-10%", max(arb_price, round_to_tick(ipo_price * 0.90, "nearest"))),
        ("ARB (Hari ke-1)", arb_price),
    ]

    scenarios: list[dict[str, Any]] = []
    for label, target_price in raw_targets:
        sell_info = calculate_sell_proceeds(target_price, estimated_lots, sell_fee=sell_fee)
        net_pnl = round(sell_info["net_proceeds"] - allotted_cost_idr, 2)
        net_ret_pct = (
            round((net_pnl / allotted_cost_idr) * 100.0, 2)
            if allotted_cost_idr > 0
            else 0.0
        )
        scenarios.append(
            {
                "scenario": label,
                "target_price": target_price,
                "gross_value_idr": sell_info["gross_value"],
                "sell_fee_idr": sell_info["fee_amount"],
                "net_proceeds_idr": sell_info["net_proceeds"],
                "net_pnl_idr": net_pnl,
                "net_return_pct": net_ret_pct,
            }
        )

    return {
        "status": "ok",
        "inputs": {
            "ipo_price": ipo_price,
            "order_lot": order_lot,
            "order_shares": order_shares,
            "order_value_idr": order_value_idr,
            "pool_shares": pool_shares,
            "pool_lots": pool_lots,
            "oversub_ratio": oversub,
            "buy_fee_rate": buy_fee,
            "sell_fee_rate": sell_fee,
        },
        "classification": {
            "tier": investor_tier,
            "retail_threshold_idr": RETAIL_THRESHOLD_IDR,
            "tier_pool_allocation_pct": tier_pool_share_pct,
            "tier_pool_lots": tier_pool_lots,
        },
        "allotment_estimate": {
            "estimated_lots": estimated_lots,
            "estimated_shares": estimated_shares,
            "allotment_pct": allotment_pct,
            "allotted_cost_idr": allotted_cost_idr,
            "estimated_refund_idr": refund_idr,
        },
        "day1_ara_arb": ara_arb,
        "day1_scenarios": scenarios,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="IDX e-IPO centralized pooling allotment & Day-1 ARA/ARB simulator."
    )
    parser.add_argument("--price", type=float, required=True, help="IPO offering price in IDR.")
    parser.add_argument("--order-lot", type=int, required=True, help="Ordered quantity in Lots.")
    parser.add_argument(
        "--pool-shares",
        type=int,
        required=True,
        help="Total centralized pooling shares offered.",
    )
    parser.add_argument(
        "--oversub",
        type=float,
        required=True,
        help="Estimated pooling oversubscription ratio (e.g., 25.0 for 25x).",
    )
    parser.add_argument(
        "--buy-fee",
        type=float,
        default=0.0,
        help="Primary IPO buy fee rate (default: 0.0).",
    )
    parser.add_argument(
        "--sell-fee",
        type=float,
        default=DEFAULT_SELL_FEE,
        help="Secondary market sell fee rate (default: 0.0025).",
    )
    parser.add_argument("--fca", action="store_true", help="Apply 10%% FCA limits if applicable.")
    parser.add_argument("--json", action="store_true", help="Output result as JSON.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    result = simulate_ipo_allotment(
        price=args.price,
        order_lot=args.order_lot,
        pool_shares=args.pool_shares,
        oversub=args.oversub,
        buy_fee=args.buy_fee,
        sell_fee=args.sell_fee,
        is_fca=args.fca,
    )

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        if result["status"] != "ok":
            print(f"Error [{result.get('error_code')}]: {result.get('message')}", file=sys.stderr)
            return 1
        c = result["classification"]
        a = result["allotment_estimate"]
        print(
            f"e-IPO Tier: {c['tier']} | Order: {result['inputs']['order_lot']} Lot "
            f"(Rp{result['inputs']['order_value_idr']:,d})"
        )
        print(
            f"Estimated Allotment: {a['estimated_lots']} Lot ({a['allotment_pct']}%) | "
            f"Cost: Rp{a['allotted_cost_idr']:,.0f} | Refund: Rp{a['estimated_refund_idr']:,.0f}"
        )
        for s in result["day1_scenarios"]:
            print(
                f"  {s['scenario']:16s} @ Rp{s['target_price']:>6,d} -> "
                f"Net PnL: Rp{s['net_pnl_idr']:>+12,.0f} ({s['net_return_pct']:+6.2f}%)"
            )

    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
