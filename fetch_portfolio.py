#!/usr/bin/env python3
"""Fetch NIFTY 500 (^CRSLDX) and conditional portfolio stock prices into data/portfolio_state.json."""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import yfinance as yf

BENCHMARK_SYMBOL = "^CRSLDX"
BENCHMARK_NAME = "NIFTY 500"
IST = timezone(timedelta(hours=5, minutes=30))

ROOT_DIR = Path(__file__).resolve().parent
DEFAULT_PORTFOLIO_PATH = ROOT_DIR / "portfolio.csv"
DEFAULT_OUTPUT_PATH = ROOT_DIR / "data" / "portfolio_state.json"


def load_portfolio(csv_path: Path) -> list[dict[str, Any]]:
    if not csv_path.exists():
        return []
    holdings: list[dict[str, Any]] = []
    with csv_path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            symbol = (row.get("symbol") or "").strip().upper()
            if not symbol:
                continue
            qty = float((row.get("quantity") or "0").strip())
            avg_price = float((row.get("avg_buy_price") or "0").strip())
            if qty <= 0:
                continue
            holdings.append(
                {
                    "symbol": symbol,
                    "quantity": qty,
                    "avg_buy_price": avg_price,
                    "buy_date": (row.get("buy_date") or "").strip(),
                    "notes": (row.get("notes") or "").strip(),
                }
            )
    return holdings


def fetch_close_series(
    symbol: str, period: str = "3mo", retries: int = 3
) -> list[dict[str, Any]]:
    for attempt in range(1, retries + 1):
        ticker = yf.Ticker(symbol)
        hist = ticker.history(period=period, interval="1d", auto_adjust=False)
        if hist is not None and not hist.empty and "Close" in hist.columns:
            closes = hist["Close"].dropna()
            series: list[dict[str, Any]] = []
            for idx, val in closes.items():
                dt_str = idx.strftime("%Y-%m-%d")
                series.append({"date": dt_str, "close": round(float(val), 4)})
            if series:
                return series
        if attempt < retries:
            time.sleep(2 * attempt)
    return []


def build_benchmark_payload() -> dict[str, Any]:
    series = fetch_close_series(BENCHMARK_SYMBOL, period="3mo")
    if not series:
        raise RuntimeError(f"Failed to fetch benchmark data for {BENCHMARK_SYMBOL}.")

    latest = series[-1]
    prev = series[-2] if len(series) >= 2 else None
    latest_close = latest["close"]
    prev_close = prev["close"] if prev else None
    change = round(latest_close - prev_close, 4) if prev_close is not None else None
    change_pct = (
        round((change / prev_close) * 100.0, 4)
        if change is not None and prev_close
        else None
    )

    return {
        "symbol": BENCHMARK_SYMBOL,
        "name": BENCHMARK_NAME,
        "latest_close": latest_close,
        "previous_close": prev_close,
        "change": change,
        "change_pct": change_pct,
        "as_of_date": latest["date"],
        "history": series,
    }


def build_portfolio_state(portfolio_path: Path) -> dict[str, Any]:
    now_utc = datetime.now(timezone.utc)
    now_ist = now_utc.astimezone(IST)

    holdings = load_portfolio(portfolio_path)
    benchmark = build_benchmark_payload()

    if not holdings:
        # Strict Rule 2: Zero stock API calls when portfolio.csv has zero rows (100% cash).
        return {
            "generated_at_utc": now_utc.isoformat(),
            "generated_at_ist": now_ist.isoformat(),
            "benchmark": benchmark,
            "summary": {
                "holdings_count": 0,
                "is_cash_only": True,
                "total_invested": 0.0,
                "total_current_value": 0.0,
                "total_unrealized_pnl": 0.0,
                "total_unrealized_pnl_pct": None,
                "day_pnl": 0.0,
                "day_pnl_pct": None,
            },
            "holdings": [],
        }

    unique_symbols = sorted({h["symbol"] for h in holdings})
    price_cache: dict[str, list[dict[str, Any]]] = {}
    for sym in unique_symbols:
        price_cache[sym] = fetch_close_series(sym, period="1mo")

    enriched_holdings: list[dict[str, Any]] = []
    total_invested = 0.0
    total_current_value = 0.0
    total_prev_value = 0.0
    total_day_pnl = 0.0

    for h in holdings:
        sym = h["symbol"]
        qty = h["quantity"]
        avg_price = h["avg_buy_price"]
        invested = round(qty * avg_price, 2)
        total_invested += invested

        series = price_cache.get(sym, [])
        if not series:
            enriched_holdings.append(
                {
                    **h,
                    "latest_close": None,
                    "previous_close": None,
                    "as_of_date": None,
                    "day_change": None,
                    "day_change_pct": None,
                    "invested_value": invested,
                    "current_value": None,
                    "unrealized_pnl": None,
                    "unrealized_pnl_pct": None,
                    "weight_pct": None,
                    "fetch_status": "error",
                }
            )
            continue

        latest = series[-1]
        prev = series[-2] if len(series) >= 2 else None
        latest_close = latest["close"]
        prev_close = prev["close"] if prev else None

        current_val = round(qty * latest_close, 2)
        unrealized_pnl = round(current_val - invested, 2)
        unrealized_pnl_pct = (
            round((unrealized_pnl / invested) * 100.0, 2) if invested > 0 else None
        )

        day_change = (
            round(latest_close - prev_close, 4) if prev_close is not None else None
        )
        day_change_pct = (
            round((day_change / prev_close) * 100.0, 2)
            if day_change is not None and prev_close
            else None
        )
        holding_day_pnl = (
            round(qty * day_change, 2) if day_change is not None else 0.0
        )

        total_current_value += current_val
        total_prev_value += qty * prev_close if prev_close is not None else current_val
        total_day_pnl += holding_day_pnl

        enriched_holdings.append(
            {
                **h,
                "latest_close": latest_close,
                "previous_close": prev_close,
                "as_of_date": latest["date"],
                "day_change": day_change,
                "day_change_pct": day_change_pct,
                "invested_value": invested,
                "current_value": current_val,
                "unrealized_pnl": unrealized_pnl,
                "unrealized_pnl_pct": unrealized_pnl_pct,
                "weight_pct": None,
                "fetch_status": "ok",
            }
        )

    for item in enriched_holdings:
        if item["current_value"] is not None and total_current_value > 0:
            item["weight_pct"] = round(
                (item["current_value"] / total_current_value) * 100.0, 2
            )

    total_invested = round(total_invested, 2)
    total_current_value = round(total_current_value, 2)
    total_unrealized_pnl = round(total_current_value - total_invested, 2)
    total_unrealized_pnl_pct = (
        round((total_unrealized_pnl / total_invested) * 100.0, 2)
        if total_invested > 0
        else None
    )
    total_day_pnl = round(total_day_pnl, 2)
    day_pnl_pct = (
        round((total_day_pnl / total_prev_value) * 100.0, 2)
        if total_prev_value > 0
        else None
    )

    return {
        "generated_at_utc": now_utc.isoformat(),
        "generated_at_ist": now_ist.isoformat(),
        "benchmark": benchmark,
        "summary": {
            "holdings_count": len(enriched_holdings),
            "is_cash_only": False,
            "total_invested": total_invested,
            "total_current_value": total_current_value,
            "total_unrealized_pnl": total_unrealized_pnl,
            "total_unrealized_pnl_pct": total_unrealized_pnl_pct,
            "day_pnl": total_day_pnl,
            "day_pnl_pct": day_pnl_pct,
        },
        "holdings": enriched_holdings,
    }


def write_json_atomic(output_path: Path, payload: dict[str, Any]) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=".portfolio_state_", suffix=".json.tmp", dir=str(output_path.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
            f.write("\n")
        os.replace(tmp_name, output_path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fetch NIFTY 500 benchmark and conditional portfolio prices."
    )
    parser.add_argument(
        "--portfolio",
        default=str(DEFAULT_PORTFOLIO_PATH),
        help=f"Path to portfolio.csv (default: {DEFAULT_PORTFOLIO_PATH})",
    )
    parser.add_argument(
        "--output",
        default=str(DEFAULT_OUTPUT_PATH),
        help=f"Output JSON path (default: {DEFAULT_OUTPUT_PATH})",
    )
    args = parser.parse_args(argv)

    state = build_portfolio_state(Path(args.portfolio))
    write_json_atomic(Path(args.output), state)
    print(
        f"Updated {args.output}: "
        f"benchmark={state['benchmark']['latest_close']} ({state['benchmark']['as_of_date']}), "
        f"holdings={state['summary']['holdings_count']}, "
        f"cash_only={state['summary']['is_cash_only']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
