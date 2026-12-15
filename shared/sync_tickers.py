"""Auto-sync all listed IDX (~900+) stocks into shared/idx_tickers.json."""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

TICKERS_FILE: Path = Path(__file__).resolve().parent / "idx_tickers.json"
IDX_ENDPOINT = "https://www.idx.co.id/primary/TradingSummary/GetStockSummary?length=9999&start=0"
GITHUB_FALLBACK_URLS = [
    ("csv", "https://raw.githubusercontent.com/wildangunawan/Dataset-Saham-IDX/master/List%20Emiten/all.csv"),
    ("json", "https://raw.githubusercontent.com/wildangunawan/idx-stock-list/master/idx_stocks.json"),
    ("csv", "https://raw.githubusercontent.com/ilhamfp/indonesia-stock-data/main/data/stock_list.csv"),
]

_CODE_RE = re.compile(r"^[A-Z]{4}$")

_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": "https://www.idx.co.id/id/data-pasar/ringkasan-perdagangan/ringkasan-saham/",
}


def _http_get_text(url: str, headers: dict[str, str] | None = None, timeout: int = 20) -> str:
    req = urllib.request.Request(url, headers=headers or _BROWSER_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    return raw.decode("utf-8", errors="replace")


def _load_existing_directory(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    try:
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        tickers = data.get("tickers", {})
        return tickers if isinstance(tickers, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _fetch_from_idx() -> list[dict[str, str]]:
    text = _http_get_text(IDX_ENDPOINT, headers=_BROWSER_HEADERS, timeout=25)
    payload = json.loads(text)
    rows = payload.get("data", [])
    if not isinstance(rows, list) or not rows:
        raise ValueError("IDX GetStockSummary returned empty 'data' list.")

    parsed: list[dict[str, str]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = str(row.get("StockCode") or row.get("Code") or "").strip().upper()
        if not _CODE_RE.match(code):
            continue
        name = str(row.get("StockName") or row.get("Name") or "").strip()
        board = str(row.get("Board") or row.get("ListingBoard") or "Utama").strip()
        sector = str(row.get("Sector") or row.get("Industry") or "").strip()
        parsed.append({"ticker": code, "name": name, "board": board, "sector": sector})
    return parsed


def _fetch_from_github_fallback() -> tuple[str, list[dict[str, str]]]:
    errors: list[str] = []
    for fmt, url in GITHUB_FALLBACK_URLS:
        try:
            text = _http_get_text(url, headers={"User-Agent": _BROWSER_HEADERS["User-Agent"]}, timeout=20)
            parsed: list[dict[str, str]] = []
            if fmt == "json":
                data = json.loads(text)
                items = data if isinstance(data, list) else data.get("data", data.get("tickers", []))
                if isinstance(items, dict):
                    items = [{"ticker": k, **v} for k, v in items.items() if isinstance(v, dict)]
                for row in items:
                    code = str(row.get("ticker") or row.get("code") or row.get("StockCode") or "").strip().upper()
                    if not _CODE_RE.match(code):
                        continue
                    parsed.append(
                        {
                            "ticker": code,
                            "name": str(row.get("name") or row.get("StockName") or "").strip(),
                            "board": str(row.get("board") or row.get("Board") or "Utama").strip(),
                            "sector": str(row.get("sector") or row.get("Sector") or "").strip(),
                        }
                    )
            else:
                reader = csv.DictReader(io.StringIO(text))
                for row in reader:
                    norm_row = {str(k).strip().lower(): str(v).strip() for k, v in row.items() if k}
                    code = (
                        norm_row.get("code")
                        or norm_row.get("ticker")
                        or norm_row.get("kode")
                        or norm_row.get("stockcode")
                        or ""
                    ).upper()
                    if not _CODE_RE.match(code):
                        continue
                    parsed.append(
                        {
                            "ticker": code,
                            "name": norm_row.get("name") or norm_row.get("nama") or norm_row.get("company") or "",
                            "board": norm_row.get("listingboard") or norm_row.get("board") or norm_row.get("papan") or "Utama",
                            "sector": norm_row.get("sector") or norm_row.get("sektor") or norm_row.get("industry") or "",
                        }
                    )
            if parsed:
                return url, parsed
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{url}: {exc}")
    raise RuntimeError("All GitHub fallback sources failed: " + " | ".join(errors))


def sync_tickers(output_path: Path = TICKERS_FILE) -> dict[str, Any]:
    """Sync all IDX tickers from IDX endpoint (or GitHub fallback) and preserve index flags."""
    existing = _load_existing_directory(output_path)

    source_used = IDX_ENDPOINT
    source_type = "idx_official"
    idx_error: str | None = None

    try:
        fetched_rows = _fetch_from_idx()
    except Exception as exc:  # noqa: BLE001
        idx_error = str(exc)
        try:
            source_used, fetched_rows = _fetch_from_github_fallback()
            source_type = "github_fallback"
        except Exception as fb_exc:  # noqa: BLE001
            return {
                "status": "error",
                "error_code": "SYNC_FAILED",
                "message": f"IDX failed ({idx_error}); fallback failed ({fb_exc})",
            }

    merged: dict[str, dict[str, Any]] = {}

    # Seed with existing entries first so no curated index flags or tickers are lost.
    for code, prev in existing.items():
        indexes = list(prev.get("indexes", []))
        is_lq45 = bool(prev.get("is_lq45", "LQ45" in indexes))
        is_idx80 = bool(prev.get("is_idx80", "IDX80" in indexes))
        if is_lq45 and "LQ45" not in indexes:
            indexes.append("LQ45")
        if is_idx80 and "IDX80" not in indexes:
            indexes.append("IDX80")
        merged[code] = {
            "ticker": code,
            "name": prev.get("name", ""),
            "board": prev.get("board", "Utama"),
            "sector": prev.get("sector", ""),
            "indexes": indexes,
            "is_lq45": is_lq45,
            "is_idx80": is_idx80,
        }

    new_count = 0
    updated_count = 0
    for row in fetched_rows:
        code = row["ticker"]
        if code in merged:
            entry = merged[code]
            if row["name"]:
                entry["name"] = row["name"]
            if row["board"]:
                entry["board"] = row["board"]
            if row["sector"]:
                entry["sector"] = row["sector"]
            updated_count += 1
        else:
            merged[code] = {
                "ticker": code,
                "name": row["name"] or f"{code} Tbk.",
                "board": row["board"] or "Utama",
                "sector": row["sector"] or "Unknown",
                "indexes": [],
                "is_lq45": False,
                "is_idx80": False,
            }
            new_count += 1

    sorted_tickers = {k: merged[k] for k in sorted(merged)}
    lq45_count = sum(1 for v in sorted_tickers.values() if v.get("is_lq45"))
    idx80_count = sum(1 for v in sorted_tickers.values() if v.get("is_idx80"))

    output_payload = {
        "metadata": {
            "exchange": "IDX",
            "currency": "IDR",
            "lot_size": 100,
            "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "source_type": source_type,
            "source_url": source_used,
            "total_tickers": len(sorted_tickers),
            "lq45_count": lq45_count,
            "idx80_count": idx80_count,
        },
        "tickers": sorted_tickers,
    }

    with output_path.open("w", encoding="utf-8") as fh:
        json.dump(output_payload, fh, indent=2, ensure_ascii=False)

    return {
        "status": "ok",
        "source_type": source_type,
        "source_url": source_used,
        "idx_error_if_fallback": idx_error,
        "output_path": str(output_path),
        "total_tickers": len(sorted_tickers),
        "new_tickers_added": new_count,
        "existing_updated": updated_count,
        "lq45_count": lq45_count,
        "idx80_count": idx80_count,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Sync full IDX listed stock directory into shared/idx_tickers.json."
    )
    parser.add_argument(
        "--output",
        type=str,
        default=str(TICKERS_FILE),
        help="Target JSON file path (default: shared/idx_tickers.json).",
    )
    parser.add_argument("--json", action="store_true", help="Output result as JSON.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    result = sync_tickers(output_path=Path(args.output))

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        if result["status"] != "ok":
            print(f"Error [{result.get('error_code')}]: {result.get('message')}", file=sys.stderr)
            return 1
        print(
            f"Synced {result['total_tickers']} IDX tickers via {result['source_type']} "
            f"(new: {result['new_tickers_added']}, LQ45: {result['lq45_count']}, IDX80: {result['idx80_count']})"
        )

    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
