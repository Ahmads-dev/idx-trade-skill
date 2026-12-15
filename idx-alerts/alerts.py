"""IDX watchlist price & percentage-gain alert evaluator."""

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
from shared.rules_idx import round_to_tick  # noqa: E402

VALID_CONDITIONS = ("above", "below", "pct_gain")
DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "alerts.example.json"


def evaluate_alerts(config_path: Path, strict: bool = True) -> dict[str, Any]:
    """Load alert rules from JSON and evaluate them against latest IDX quotes."""
    if not config_path.exists():
        return {
            "status": "error",
            "error_code": "CONFIG_NOT_FOUND",
            "message": f"Alert config file not found: {config_path}",
        }

    try:
        with config_path.open("r", encoding="utf-8") as fh:
            raw_cfg = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "status": "error",
            "error_code": "INVALID_CONFIG",
            "message": f"Failed to parse alert config: {exc}",
        }

    rules = raw_cfg.get("alerts") if isinstance(raw_cfg, dict) else None
    if not isinstance(rules, list):
        return {
            "status": "error",
            "error_code": "INVALID_CONFIG",
            "message": "Config JSON must contain an 'alerts' array.",
        }

    quote_cache: dict[str, dict[str, Any]] = {}
    triggered: list[dict[str, Any]] = []
    not_triggered: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for idx, rule in enumerate(rules):
        if not isinstance(rule, dict):
            errors.append(
                {"index": idx, "error_code": "INVALID_RULE", "message": "Rule must be an object."}
            )
            continue

        ticker = str(rule.get("ticker", "")).strip()
        condition = str(rule.get("condition", "")).strip().lower()
        target_raw = rule.get("target")
        note = str(rule.get("note", ""))

        if condition not in VALID_CONDITIONS:
            errors.append(
                {
                    "index": idx,
                    "ticker": ticker,
                    "error_code": "INVALID_CONDITION",
                    "message": f"Unsupported condition '{condition}'. Use one of {VALID_CONDITIONS}.",
                }
            )
            continue

        try:
            target = float(target_raw)
        except (TypeError, ValueError):
            errors.append(
                {
                    "index": idx,
                    "ticker": ticker,
                    "error_code": "INVALID_TARGET",
                    "message": f"Invalid numeric target: {target_raw}",
                }
            )
            continue

        cache_key = ticker.upper()
        if cache_key not in quote_cache:
            quote_cache[cache_key] = fetch_quote(ticker, strict=strict)

        quote_payload = quote_cache[cache_key]
        if quote_payload.get("status") != "ok":
            errors.append(
                {
                    "index": idx,
                    "ticker": ticker,
                    "error_code": quote_payload.get("error_code", "FETCH_ERROR"),
                    "message": quote_payload.get("message", "Failed to fetch quote."),
                }
            )
            continue

        quote = quote_payload["quote"]
        current_price = round_to_tick(float(quote["close"]), "nearest")
        change_pct = float(quote["change_pct"])

        if condition in ("above", "below"):
            target_display: float | int = round_to_tick(target, "nearest")
            is_hit = (
                current_price >= target_display
                if condition == "above"
                else current_price <= target_display
            )
        else:
            target_display = round(target, 2)
            is_hit = change_pct >= target_display

        entry = {
            "ticker": quote_payload["ticker"],
            "condition": condition,
            "target": target_display,
            "current_price": current_price,
            "change_pct": change_pct,
            "date": quote["date"],
            "triggered": is_hit,
            "note": note,
        }
        if is_hit:
            triggered.append(entry)
        else:
            not_triggered.append(entry)

    return {
        "status": "ok",
        "config_path": str(config_path),
        "total_rules": len(rules),
        "triggered_count": len(triggered),
        "not_triggered_count": len(not_triggered),
        "error_count": len(errors),
        "triggered": triggered,
        "not_triggered": not_triggered,
        "errors": errors,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Check IDX watchlist alerts against latest market prices."
    )
    parser.add_argument(
        "--config",
        type=str,
        default=str(DEFAULT_CONFIG_PATH),
        help="Path to alerts JSON config file (default: idx-alerts/alerts.example.json).",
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

    result = evaluate_alerts(Path(args.config), strict=not args.no_strict)

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        if result["status"] != "ok":
            print(f"Error [{result.get('error_code')}]: {result.get('message')}", file=sys.stderr)
            return 1
        print(
            f"IDX Alerts: {result['triggered_count']} triggered / "
            f"{result['total_rules']} rules"
        )
        for item in result["triggered"]:
            print(
                f"  [TRIGGERED] {item['ticker']} {item['condition']} {item['target']} "
                f"(Now: Rp{item['current_price']:,d}, {item['change_pct']:+.2f}%) - {item['note']}"
            )

    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
