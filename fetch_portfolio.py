import json
import os
from datetime import datetime, timezone, timedelta
import pandas as pd
import yfinance as yf

BENCHMARK_TICKER = "^CRSLDX"  # NIFTY 500 on Yahoo Finance
PORTFOLIO_FILE = "portfolio.csv"
OUTPUT_FILE = "data/portfolio_state.json"
IST = timezone(timedelta(hours=5, minutes=30))


def get_close_on_or_after(series: pd.Series, target_date: str) -> float | None:
    target = pd.Timestamp(target_date)
    subset = series[series.index >= target]
    return float(subset.iloc[0]) if not subset.empty else None


def main():
    os.makedirs(os.path.dirname(OUTPUT_FILE), exist_ok=True)

    # 1. Load portfolio.csv safely
    if os.path.exists(PORTFOLIO_FILE) and os.path.getsize(PORTFOLIO_FILE) > 0:
        df = pd.read_csv(PORTFOLIO_FILE).dropna(subset=["symbol", "buy_date", "buy_price"])
    else:
        df = pd.DataFrame(columns=["symbol", "name", "buy_date", "buy_price", "weight"])

    has_stocks = not df.empty

    # 2. Always fetch NIFTY 500 (^CRSLDX)
    if has_stocks:
        earliest_buy = pd.to_datetime(df["buy_date"]).min()
        start_date = (earliest_buy - timedelta(days=7)).strftime("%Y-%m-%d")
    else:
        start_date = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")

    bench_hist = yf.Ticker(BENCHMARK_TICKER).history(start=start_date)["Close"].dropna()
    if bench_hist.empty:
        raise RuntimeError(f"Failed to fetch benchmark data for {BENCHMARK_TICKER}")

    bench_hist.index = bench_hist.index.tz_localize(None)
    bench_last_close = round(float(bench_hist.iloc[-1]), 2)
    bench_last_date = bench_hist.index[-1].strftime("%Y-%m-%d")

    holdings = []

    # 3. Fetch ONLY active portfolio stocks (0 API calls if empty)
    if has_stocks:
        total_weight = df["weight"].fillna(0).sum()
        use_equal_weight = total_weight <= 0
        equal_w = round(100.0 / len(df), 2)

        for _, row in df.iterrows():
            raw_symbol = str(row["symbol"]).strip().upper()
            yf_symbol = f"{raw_symbol}.NS"
            buy_date = str(row["buy_date"]).strip()
            buy_price = float(row["buy_price"])
            weight = equal_w if use_equal_weight else float(row["weight"])

            stock_hist = yf.Ticker(yf_symbol).history(period="7d")["Close"].dropna()
            if stock_hist.empty:
                print(f"WARNING: No price data returned for {yf_symbol}, skipping.")
                continue

            last_close = round(float(stock_hist.iloc[-1]), 2)
            last_date = stock_hist.index[-1].tz_localize(None).strftime("%Y-%m-%d")
            stock_return_pct = round(((last_close - buy_price) / buy_price) * 100, 2)

            bench_at_buy = get_close_on_or_after(bench_hist, buy_date)
            if bench_at_buy:
                bench_ret_since_buy = round(((bench_last_close - bench_at_buy) / bench_at_buy) * 100, 2)
                alpha_pct = round(stock_return_pct - bench_ret_since_buy, 2)
            else:
                bench_ret_since_buy = None
                alpha_pct = None

            holdings.append({
                "symbol": raw_symbol,
                "name": str(row["name"]).strip(),
                "buy_date": buy_date,
                "buy_price": buy_price,
                "last_close": last_close,
                "last_date": last_date,
                "weight_pct": weight,
                "return_pct": stock_return_pct,
                "benchmark_return_since_buy_pct": bench_ret_since_buy,
                "alpha_pct": alpha_pct,
            })

    # 4. Compute portfolio-level summary
    if holdings:
        w_sum = sum(h["weight_pct"] for h in holdings) or 1.0
        port_return = round(sum(h["return_pct"] * h["weight_pct"] for h in holdings) / w_sum, 2)
        valid_bench = [h for h in holdings if h["benchmark_return_since_buy_pct"] is not None]
        if valid_bench:
            vb_w_sum = sum(h["weight_pct"] for h in valid_bench) or 1.0
            bench_matched_ret = round(
                sum(h["benchmark_return_since_buy_pct"] * h["weight_pct"] for h in valid_bench) / vb_w_sum, 2
            )
            net_alpha = round(port_return - bench_matched_ret, 2)
        else:
            bench_matched_ret = None
            net_alpha = None
    else:
        port_return = 0.0
        bench_matched_ret = 0.0
        net_alpha = 0.0

    payload = {
        "updated_at_ist": datetime.now(IST).strftime("%Y-%m-%d %H:%M IST"),
        "universe": "NIFTY 500",
        "benchmark": {
            "name": "NIFTY 500",
            "ticker": BENCHMARK_TICKER,
            "last_close": bench_last_close,
            "last_date": bench_last_date,
        },
        "summary": {
            "portfolio_active": len(holdings) > 0,
            "holdings_count": len(holdings),
            "portfolio_return_pct": port_return,
            "benchmark_matched_return_pct": bench_matched_ret,
            "net_alpha_pct": net_alpha,
        },
        "holdings": holdings,
    }

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    print(
        f"SUCCESS | NIFTY 500: {bench_last_close} ({bench_last_date}) | "
        f"Holdings: {len(holdings)} | Portfolio Return: {port_return}%"
    )


if __name__ == "__main__":
    main()
