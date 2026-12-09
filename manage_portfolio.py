import argparse
import os
import pandas as pd

PORTFOLIO_FILE = "portfolio.csv"
COLUMNS = ["symbol", "name", "buy_date", "buy_price", "weight"]


def load_df() -> pd.DataFrame:
    if not os.path.exists(PORTFOLIO_FILE):
        return pd.DataFrame(columns=COLUMNS)
    df = pd.read_csv(PORTFOLIO_FILE)
    for col in COLUMNS:
        if col not in df.columns:
            df[col] = None
    return df[COLUMNS]


def save_df(df: pd.DataFrame):
    df.to_csv(PORTFOLIO_FILE, index=False)


def normalize_buy_date(raw: str) -> str:
    s = raw.strip()
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        dt = pd.to_datetime(s, format="%Y-%m-%d")
    else:
        dt = pd.to_datetime(s, dayfirst=True, format="mixed")
    return dt.strftime("%d-%m-%Y")


def cmd_add(args):
    df = load_df()
    symbol = args.symbol.strip().upper()
    df = df[df["symbol"].str.upper() != symbol]  # Replace if exists
    new_row = pd.DataFrame([{
        "symbol": symbol,
        "name": args.name.strip(),
        "buy_date": normalize_buy_date(args.buy_date),
        "buy_price": float(args.buy_price),
        "weight": float(args.weight),
    }])
    df = pd.concat([df, new_row], ignore_index=True)
    save_df(df)
    print(f"Saved {symbol} to {PORTFOLIO_FILE}.")


def cmd_remove(args):
    df = load_df()
    symbol = args.symbol.strip().upper()
    before = len(df)
    df = df[df["symbol"].str.upper() != symbol]
    save_df(df)
    print(f"Removed {symbol}." if len(df) < before else f"{symbol} not found.")


def cmd_clear(_args):
    save_df(pd.DataFrame(columns=COLUMNS))
    print(f"Cleared all holdings in {PORTFOLIO_FILE}.")


def cmd_list(_args):
    df = load_df()
    print("Portfolio is empty (100% cash)." if df.empty else df.to_string(index=False))


def main():
    parser = argparse.ArgumentParser(description="Manage portfolio.csv holdings")
    sub = parser.add_subparsers(dest="command", required=True)

    p_add = sub.add_parser("add", help="Add or update a stock")
    p_add.add_argument("--symbol", required=True, help="NSE symbol without .NS (e.g., RELIANCE)")
    p_add.add_argument("--name", required=True, help="Company display name")
    p_add.add_argument("--buy-date", required=True, help="DD-MM-YYYY")
    p_add.add_argument("--buy-price", required=True, type=float)
    p_add.add_argument("--weight", type=float, default=0.0, help="Portfolio weight % (0 = equal weight)")
    p_add.set_defaults(func=cmd_add)

    p_rem = sub.add_parser("remove", help="Remove a stock by symbol")
    p_rem.add_argument("--symbol", required=True)
    p_rem.set_defaults(func=cmd_remove)

    p_clr = sub.add_parser("clear", help="Remove all stocks (100% cash)")
    p_clr.set_defaults(func=cmd_clear)

    p_lst = sub.add_parser("list", help="List current holdings")
    p_lst.set_defaults(func=cmd_list)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
