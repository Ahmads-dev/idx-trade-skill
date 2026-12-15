"""IDX historical strategy backtester (Time Machine) with tick-size, lot, and fee modeling."""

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
    DEFAULT_BUY_FEE,
    DEFAULT_SELL_FEE,
    calculate_buy_cost,
    calculate_max_lots,
    calculate_sell_proceeds,
    round_to_tick,
)

SUPPORTED_TFS = ("5m", "15m", "1h", "1d")


def _resolve_period(days: int, tf: str) -> str:
    # Yahoo Finance caps 5m/15m intraday history at 60 days.
    effective_days = min(days, 60) if tf in ("5m", "15m") else days
    if effective_days <= 5:
        return "5d"
    if effective_days <= 30:
        return "1mo"
    if effective_days <= 60:
        return "60d" if tf in ("5m", "15m") else "2mo"
    if effective_days <= 90:
        return "3mo"
    if effective_days <= 180:
        return "6mo"
    if effective_days <= 365:
        return "1y"
    return "2y"


def _ema_series(values: list[float], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(values)
    if len(values) < period:
        return result
    alpha = 2.0 / (period + 1)
    ema = sum(values[:period]) / period
    result[period - 1] = ema
    for i in range(period, len(values)):
        ema = (values[i] * alpha) + (ema * (1.0 - alpha))
        result[i] = ema
    return result


def run_backtest(
    ticker: str,
    days: int = 60,
    tf: str = "15m",
    capital: float = 100_000_000.0,
    sl_pct: float = 0.02,
    tp_pct: float = 0.04,
    buy_fee: float = DEFAULT_BUY_FEE,
    sell_fee: float = DEFAULT_SELL_FEE,
    strict: bool = True,
) -> dict[str, Any]:
    """Replay EMA(9/21) + 10-bar breakout strategy on IDX historical data."""
    if tf not in SUPPORTED_TFS:
        return {
            "status": "error",
            "ticker": ticker,
            "error_code": "INVALID_TIMEFRAME",
            "message": f"Unsupported timeframe '{tf}'. Choose from {SUPPORTED_TFS}.",
        }
    if days <= 0:
        return {"status": "error", "error_code": "INVALID_DAYS", "message": "days must be > 0."}
    if capital <= 0:
        return {
            "status": "error",
            "error_code": "INVALID_CAPITAL",
            "message": "capital must be > 0.",
        }

    period = _resolve_period(days, tf)
    data = fetch_ohlcv(ticker, period=period, interval=tf, strict=strict)
    if data.get("status") != "ok":
        return data

    records = data["records"]
    if len(records) < 25:
        return {
            "status": "error",
            "ticker": data["ticker"],
            "error_code": "INSUFFICIENT_DATA",
            "message": f"Need at least 25 bars for backtesting, got {len(records)}.",
        }

    closes = [float(r["close"]) for r in records]
    ema9 = _ema_series(closes, 9)
    ema21 = _ema_series(closes, 21)

    cash = capital
    peak_equity = capital
    max_drawdown_pct = 0.0

    position: dict[str, Any] | None = None
    trades: list[dict[str, Any]] = []

    for i in range(21, len(records)):
        bar = records[i]
        close = float(bar["close"])
        high = float(bar["high"])
        low = float(bar["low"])
        cur_ema9 = ema9[i]
        cur_ema21 = ema21[i]
        prev_ema9 = ema9[i - 1]
        prev_ema21 = ema21[i - 1]

        if cur_ema9 is None or cur_ema21 is None or prev_ema9 is None or prev_ema21 is None:
            continue

        # Manage open position.
        if position is not None:
            exit_price: int | None = None
            exit_reason: str | None = None

            if low <= position["sl_price"]:
                exit_price = position["sl_price"]
                exit_reason = "STOP_LOSS"
            elif high >= position["tp_price"]:
                exit_price = position["tp_price"]
                exit_reason = "TAKE_PROFIT"
            elif cur_ema9 < cur_ema21:
                exit_price = round_to_tick(close, "nearest")
                exit_reason = "EMA_CROSS_DOWN"
            elif i == len(records) - 1:
                exit_price = round_to_tick(close, "nearest")
                exit_reason = "END_OF_DATA"

            if exit_price is not None and exit_reason is not None:
                sell_info = calculate_sell_proceeds(
                    exit_price, position["lots"], sell_fee=sell_fee
                )
                cash += sell_info["net_proceeds"]
                net_pnl = round(sell_info["net_proceeds"] - position["entry_cost"], 2)
                ret_pct = round((net_pnl / position["entry_cost"]) * 100.0, 2)

                trades.append(
                    {
                        "entry_date": position["entry_date"],
                        "entry_price": position["entry_price"],
                        "exit_date": bar["date"],
                        "exit_price": exit_price,
                        "lots": position["lots"],
                        "net_pnl_idr": net_pnl,
                        "return_pct": ret_pct,
                        "exit_reason": exit_reason,
                    }
                )
                position = None
        else:
            # Check entry signal (EMA9 > EMA21 with crossover or 10-bar breakout).
            recent_10_high = max(float(records[j]["high"]) for j in range(max(0, i - 10), i))
            crossover = prev_ema9 <= prev_ema21 and cur_ema9 > cur_ema21
            breakout = cur_ema9 > cur_ema21 and close > recent_10_high

            if (crossover or breakout) and i < len(records) - 1:
                entry_price = round_to_tick(close, "nearest")
                lots = calculate_max_lots(cash, entry_price, buy_fee=buy_fee)
                if lots > 0:
                    buy_info = calculate_buy_cost(entry_price, lots, buy_fee=buy_fee)
                    cash -= buy_info["total_cost"]
                    sl_price = round_to_tick(max(1.0, entry_price * (1.0 - sl_pct)), "down")
                    tp_price = round_to_tick(entry_price * (1.0 + tp_pct), "up")
                    position = {
                        "entry_date": bar["date"],
                        "entry_price": entry_price,
                        "lots": lots,
                        "entry_cost": buy_info["total_cost"],
                        "sl_price": sl_price,
                        "tp_price": tp_price,
                    }

        # Mark-to-market equity for drawdown tracking.
        mtm_value = (
            position["lots"] * 100 * round_to_tick(close, "nearest")
            if position is not None
            else 0.0
        )
        equity = cash + mtm_value
        if equity > peak_equity:
            peak_equity = equity
        if peak_equity > 0:
            dd = ((peak_equity - equity) / peak_equity) * 100.0
            if dd > max_drawdown_pct:
                max_drawdown_pct = dd

    winning_trades = [t for t in trades if t["net_pnl_idr"] > 0]
    losing_trades = [t for t in trades if t["net_pnl_idr"] <= 0]

    gross_profit = sum(t["net_pnl_idr"] for t in winning_trades)
    gross_loss = abs(sum(t["net_pnl_idr"] for t in losing_trades))

    win_rate_pct = round((len(winning_trades) / len(trades)) * 100.0, 2) if trades else 0.0
    profit_factor = (
        round(gross_profit / gross_loss, 2)
        if gross_loss > 0
        else (999.0 if gross_profit > 0 else 0.0)
    )
    total_net_pnl = round(cash - capital, 2)
    total_return_pct = round((total_net_pnl / capital) * 100.0, 2)

    return {
        "status": "ok",
        "ticker": data["ticker"],
        "yf_ticker": data["yf_ticker"],
        "timeframe": tf,
        "period_used": period,
        "bars_analyzed": len(records),
        "strategy": {
            "name": "EMA(9/21) Crossover + 10-Bar Breakout",
            "sl_pct": round(sl_pct * 100, 2),
            "tp_pct": round(tp_pct * 100, 2),
            "buy_fee_rate": buy_fee,
            "sell_fee_rate": sell_fee,
        },
        "summary": {
            "initial_capital_idr": capital,
            "final_capital_idr": round(cash, 2),
            "total_net_pnl_idr": total_net_pnl,
            "total_return_pct": total_return_pct,
            "total_trades": len(trades),
            "winning_trades": len(winning_trades),
            "losing_trades": len(losing_trades),
            "win_rate_pct": win_rate_pct,
            "profit_factor": profit_factor,
            "max_drawdown_pct": round(max_drawdown_pct, 2),
        },
        "trades": trades,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Backtest EMA/breakout strategy on IDX historical data."
    )
    parser.add_argument("--ticker", type=str, required=True, help="IDX ticker code (e.g. BBCA).")
    parser.add_argument("--days", type=int, default=60, help="Lookback days (default: 60).")
    parser.add_argument(
        "--tf",
        type=str,
        default="15m",
        choices=list(SUPPORTED_TFS),
        help="Bar timeframe (default: 15m).",
    )
    parser.add_argument(
        "--capital",
        type=float,
        default=100_000_000.0,
        help="Initial simulation capital in IDR (default: 100,000,000).",
    )
    parser.add_argument("--sl-pct", type=float, default=0.02, help="Stop loss %% as decimal (default: 0.02).")
    parser.add_argument("--tp-pct", type=float, default=0.04, help="Take profit %% as decimal (default: 0.04).")
    parser.add_argument("--buy-fee", type=float, default=DEFAULT_BUY_FEE, help="Buy fee rate.")
    parser.add_argument("--sell-fee", type=float, default=DEFAULT_SELL_FEE, help="Sell fee rate.")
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

    result = run_backtest(
        ticker=args.ticker,
        days=args.days,
        tf=args.tf,
        capital=args.capital,
        sl_pct=args.sl_pct,
        tp_pct=args.tp_pct,
        buy_fee=args.buy_fee,
        sell_fee=args.sell_fee,
        strict=not args.no_strict,
    )

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        if result["status"] != "ok":
            print(f"Error [{result.get('error_code')}]: {result.get('message')}", file=sys.stderr)
            return 1
        s = result["summary"]
        print(
            f"Time Machine: {result['ticker']} ({result['timeframe']}, {result['period_used']}) | "
            f"Trades: {s['total_trades']} | Win Rate: {s['win_rate_pct']}% | "
            f"PF: {s['profit_factor']} | Max DD: {s['max_drawdown_pct']}%"
        )
        print(
            f"Net PnL: Rp{s['total_net_pnl_idr']:+,.0f} ({s['total_return_pct']:+.2f}%) | "
            f"Final Capital: Rp{s['final_capital_idr']:,.0f}"
        )

    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
