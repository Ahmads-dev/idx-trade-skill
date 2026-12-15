"""IDX Indonesian stock news & corporate catalyst aggregator via Google News RSS."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from shared.fetcher import (  # noqa: E402
    TickerNotFoundError,
    TickerValidationError,
    normalize_ticker,
    validate_ticker_local,
)

CATALYST_RULES: dict[str, tuple[str, ...]] = {
    "Dividen": ("dividen", "cum date", "ex date", "pembagian laba", "interim"),
    "RUPS": ("rups", "rupst", "rupslb", "rapat umum pemegang saham"),
    "Akuisisi / Right Issue": (
        "akuisisi",
        "right issue",
        "hmetd",
        "private placement",
        "merger",
        "divestasi",
        "ekspansi",
        "stock split",
        "buyback",
    ),
    "Laporan Keuangan": (
        "laporan keuangan",
        "laba bersih",
        "pendapatan",
        "kuartal",
        "kinerja",
        "q1",
        "q2",
        "q3",
        "q4",
    ),
    "Suspensi / UMA": (
        "suspensi",
        "uma",
        "unusual market activity",
        "fca",
        "pemantauan khusus",
        "gembok",
    ),
    "Rebalancing Indeks": (
        "msci",
        "ftse",
        "lq45",
        "idx80",
        "idx30",
        "kompas100",
        "rebalancing",
    ),
}


def classify_catalyst(title: str) -> tuple[str, list[str]]:
    """Classify a news headline into an IDX corporate catalyst category."""
    lower = title.lower()
    for category, keywords in CATALYST_RULES.items():
        matched = [kw for kw in keywords if kw in lower]
        if matched:
            return category, matched
    return "Umum", []


def build_google_news_rss_url(ticker: str) -> str:
    """Build Indonesian Google News RSS search URL for an IDX ticker."""
    query = urllib.parse.quote_plus(f"{ticker} saham")
    return f"https://news.google.com/rss/search?q={query}&hl=id&gl=ID&ceid=ID:id"


def _parse_rss_entries(rss_url: str, limit: int) -> list[dict[str, str]]:
    """Fetch and parse RSS items using feedparser if available, else stdlib XML."""
    try:
        import feedparser  # type: ignore[import-not-found]

        feed = feedparser.parse(rss_url)
        if getattr(feed, "bozo", False) and not getattr(feed, "entries", None):
            raise RuntimeError(f"RSS parse error: {getattr(feed, 'bozo_exception', 'unknown')}")

        entries: list[dict[str, str]] = []
        for entry in feed.entries[:limit]:
            source_obj = entry.get("source")
            source_name = (
                source_obj.get("title", "") if isinstance(source_obj, dict) else ""
            )
            entries.append(
                {
                    "title": str(entry.get("title", "")).strip(),
                    "link": str(entry.get("link", "")).strip(),
                    "published": str(entry.get("published", "")).strip(),
                    "source": source_name,
                }
            )
        return entries
    except ImportError:
        req = urllib.request.Request(
            rss_url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; idx-trader-skill/1.0)"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw_xml = resp.read()
        root = ET.fromstring(raw_xml)
        items = root.findall("./channel/item")
        entries = []
        for item in items[:limit]:
            source_el = item.find("source")
            entries.append(
                {
                    "title": (item.findtext("title") or "").strip(),
                    "link": (item.findtext("link") or "").strip(),
                    "published": (item.findtext("pubDate") or "").strip(),
                    "source": (source_el.text or "").strip() if source_el is not None else "",
                }
            )
        return entries


def fetch_news_catalysts(
    ticker: str,
    limit: int = 10,
    strict: bool = True,
) -> dict[str, Any]:
    """Fetch and categorize Indonesian news catalysts for an IDX ticker."""
    try:
        base, yf_ticker = normalize_ticker(ticker)
    except TickerValidationError as exc:
        return {
            "status": "error",
            "ticker": ticker,
            "error_code": "INVALID_TICKER",
            "message": str(exc),
        }

    meta: dict[str, Any] = {"ticker": base, "yf_ticker": yf_ticker}
    if strict:
        try:
            meta = validate_ticker_local(base)
        except TickerNotFoundError as exc:
            return {
                "status": "error",
                "ticker": base,
                "error_code": "TICKER_NOT_IN_DIRECTORY",
                "message": str(exc),
            }

    rss_url = build_google_news_rss_url(base)
    try:
        raw_entries = _parse_rss_entries(rss_url, limit=limit)
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "error",
            "ticker": base,
            "error_code": "RSS_FETCH_ERROR",
            "message": f"Failed to fetch Google News RSS for {base}: {exc}",
        }

    articles: list[dict[str, Any]] = []
    category_counts: dict[str, int] = {}

    for entry in raw_entries:
        category, matched_keywords = classify_catalyst(entry["title"])
        category_counts[category] = category_counts.get(category, 0) + 1
        articles.append(
            {
                **entry,
                "category": category,
                "matched_keywords": matched_keywords,
            }
        )

    return {
        "status": "ok",
        "ticker": base,
        "yf_ticker": yf_ticker,
        "meta": meta,
        "rss_url": rss_url,
        "total_fetched": len(articles),
        "category_summary": category_counts,
        "articles": articles,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Fetch and classify Indonesian news & corporate catalysts for an IDX stock."
    )
    parser.add_argument("--ticker", type=str, required=True, help="IDX ticker code (e.g. BBCA).")
    parser.add_argument("--limit", type=int, default=10, help="Max articles to fetch (default: 10).")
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

    result = fetch_news_catalysts(
        ticker=args.ticker,
        limit=max(1, args.limit),
        strict=not args.no_strict,
    )

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        if result["status"] != "ok":
            print(f"Error [{result.get('error_code')}]: {result.get('message')}", file=sys.stderr)
            return 1
        print(f"News Catalysts for {result['ticker']} ({result['total_fetched']} articles):")
        for art in result["articles"]:
            print(f"  [{art['category']}] {art['title']} ({art['published']})")

    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
