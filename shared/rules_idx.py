"""IDX (Bursa Efek Indonesia) trading rules: tick sizes, lots, ARA/ARB, and broker fees."""

from __future__ import annotations

import argparse
import json
import math
import sys
from typing import Any

LOT_SIZE: int = 100
DEFAULT_BUY_FEE: float = 0.0015   # 0.15%
DEFAULT_SELL_FEE: float = 0.0025  # 0.25% (includes 0.1% final income tax)
MIN_REGULAR_PRICE: int = 50
MIN_FCA_PRICE: int = 1


def get_tick_size(price: float) -> int:
    """Return the IDX tick size (fraksi harga) in IDR for a given price."""
    if price <= 0:
        raise ValueError(f"Price must be positive, got {price}")
    if price < 200:
        return 1
    if price < 500:
        return 2
    if price < 2000:
        return 5
    if price < 5000:
        return 10
    return 25


def round_to_tick(price: float, direction: str = "nearest") -> int:
    """Round a price to a valid IDX tick size.

    Args:
        price: Raw price in IDR (must be > 0).
        direction: One of "nearest", "up", or "down".

    Returns:
        Integer price aligned to the applicable IDX tick size.
    """
    if price <= 0:
        raise ValueError(f"Price must be positive, got {price}")
    if direction not in ("nearest", "up", "down"):
        raise ValueError(f"Invalid direction '{direction}'. Must be 'nearest', 'up', or 'down'.")

    tick = get_tick_size(price)
    ratio = price / tick

    if direction == "up":
        rounded = math.ceil(ratio - 1e-9) * tick
    elif direction == "down":
        rounded = math.floor(ratio + 1e-9) * tick
    else:
        # Standard half-up rounding avoids Python's banker's rounding surprises on .5 ticks.
        rounded = math.floor(ratio + 0.5 + 1e-9) * tick

    return max(MIN_FCA_PRICE, int(rounded))


def shares_to_lots(shares: int | float) -> int:
    """Convert share count to whole IDX lots (floored to 100 shares per lot)."""
    if shares < 0:
        raise ValueError(f"Shares cannot be negative, got {shares}")
    return int(shares // LOT_SIZE)


def lots_to_shares(lots: int) -> int:
    """Convert IDX lots to share count."""
    if lots < 0:
        raise ValueError(f"Lots cannot be negative, got {lots}")
    return int(lots) * LOT_SIZE


def floor_to_lot(shares: int | float) -> int:
    """Floor a share count down to the nearest multiple of 100 shares."""
    return shares_to_lots(shares) * LOT_SIZE


def get_ara_arb_pct(prev_close: float, is_fca: bool = False) -> float:
    """Return the symmetrical daily Auto Rejection percentage for IDX."""
    if prev_close <= 0:
        raise ValueError(f"prev_close must be positive, got {prev_close}")
    if is_fca:
        return 0.10
    if prev_close <= 200:
        return 0.35
    if prev_close <= 5000:
        return 0.25
    return 0.20


def calculate_ara_arb(prev_close: float, is_fca: bool = False) -> dict[str, Any]:
    """Calculate daily ARA (upper) and ARB (lower) price limits from previous close."""
    pct = get_ara_arb_pct(prev_close, is_fca=is_fca)
    raw_ara = prev_close * (1.0 + pct)
    raw_arb = prev_close * (1.0 - pct)

    ara = round_to_tick(raw_ara, direction="down")
    min_floor = MIN_FCA_PRICE if is_fca else min(MIN_REGULAR_PRICE, round_to_tick(prev_close, "down"))
    arb = max(min_floor, round_to_tick(raw_arb, direction="up"))

    return {
        "prev_close": int(prev_close) if float(prev_close).is_integer() else prev_close,
        "is_fca": is_fca,
        "limit_pct": round(pct * 100, 2),
        "ara": ara,
        "arb": arb,
    }


def is_within_ara_arb(price: float, prev_close: float, is_fca: bool = False) -> bool:
    """Return True if price lies within [ARB, ARA] inclusive."""
    limits = calculate_ara_arb(prev_close, is_fca=is_fca)
    return limits["arb"] <= price <= limits["ara"]


def calculate_buy_cost(
    price: float,
    lots: int,
    buy_fee: float = DEFAULT_BUY_FEE,
) -> dict[str, Any]:
    """Calculate gross value, broker fee, and total cash needed for a buy order."""
    if lots < 0:
        raise ValueError(f"Lots cannot be negative, got {lots}")
    tick_price = round_to_tick(price, direction="nearest")
    shares = lots_to_shares(lots)
    gross_value = tick_price * shares
    fee_amount = round(gross_value * buy_fee, 2)
    total_cost = round(gross_value + fee_amount, 2)
    return {
        "price": tick_price,
        "lots": lots,
        "shares": shares,
        "gross_value": gross_value,
        "buy_fee_rate": buy_fee,
        "fee_amount": fee_amount,
        "total_cost": total_cost,
    }


def calculate_sell_proceeds(
    price: float,
    lots: int,
    sell_fee: float = DEFAULT_SELL_FEE,
) -> dict[str, Any]:
    """Calculate gross value, broker fee + tax, and net proceeds for a sell order."""
    if lots < 0:
        raise ValueError(f"Lots cannot be negative, got {lots}")
    tick_price = round_to_tick(price, direction="nearest")
    shares = lots_to_shares(lots)
    gross_value = tick_price * shares
    fee_amount = round(gross_value * sell_fee, 2)
    net_proceeds = round(gross_value - fee_amount, 2)
    return {
        "price": tick_price,
        "lots": lots,
        "shares": shares,
        "gross_value": gross_value,
        "sell_fee_rate": sell_fee,
        "fee_amount": fee_amount,
        "net_proceeds": net_proceeds,
    }


def calculate_max_lots(
    budget: float,
    price: float,
    buy_fee: float = DEFAULT_BUY_FEE,
) -> int:
    """Calculate maximum whole lots affordable within budget including buy fee."""
    if budget <= 0:
        return 0
    tick_price = round_to_tick(price, direction="nearest")
    cost_per_lot = tick_price * LOT_SIZE * (1.0 + buy_fee)
    return int(budget // cost_per_lot)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="IDX trading rules calculator (tick size, ARA/ARB, lots, broker fees)."
    )
    parser.add_argument("--price", type=float, help="Price in IDR to round to IDX tick size.")
    parser.add_argument(
        "--direction",
        choices=["nearest", "up", "down"],
        default="nearest",
        help="Tick rounding direction (default: nearest).",
    )
    parser.add_argument("--prev-close", type=float, help="Previous close price for ARA/ARB.")
    parser.add_argument(
        "--fca",
        action="store_true",
        help="Apply Full Call Auction (FCA / Papan Pemantauan Khusus) 10%% limit.",
    )
    parser.add_argument("--lots", type=int, help="Number of lots for fee calculation.")
    parser.add_argument("--budget", type=float, help="Available IDR budget for max lot calculation.")
    parser.add_argument("--buy-fee", type=float, default=DEFAULT_BUY_FEE, help="Buy fee rate.")
    parser.add_argument("--sell-fee", type=float, default=DEFAULT_SELL_FEE, help="Sell fee rate.")
    parser.add_argument("--json", action="store_true", help="Output result as JSON.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    result: dict[str, Any] = {"status": "ok"}

    try:
        if args.price is not None:
            rounded = round_to_tick(args.price, direction=args.direction)
            result["tick_info"] = {
                "input_price": args.price,
                "direction": args.direction,
                "tick_size": get_tick_size(args.price),
                "rounded_price": rounded,
            }

        if args.prev_close is not None:
            result["ara_arb"] = calculate_ara_arb(args.prev_close, is_fca=args.fca)
            if args.price is not None:
                rounded = result["tick_info"]["rounded_price"]
                result["ara_arb"]["within_limits"] = is_within_ara_arb(
                    rounded, args.prev_close, is_fca=args.fca
                )

        if args.lots is not None and args.price is not None:
            result["buy_order"] = calculate_buy_cost(args.price, args.lots, buy_fee=args.buy_fee)
            result["sell_order"] = calculate_sell_proceeds(
                args.price, args.lots, sell_fee=args.sell_fee
            )

        if args.budget is not None and args.price is not None:
            max_lots = calculate_max_lots(args.budget, args.price, buy_fee=args.buy_fee)
            result["sizing"] = {
                "budget": args.budget,
                "max_lots": max_lots,
                "max_shares": lots_to_shares(max_lots),
                "order": calculate_buy_cost(args.price, max_lots, buy_fee=args.buy_fee),
            }

        if len(result) == 1:
            result["rules"] = {
                "lot_size": LOT_SIZE,
                "default_buy_fee": DEFAULT_BUY_FEE,
                "default_sell_fee": DEFAULT_SELL_FEE,
                "tick_tiers": [
                    {"range": "< 200", "tick": 1},
                    {"range": "200 - < 500", "tick": 2},
                    {"range": "500 - < 2000", "tick": 5},
                    {"range": "2000 - < 5000", "tick": 10},
                    {"range": ">= 5000", "tick": 25},
                ],
            }
    except ValueError as exc:
        error_payload = {"status": "error", "error_code": "INVALID_INPUT", "message": str(exc)}
        if args.json:
            print(json.dumps(error_payload, indent=2))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        for key, val in result.items():
            if key != "status":
                print(f"{key}: {val}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
