#!/usr/bin/env python3
"""Deterministic CLI for managing portfolio.csv without corrupting CSV formatting."""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path
from typing import Any

FIELDNAMES = ["symbol", "quantity", "avg_buy_price", "buy_date", "notes"]
DEFAULT_PORTFOLIO_PATH = Path(__file__).resolve().parent / "portfolio.csv"


def normalize_symbol(raw: str, keep_raw: bool = False) -> str:
    symbol = raw.strip().upper()
    if not symbol:
        raise ValueError("Symbol cannot be empty.")
    if not keep_raw and "." not in symbol and not symbol.startswith("^"):
        symbol = f"{symbol}.NS"
    return symbol


def parse_positive_float(value: str, field_name: str, allow_zero: bool = False) -> float:
    try:
        num = float(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid number (got {value!r}).") from exc
    if allow_zero:
        if num < 0:
            raise ValueError(f"{field_name} must be >= 0 (got {num}).")
    else:
        if num <= 0:
            raise ValueError(f"{field_name} must be > 0 (got {num}).")
    return num


def validate_buy_date(raw: str) -> str:
    cleaned = raw.strip()
    if not cleaned:
        return ""
    try:
        date.fromisoformat(cleaned)
    except ValueError as exc:
        raise ValueError(f"buy_date must be YYYY-MM-DD (got {raw!r}).") from exc
    return cleaned


def format_number(num: float) -> str:
    if num.is_integer():
        return str(int(num))
    return f"{num:.6f}".rstrip("0").rstrip(".")


def read_holdings(csv_path: Path) -> list[dict[str, str]]:
    if not csv_path.exists():
        return []
    with csv_path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            return []
        missing = [col for col in FIELDNAMES if col not in reader.fieldnames]
        if missing:
            raise ValueError(f"CSV is missing required columns: {', '.join(missing)}")
        rows: list[dict[str, str]] = []
        for row in reader:
            sym = (row.get("symbol") or "").strip()
            if not sym:
                continue
            rows.append({col: (row.get(col) or "").strip() for col in FIELDNAMES})
        return rows


def write_holdings_atomic(csv_path: Path, rows: list[dict[str, str]]) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    sorted_rows = sorted(rows, key=lambda r: r["symbol"])
    fd, tmp_name = tempfile.mkstemp(
        prefix=".portfolio_", suffix=".csv.tmp", dir=str(csv_path.parent)
    )
    try:
        with os.fdopen(fd, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDNAMES, lineterminator="\n")
            writer.writeheader()
            for row in sorted_rows:
                writer.writerow({col: row.get(col, "") for col in FIELDNAMES})
        os.replace(tmp_name, csv_path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def cmd_add(args: argparse.Namespace) -> int:
    csv_path = Path(args.file)
    symbol = normalize_symbol(args.symbol, keep_raw=args.raw_symbol)
    qty = parse_positive_float(args.quantity, "quantity", allow_zero=False)
    avg_price = parse_positive_float(args.avg_price, "avg_buy_price", allow_zero=True)
    buy_date = validate_buy_date(args.buy_date or "")
    notes = (args.notes or "").strip()

    rows = read_holdings(csv_path)
    if any(r["symbol"] == symbol for r in rows):
        print(
            f"Error: {symbol} already exists in {csv_path}. Use 'edit' to update it.",
            file=sys.stderr,
        )
        return 1

    rows.append(
        {
            "symbol": symbol,
            "quantity": format_number(qty),
            "avg_buy_price": format_number(avg_price),
            "buy_date": buy_date,
            "notes": notes,
        }
    )
    write_holdings_atomic(csv_path, rows)
    print(f"Added {symbol}: qty={format_number(qty)}, avg_buy_price={format_number(avg_price)}")
    return 0


def cmd_edit(args: argparse.Namespace) -> int:
    csv_path = Path(args.file)
    symbol = normalize_symbol(args.symbol, keep_raw=args.raw_symbol)
    rows = read_holdings(csv_path)

    target = next((r for r in rows if r["symbol"] == symbol), None)
    if target is None:
        print(f"Error: {symbol} not found in {csv_path}.", file=sys.stderr)
        return 1

    changed = False
    if args.quantity is not None:
        qty = parse_positive_float(args.quantity, "quantity", allow_zero=False)
        target["quantity"] = format_number(qty)
        changed = True
    if args.avg_price is not None:
        avg_price = parse_positive_float(args.avg_price, "avg_buy_price", allow_zero=True)
        target["avg_buy_price"] = format_number(avg_price)
        changed = True
    if args.buy_date is not None:
        target["buy_date"] = validate_buy_date(args.buy_date)
        changed = True
    if args.notes is not None:
        target["notes"] = args.notes.strip()
        changed = True

    if not changed:
        print("No fields specified to update.", file=sys.stderr)
        return 1

    write_holdings_atomic(csv_path, rows)
    print(f"Updated {symbol}: {target}")
    return 0


def cmd_remove(args: argparse.Namespace) -> int:
    csv_path = Path(args.file)
    symbol = normalize_symbol(args.symbol, keep_raw=args.raw_symbol)
    rows = read_holdings(csv_path)

    new_rows = [r for r in rows if r["symbol"] != symbol]
    if len(new_rows) == len(rows):
        print(f"Error: {symbol} not found in {csv_path}.", file=sys.stderr)
        return 1

    write_holdings_atomic(csv_path, new_rows)
    print(f"Removed {symbol}.")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    csv_path = Path(args.file)
    rows = read_holdings(csv_path)

    if args.json:
        print(json.dumps(rows, indent=2))
        return 0

    if not rows:
        print("Portfolio is empty (0 holdings — 100% cash).")
        return 0

    widths: dict[str, int] = {
        col: max(len(col), *(len(r[col]) for r in rows)) for col in FIELDNAMES
    }
    header = " | ".join(col.ljust(widths[col]) for col in FIELDNAMES)
    sep = "-+-".join("-" * widths[col] for col in FIELDNAMES)
    print(header)
    print(sep)
    for row in rows:
        print(" | ".join(row[col].ljust(widths[col]) for col in FIELDNAMES))
    return 0


def cmd_clear(args: argparse.Namespace) -> int:
    csv_path = Path(args.file)
    if not args.yes:
        if not sys.stdin.isatty():
            print("Error: pass --yes to clear holdings non-interactively.", file=sys.stderr)
            return 1
        confirm = input(f"Clear all holdings in {csv_path}? [y/N]: ").strip().lower()
        if confirm not in {"y", "yes"}:
            print("Aborted.")
            return 0

    write_holdings_atomic(csv_path, [])
    print(f"Cleared all holdings in {csv_path} (100% cash).")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Manage NSE holdings in portfolio.csv deterministically."
    )
    parser.add_argument(
        "-f",
        "--file",
        default=str(DEFAULT_PORTFOLIO_PATH),
        help=f"Path to portfolio CSV (default: {DEFAULT_PORTFOLIO_PATH})",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_add = sub.add_parser("add", help="Add a new stock holding")
    p_add.add_argument("--symbol", required=True, help="NSE ticker (e.g. RELIANCE or RELIANCE.NS)")
    p_add.add_argument("--quantity", required=True, help="Number of shares (> 0)")
    p_add.add_argument("--avg-price", required=True, help="Average buy price in INR (>= 0)")
    p_add.add_argument("--buy-date", default="", help="Optional purchase date (YYYY-MM-DD)")
    p_add.add_argument("--notes", default="", help="Optional notes")
    p_add.add_argument(
        "--raw-symbol", action="store_true", help="Do not auto-append .NS suffix"
    )
    p_add.set_defaults(func=cmd_add)

    p_edit = sub.add_parser("edit", help="Edit an existing stock holding")
    p_edit.add_argument("--symbol", required=True, help="NSE ticker to update")
    p_edit.add_argument("--quantity", default=None, help="New share quantity (> 0)")
    p_edit.add_argument("--avg-price", default=None, help="New average buy price (>= 0)")
    p_edit.add_argument("--buy-date", default=None, help="New purchase date (YYYY-MM-DD)")
    p_edit.add_argument("--notes", default=None, help="New notes")
    p_edit.add_argument(
        "--raw-symbol", action="store_true", help="Do not auto-append .NS suffix"
    )
    p_edit.set_defaults(func=cmd_edit)

    p_remove = sub.add_parser("remove", help="Remove a stock holding")
    p_remove.add_argument("--symbol", required=True, help="NSE ticker to remove")
    p_remove.add_argument(
        "--raw-symbol", action="store_true", help="Do not auto-append .NS suffix"
    )
    p_remove.set_defaults(func=cmd_remove)

    p_list = sub.add_parser("list", help="List current holdings")
    p_list.add_argument("--json", action="store_true", help="Output as JSON")
    p_list.set_defaults(func=cmd_list)

    p_clear = sub.add_parser("clear", help="Remove all holdings (100%% cash)")
    p_clear.add_argument("-y", "--yes", action="store_true", help="Skip confirmation prompt")
    p_clear.set_defaults(func=cmd_clear)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except ValueError as exc:
        print(f"Validation error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
