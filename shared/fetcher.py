"""IDX ticker normalization, local directory validation, and yfinance wrapper."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from shared.rules_idx import calculate_ara_arb  # noqa: E402

TICKERS_FILE: Path = Path(__file__).resolve().parent / "idx_tickers.json"
_IDX_TICKER_RE = re.compile(r"^([A-Z]{4})(?:\.JK)?$")


class TickerValidationError(ValueError):
    """Raised when a ticker does not match IDX 4-letter format."""


class TickerNotFoundError(LookupError):
    """Raised when a ticker is absent from the local IDX ticker directory."""


def normalize_ticker(ticker: str) -> tuple[str, str]:
    """Normalize an IDX ticker into (base_code, yfinance_symbol).

    Examples:
        "bbca" -> ("BBCA", "BBCA.JK")
        "BUMI.JK" -> ("BUMI", "BUMI.JK")
    """
    if not isinstance(ticker, str):
        raise TickerValidationError("Ticker must be a string.")
    cleaned = ticker.strip().upper()
    match = _IDX_TICKER_RE.match(cleaned)
    if not match:
        raise TickerValidationError(
            f"Invalid IDX ticker '{ticker}'. Expected 4 uppercase letters (e.g., BBCA or BBCA.JK)."
        )
    base = match.group(1)
    return base, f"{base}.JK"


def load_ticker_directory(path: Path | None = None) -> dict[str, dict[str, Any]]:
    """Load the local IDX ticker directory from JSON."""
    target = path or TICKERS_FILE
    if not target.exists():
        raise FileNotFoundError(f"IDX ticker directory not found at {target}")
    with target.open("r", encoding="utf-8") as fh:
        payload = json.load(fh)
    tickers = payload.get("tickers", {})
    if not isinstance(tickers, dict):
        raise ValueError("Invalid idx_tickers.json format: 'tickers' must be an object.")
    return tickers


def validate_ticker_local(
    ticker: str,
    directory: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Validate 4-letter IDX format and enrich with idx_tickers.json metadata if present.

    If a valid 4-letter ticker is not yet in idx_tickers.json (e.g. a new IPO),
    returns a fallback metadata dict with ``in_directory=False`` so Yahoo Finance
    lookup can still proceed dynamically.
    """
    base, yf_ticker = normalize_ticker(ticker)
    dir_map = directory if directory is not None else load_ticker_directory()
    if base in dir_map:
        meta = dict(dir_map[base])
        meta["ticker"] = base
        meta["yf_ticker"] = yf_ticker
        meta["in_directory"] = True
        return meta

    return {
        "ticker": base,
        "yf_ticker": yf_ticker,
        "name": "",
        "board": "Unknown",
        "sector": "Unknown",
        "indexes": [],
        "is_lq45": False,
        "is_idx80": False,
        "in_directory": False,
    }


def get_universe_tickers(
    universe: str = "lq45",
    directory: dict[str, dict[str, Any]] | None = None,
) -> list[str]:
    """Return a sorted list of base tickers for a named universe or comma-separated list."""
    dir_map = directory if directory is not None else load_ticker_directory()
    key = universe.strip().lower()

    if key == "all":
        return sorted(dir_map.keys())
    if key in ("lq45", "idx80"):
        target_index = key.upper()
        flag_key = f"is_{key}"
        return sorted(
            code
            for code, info in dir_map.items()
            if info.get(flag_key, False) or target_index in info.get("indexes", [])
        )

    # Treat as comma-separated custom tickers.
    result: list[str] = []
    for raw in universe.split(","):
        if raw.strip():
            base, _ = normalize_ticker(raw)
            result.append(base)
    return result


def _error_response(
    ticker: str,
    error_code: str,
    message: str,
) -> dict[str, Any]:
    return {
        "status": "error",
        "ticker": ticker,
        "error_code": error_code,
        "message": message,
    }


def _import_yfinance() -> Any:
    try:
        import yfinance as yf  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(
            "Missing dependency 'yfinance'. Install requirements with: pip install -r requirements.txt"
        ) from exc
    return yf


def _classify_yf_exception(exc: Exception) -> tuple[str, str]:
    msg = str(exc)
    lower = msg.lower()
    if "rate limit" in lower or "too many requests" in lower or "429" in lower:
        return "RATE_LIMITED", f"Yahoo Finance rate limit reached: {msg}"
    if "timeout" in lower or "connection" in lower or "network" in lower:
        return "NETWORK_ERROR", f"Network error while fetching data: {msg}"
    return "FETCH_ERROR", f"Failed to fetch data from Yahoo Finance: {msg}"


def _dataframe_to_records(df: Any) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for idx, row in df.iterrows():
        date_str = idx.isoformat() if hasattr(idx, "isoformat") else str(idx)
        records.append(
            {
                "date": date_str,
                "open": round(float(row["Open"]), 2),
                "high": round(float(row["High"]), 2),
                "low": round(float(row["Low"]), 2),
                "close": round(float(row["Close"]), 2),
                "volume": int(row["Volume"]),
            }
        )
    return records


def _enrich_meta_from_yf(yf_ticker_obj: Any, meta: dict[str, Any]) -> dict[str, Any]:
    """Best-effort enrichment of name and sector from yfinance .info for unlisted/new IPO tickers."""
    if meta.get("in_directory"):
        return meta
    try:
        info = yf_ticker_obj.info
        if isinstance(info, dict):
            if not meta.get("name"):
                meta["name"] = str(info.get("shortName") or info.get("longName") or "").strip()
            if not meta.get("sector") or meta.get("sector") == "Unknown":
                meta["sector"] = str(info.get("sector") or "Unknown").strip()
    except Exception:  # noqa: BLE001
        pass
    return meta


def fetch_ohlcv(
    ticker: str,
    period: str = "1mo",
    interval: str = "1d",
    strict: bool = True,
) -> dict[str, Any]:
    """Fetch OHLCV data for an IDX ticker via yfinance with dynamic fallback."""
    try:
        base, yf_ticker = normalize_ticker(ticker)
    except TickerValidationError as exc:
        return _error_response(str(ticker), "INVALID_TICKER", str(exc))

    meta: dict[str, Any] = {"ticker": base, "yf_ticker": yf_ticker, "in_directory": False}
    if strict:
        try:
            meta = validate_ticker_local(base)
        except (FileNotFoundError, ValueError) as exc:
            return _error_response(base, "DIRECTORY_ERROR", str(exc))

    try:
        yf = _import_yfinance()
        ticker_obj = yf.Ticker(yf_ticker)
        hist = ticker_obj.history(period=period, interval=interval, auto_adjust=False)
    except ImportError as exc:
        return _error_response(base, "MISSING_DEPENDENCY", str(exc))
    except Exception as exc:  # noqa: BLE001
        code, msg = _classify_yf_exception(exc)
        return _error_response(base, code, msg)

    if hist is None or hist.empty:
        return _error_response(
            base,
            "TICKER_NOT_FOUND",
            f"No historical data returned for {yf_ticker} on Yahoo Finance (invalid ticker, delisted, or suspended).",
        )

    hist = hist.dropna(subset=["Open", "High", "Low", "Close", "Volume"])
    if hist.empty:
        return _error_response(
            base,
            "EMPTY_DATA",
            f"Market data for {yf_ticker} contains only NaN values.",
        )

    meta = _enrich_meta_from_yf(ticker_obj, meta)
    records = _dataframe_to_records(hist)
    latest = records[-1]
    prev_close = records[-2]["close"] if len(records) >= 2 else latest["open"]
    change_pct = round(((latest["close"] - prev_close) / prev_close) * 100, 2) if prev_close else 0.0

    return {
        "status": "ok",
        "ticker": base,
        "yf_ticker": yf_ticker,
        "period": period,
        "interval": interval,
        "meta": meta,
        "latest": {
            **latest,
            "prev_close": prev_close,
            "change_pct": change_pct,
        },
        "count": len(records),
        "records": records,
    }


def fetch_quote(ticker: str, strict: bool = True, is_fca: bool = False) -> dict[str, Any]:
    """Fetch latest quote and daily ARA/ARB limits for an IDX ticker."""
    data = fetch_ohlcv(ticker, period="5d", interval="1d", strict=strict)
    if data.get("status") != "ok":
        return data

    latest = data["latest"]
    ara_arb = calculate_ara_arb(latest["prev_close"], is_fca=is_fca)
    return {
        "status": "ok",
        "ticker": data["ticker"],
        "yf_ticker": data["yf_ticker"],
        "meta": data["meta"],
        "quote": latest,
        "ara_arb": ara_arb,
    }


def fetch_batch_ohlcv(
    tickers: list[str],
    period: str = "1mo",
    interval: str = "1d",
    strict: bool = True,
    chunk_size: int = 100,
) -> dict[str, Any]:
    """Fetch OHLCV data for multiple IDX tickers using chunked yf.download for speed."""
    results: dict[str, Any] = {}
    errors: dict[str, Any] = {}

    if not tickers:
        return {
            "status": "error",
            "period": period,
            "interval": interval,
            "succeeded": 0,
            "failed": 0,
            "data": results,
            "errors": errors,
        }

    if len(tickers) <= 3:
        for raw in tickers:
            payload = fetch_ohlcv(raw, period=period, interval=interval, strict=strict)
            key = payload.get("ticker", raw)
            if payload.get("status") == "ok":
                results[key] = payload
            else:
                errors[key] = payload
        return {
            "status": "ok" if results else "error",
            "period": period,
            "interval": interval,
            "succeeded": len(results),
            "failed": len(errors),
            "data": results,
            "errors": errors,
        }

    try:
        yf = _import_yfinance()
    except ImportError as exc:
        return {
            "status": "error",
            "period": period,
            "interval": interval,
            "succeeded": 0,
            "failed": len(tickers),
            "data": {},
            "errors": {"_global": _error_response("", "MISSING_DEPENDENCY", str(exc))},
        }

    dir_map = load_ticker_directory() if strict else {}
    valid_items: list[tuple[str, str, dict[str, Any]]] = []
    for raw in tickers:
        try:
            base, yf_ticker = normalize_ticker(raw)
        except TickerValidationError as exc:
            errors[str(raw)] = _error_response(str(raw), "INVALID_TICKER", str(exc))
            continue
        meta = (
            validate_ticker_local(base, directory=dir_map)
            if strict
            else {"ticker": base, "yf_ticker": yf_ticker, "in_directory": False}
        )
        valid_items.append((base, yf_ticker, meta))

    for i in range(0, len(valid_items), chunk_size):
        chunk = valid_items[i : i + chunk_size]
        yf_symbols = [item[1] for item in chunk]
        try:
            df_all = yf.download(
                tickers=yf_symbols,
                period=period,
                interval=interval,
                group_by="ticker",
                threads=True,
                progress=False,
                auto_adjust=False,
            )
        except Exception as exc:  # noqa: BLE001
            code, msg = _classify_yf_exception(exc)
            for base, _, _ in chunk:
                errors[base] = _error_response(base, code, msg)
            continue

        if df_all is None or df_all.empty:
            for base, yf_sym, _ in chunk:
                errors[base] = _error_response(base, "EMPTY_DATA", f"No data for {yf_sym}.")
            continue

        is_multi = hasattr(df_all.columns, "levels") and len(df_all.columns.levels) > 1
        for base, yf_sym, meta in chunk:
            try:
                if is_multi:
                    if yf_sym not in df_all.columns.get_level_values(0):
                        errors[base] = _error_response(base, "EMPTY_DATA", f"No data for {yf_sym}.")
                        continue
                    sub_df = df_all[yf_sym].dropna(subset=["Open", "High", "Low", "Close", "Volume"])
                else:
                    sub_df = df_all.dropna(subset=["Open", "High", "Low", "Close", "Volume"])

                if sub_df.empty:
                    errors[base] = _error_response(base, "EMPTY_DATA", f"Empty OHLCV for {yf_sym}.")
                    continue

                records = _dataframe_to_records(sub_df)
                latest = records[-1]
                prev_close = records[-2]["close"] if len(records) >= 2 else latest["open"]
                change_pct = (
                    round(((latest["close"] - prev_close) / prev_close) * 100, 2)
                    if prev_close
                    else 0.0
                )
                results[base] = {
                    "status": "ok",
                    "ticker": base,
                    "yf_ticker": yf_sym,
                    "period": period,
                    "interval": interval,
                    "meta": meta,
                    "latest": {
                        **latest,
                        "prev_close": prev_close,
                        "change_pct": change_pct,
                    },
                    "count": len(records),
                    "records": records,
                }
            except Exception as exc:  # noqa: BLE001
                errors[base] = _error_response(base, "PARSE_ERROR", str(exc))

    return {
        "status": "ok" if results else "error",
        "period": period,
        "interval": interval,
        "succeeded": len(results),
        "failed": len(errors),
        "data": results,
        "errors": errors,
    }


def fetch_ticker_info(ticker: str, strict: bool = True) -> dict[str, Any]:
    """Fetch fundamental/company info dict from yfinance with local IDX validation."""
    try:
        base, yf_ticker = normalize_ticker(ticker)
    except TickerValidationError as exc:
        return _error_response(str(ticker), "INVALID_TICKER", str(exc))

    meta: dict[str, Any] = {"ticker": base, "yf_ticker": yf_ticker, "in_directory": False}
    if strict:
        try:
            meta = validate_ticker_local(base)
        except (FileNotFoundError, ValueError) as exc:
            return _error_response(base, "DIRECTORY_ERROR", str(exc))

    try:
        yf = _import_yfinance()
        ticker_obj = yf.Ticker(yf_ticker)
        info = ticker_obj.info
    except ImportError as exc:
        return _error_response(base, "MISSING_DEPENDENCY", str(exc))
    except Exception as exc:  # noqa: BLE001
        code, msg = _classify_yf_exception(exc)
        return _error_response(base, code, msg)

    if not isinstance(info, dict) or len(info) == 0:
        return _error_response(
            base,
            "TICKER_NOT_FOUND",
            f"No fundamental info returned for {yf_ticker} on Yahoo Finance.",
        )

    meta = _enrich_meta_from_yf(ticker_obj, meta)

    return {
        "status": "ok",
        "ticker": base,
        "yf_ticker": yf_ticker,
        "meta": meta,
        "info": info,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="IDX ticker validator and Yahoo Finance (.JK) data fetcher."
    )
    parser.add_argument("--ticker", type=str, help="IDX ticker code (e.g., BBCA or BBCA.JK).")
    parser.add_argument("--period", type=str, default="1mo", help="yfinance period (default: 1mo).")
    parser.add_argument("--interval", type=str, default="1d", help="yfinance interval (default: 1d).")
    parser.add_argument("--quote", action="store_true", help="Fetch latest quote with ARA/ARB.")
    parser.add_argument("--fca", action="store_true", help="Use FCA 10%% ARA/ARB limit with --quote.")
    parser.add_argument(
        "--no-strict",
        action="store_true",
        help="Skip local idx_tickers.json validation before querying yfinance.",
    )
    parser.add_argument(
        "--list-universe",
        type=str,
        choices=["lq45", "idx80", "all"],
        help="List tickers from local idx_tickers.json for the specified universe.",
    )
    parser.add_argument("--json", action="store_true", help="Output result as JSON.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.list_universe:
        try:
            tickers = get_universe_tickers(args.list_universe)
            payload = {
                "status": "ok",
                "universe": args.list_universe,
                "count": len(tickers),
                "tickers": tickers,
            }
        except (FileNotFoundError, ValueError) as exc:
            payload = _error_response("", "DIRECTORY_ERROR", str(exc))

        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            print(f"{args.list_universe.upper()} ({payload.get('count', 0)}): {', '.join(payload.get('tickers', []))}")
        return 0 if payload["status"] == "ok" else 1

    if not args.ticker:
        parser.error("Either --ticker or --list-universe is required.")

    strict = not args.no_strict
    if args.quote:
        payload = fetch_quote(args.ticker, strict=strict, is_fca=args.fca)
    else:
        payload = fetch_ohlcv(
            args.ticker,
            period=args.period,
            interval=args.interval,
            strict=strict,
        )

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        if payload["status"] == "ok":
            print(f"{payload['ticker']} ({payload['yf_ticker']}): {payload.get('latest') or payload.get('quote')}")
        else:
            print(f"Error [{payload['error_code']}]: {payload['message']}", file=sys.stderr)

    return 0 if payload["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
