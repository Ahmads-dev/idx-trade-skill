"""IDX position sizing, lot calculation, fee-adjusted PnL, and risk-reward verifier."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from shared.rules_idx import (  # noqa: E402
    DEFAULT_BUY_FEE,
    DEFAULT_SELL_FEE,
    LOT_SIZE,
    calculate_buy_cost,
    calculate_max_lots,
    calculate_sell_proceeds,
    lots_to_shares,
    round_to_tick,
)


def calculate_position_risk(
    capital: float,
    risk_pct: float,
    entry: float,
    sl: float,
    tp: float,
    buy_fee: float = DEFAULT_BUY_FEE,
    sell_fee: float = DEFAULT_SELL_FEE,
    min_rr: float = 1.5,
    max_alloc_pct: float = 30.0,
) -> dict[str, Any]:
    """Calculate IDX lot sizing, fee-adjusted PnL, and risk warnings."""
    if capital <= 0:
        return {
            "status": "error",
            "error_code": "INVALID_CAPITAL",
            "message": f"Capital must be positive, got {capital}.",
        }
    if risk_pct <= 0 or risk_pct > 100:
        return {
            "status": "error",
            "error_code": "INVALID_RISK_PCT",
            "message": f"risk_pct must be in (0, 100], got {risk_pct}.",
        }

    try:
        entry_tick = round_to_tick(entry, direction="nearest")
        sl_tick = round_to_tick(sl, direction="down")
        tp_tick = round_to_tick(tp, direction="up")
    except ValueError as exc:
        return {"status": "error", "error_code": "INVALID_PRICE", "message": str(exc)}

    if sl_tick >= entry_tick:
        return {
            "status": "error",
            "error_code": "INVALID_SL",
            "message": f"Stop loss ({sl_tick}) must be strictly below entry ({entry_tick}).",
        }
    if tp_tick <= entry_tick:
        return {
            "status": "error",
            "error_code": "INVALID_TP",
            "message": f"Take profit ({tp_tick}) must be strictly above entry ({entry_tick}).",
        }

    max_risk_idr = round(capital * (risk_pct / 100.0), 2)
    net_risk_per_share = (entry_tick * (1.0 + buy_fee)) - (sl_tick * (1.0 - sell_fee))
    risk_per_lot = net_risk_per_share * LOT_SIZE

    risk_based_lots = int(max_risk_idr // risk_per_lot) if risk_per_lot > 0 else 0
    affordable_lots = calculate_max_lots(capital, entry_tick, buy_fee=buy_fee)
    recommended_lots = min(risk_based_lots, affordable_lots)

    buy_order = calculate_buy_cost(entry_tick, recommended_lots, buy_fee=buy_fee)
    sl_order = calculate_sell_proceeds(sl_tick, recommended_lots, sell_fee=sell_fee)
    tp_order = calculate_sell_proceeds(tp_tick, recommended_lots, sell_fee=sell_fee)

    capital_used = buy_order["total_cost"]
    estimated_net_loss = round(capital_used - sl_order["net_proceeds"], 2)
    estimated_net_profit = round(tp_order["net_proceeds"] - capital_used, 2)
    portfolio_alloc_pct = round((capital_used / capital) * 100.0, 2)

    gross_rr = round((tp_tick - entry_tick) / (entry_tick - sl_tick), 2)
    net_rr = (
        round(estimated_net_profit / estimated_net_loss, 2)
        if estimated_net_loss > 0
        else 0.0
    )

    warnings: list[dict[str, str]] = []
    if gross_rr < min_rr:
        warnings.append(
            {
                "code": "LOW_RISK_REWARD",
                "message": f"Risk-to-Reward 1:{gross_rr} is below the minimum threshold of 1:{min_rr}.",
            }
        )
    if portfolio_alloc_pct > max_alloc_pct:
        warnings.append(
            {
                "code": "OVER_CONCENTRATION",
                "message": (
                    f"Position uses {portfolio_alloc_pct}% of capital, exceeding the "
                    f"{max_alloc_pct}% single-position limit."
                ),
            }
        )
    if recommended_lots == 0:
        warnings.append(
            {
                "code": "INSUFFICIENT_RISK_BUDGET",
                "message": (
                    f"Even 1 lot (risk Rp{round(risk_per_lot):,d}) exceeds max risk budget "
                    f"of Rp{round(max_risk_idr):,d} or available capital."
                ),
            }
        )

    return {
        "status": "ok",
        "inputs": {
            "capital_idr": capital,
            "risk_pct": risk_pct,
            "max_risk_idr": max_risk_idr,
            "entry": entry_tick,
            "sl": sl_tick,
            "tp": tp_tick,
            "buy_fee_rate": buy_fee,
            "sell_fee_rate": sell_fee,
        },
        "sizing": {
            "recommended_lots": recommended_lots,
            "shares": lots_to_shares(recommended_lots),
            "risk_based_lots": risk_based_lots,
            "affordable_lots": affordable_lots,
            "capital_used_idr": capital_used,
            "buy_fee_idr": buy_order["fee_amount"],
            "portfolio_allocation_pct": portfolio_alloc_pct,
        },
        "outcomes": {
            "estimated_net_loss_idr": estimated_net_loss,
            "sl_sell_fee_idr": sl_order["fee_amount"],
            "estimated_net_profit_idr": estimated_net_profit,
            "tp_sell_fee_idr": tp_order["fee_amount"],
            "gross_risk_reward": gross_rr,
            "net_risk_reward": net_rr,
        },
        "warnings": warnings,
        "trade_feasible": len(warnings) == 0 and recommended_lots > 0,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="IDX money management & risk-reward calculator (Lot-based)."
    )
    parser.add_argument("--capital", type=float, required=True, help="Total trading capital in IDR.")
    parser.add_argument(
        "--risk-pct",
        type=float,
        default=1.5,
        help="Max risk percentage per trade (default: 1.5).",
    )
    parser.add_argument("--entry", type=float, required=True, help="Planned entry price in IDR.")
    parser.add_argument("--sl", type=float, required=True, help="Stop loss price in IDR.")
    parser.add_argument("--tp", type=float, required=True, help="Take profit price in IDR.")
    parser.add_argument("--buy-fee", type=float, default=DEFAULT_BUY_FEE, help="Buy fee rate.")
    parser.add_argument("--sell-fee", type=float, default=DEFAULT_SELL_FEE, help="Sell fee rate.")
    parser.add_argument("--min-rr", type=float, default=1.5, help="Minimum R:R threshold (default: 1.5).")
    parser.add_argument(
        "--max-alloc-pct",
        type=float,
        default=30.0,
        help="Maximum single-position portfolio allocation %% (default: 30.0).",
    )
    parser.add_argument("--json", action="store_true", help="Output result as JSON.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    result = calculate_position_risk(
        capital=args.capital,
        risk_pct=args.risk_pct,
        entry=args.entry,
        sl=args.sl,
        tp=args.tp,
        buy_fee=args.buy_fee,
        sell_fee=args.sell_fee,
        min_rr=args.min_rr,
        max_alloc_pct=args.max_alloc_pct,
    )

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        if result["status"] != "ok":
            print(f"Error [{result.get('error_code')}]: {result.get('message')}", file=sys.stderr)
            return 1
        s = result["sizing"]
        o = result["outcomes"]
        print(
            f"Recommended: {s['recommended_lots']} Lot ({s['shares']:,d} shares) | "
            f"Capital Used: Rp{s['capital_used_idr']:,.0f} ({s['portfolio_allocation_pct']}%)"
        )
        print(
            f"Net Loss @ SL: -Rp{o['estimated_net_loss_idr']:,.0f} | "
            f"Net Profit @ TP: +Rp{o['estimated_net_profit_idr']:,.0f} | "
            f"R:R 1:{o['gross_risk_reward']} (Net 1:{o['net_risk_reward']})"
        )
        for w in result["warnings"]:
            print(f"WARNING [{w['code']}]: {w['message']}")

    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
