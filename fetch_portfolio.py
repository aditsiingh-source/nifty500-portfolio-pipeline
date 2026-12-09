import json
import os
from datetime import datetime, timezone, timedelta
import pandas as pd
import yfinance as yf

BENCHMARK_TICKER = "^CRSLDX"  # NIFTY 500 on Yahoo Finance
PORTFOLIO_FILE = "portfolio.csv"
OUTPUT_FILE = "data/portfolio_state.json"
IST = timezone(timedelta(hours=5, minutes=30))


def normalize_series(series: pd.Series) -> pd.Series:
    s = series.dropna().copy()
    s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
    return s[~s.index.duplicated(keep="last")].sort_index()


def get_close_on_or_after(series: pd.Series, target_date: str) -> float | None:
    target = pd.Timestamp(target_date).normalize()
    subset = series[series.index >= target]
    return float(subset.iloc[0]) if not subset.empty else None


def parse_buy_date(raw: str) -> pd.Timestamp:
    s = str(raw).strip()
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        return pd.to_datetime(s, format="%Y-%m-%d").normalize()
    return pd.to_datetime(s, dayfirst=True, format="mixed").normalize()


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
        earliest_buy = df["buy_date"].map(parse_buy_date).min()
        fetch_start = (earliest_buy - timedelta(days=10)).strftime("%Y-%m-%d")
    else:
        earliest_buy = None
        fetch_start = (datetime.now() - timedelta(days=45)).strftime("%Y-%m-%d")

    raw_bench = yf.Ticker(BENCHMARK_TICKER).history(start=fetch_start)["Close"]
    bench_hist = normalize_series(raw_bench)
    if bench_hist.empty:
        raise RuntimeError(f"Failed to fetch benchmark data for {BENCHMARK_TICKER}")

    bench_last_close = round(float(bench_hist.iloc[-1]), 2)
    bench_last_date = bench_hist.index[-1].strftime("%Y-%m-%d")

    holdings = []
    stock_histories: dict[str, dict] = {}

    # 3. Fetch ONLY active portfolio stocks (0 API calls if empty)
    if has_stocks:
        total_weight = df["weight"].fillna(0).sum()
        use_equal_weight = total_weight <= 0
        equal_w = round(100.0 / len(df), 2)

        for _, row in df.iterrows():
            raw_symbol = str(row["symbol"]).strip().upper()
            yf_symbol = f"{raw_symbol}.NS"
            buy_ts = parse_buy_date(row["buy_date"])
            buy_date_str = buy_ts.strftime("%Y-%m-%d")
            buy_price = float(row["buy_price"])
            weight = equal_w if use_equal_weight else float(row["weight"])

            stock_fetch_start = (buy_ts - timedelta(days=10)).strftime("%Y-%m-%d")
            hist_df = yf.Ticker(yf_symbol).history(
                start=stock_fetch_start, auto_adjust=True, actions=True
            )
            stock_hist = (
                normalize_series(hist_df["Close"])
                if not hist_df.empty and "Close" in hist_df.columns
                else pd.Series(dtype=float)
            )

            if stock_hist.empty:
                print(f"WARNING: No price data returned for {yf_symbol}, skipping.")
                continue

            splits = (
                normalize_series(hist_df["Stock Splits"])
                if "Stock Splits" in hist_df.columns
                else pd.Series(dtype=float)
            )
            post_buy_splits = splits[(splits.index > buy_ts) & (splits > 0)]
            split_factor = float(post_buy_splits.prod()) if not post_buy_splits.empty else 1.0
            adjusted_buy_price = round(buy_price / split_factor, 2)

            last_close = round(float(stock_hist.iloc[-1]), 2)
            last_date = stock_hist.index[-1].strftime("%Y-%m-%d")
            stock_return_pct = round(
                ((last_close - adjusted_buy_price) / adjusted_buy_price) * 100, 2
            )

            bench_at_buy = get_close_on_or_after(bench_hist, buy_date_str)
            if bench_at_buy:
                bench_ret_since_buy = round(
                    ((bench_last_close - bench_at_buy) / bench_at_buy) * 100, 2
                )
                alpha_pct = round(stock_return_pct - bench_ret_since_buy, 2)
            else:
                bench_ret_since_buy = None
                alpha_pct = None

            sparkline = [round(float(v), 2) for v in stock_hist.tail(30).tolist()]

            holdings.append({
                "symbol": raw_symbol,
                "name": str(row["name"]).strip(),
                "buy_date": buy_date_str,
                "buy_price": buy_price,
                "adjusted_buy_price": adjusted_buy_price,
                "split_factor": split_factor,
                "last_close": last_close,
                "last_date": last_date,
                "weight_pct": weight,
                "return_pct": stock_return_pct,
                "benchmark_return_since_buy_pct": bench_ret_since_buy,
                "alpha_pct": alpha_pct,
                "sparkline": sparkline,
            })

            stock_histories[raw_symbol] = {
                "series": stock_hist,
                "buy_ts": buy_ts,
                "buy_price": adjusted_buy_price,
                "weight": weight,
            }

    # 4. Build daily rebased equity curve & underwater drawdown series
    chart_series = []
    max_port_dd = 0.0
    max_bench_dd = 0.0

    if holdings:
        chart_bench = bench_hist[bench_hist.index >= earliest_buy]
        if chart_bench.empty:
            chart_bench = bench_hist.tail(30)

        trading_dates = chart_bench.index
        bench_base = float(chart_bench.iloc[0])

        # Align each stock's closing prices to the benchmark trading calendar
        aligned_prices = {}
        first_active_date = {}
        for sym, meta in stock_histories.items():
            s = meta["series"].reindex(trading_dates).ffill()
            aligned_prices[sym] = s
            valid_dates = trading_dates[(trading_dates >= meta["buy_ts"]) & s.notna()]
            first_active_date[sym] = valid_dates[0] if len(valid_dates) > 0 else None

        port_index = 100.0
        port_peak = 100.0
        bench_peak = 100.0

        for idx, dt in enumerate(trading_dates):
            # Benchmark rebased index & drawdown
            bench_index = (float(chart_bench.iloc[idx]) / bench_base) * 100.0
            bench_peak = max(bench_peak, bench_index)
            bench_dd = round(((bench_index - bench_peak) / bench_peak) * 100.0, 2)
            max_bench_dd = min(max_bench_dd, bench_dd)

            # Portfolio TWR daily return across active holdings
            weighted_ret_sum = 0.0
            active_weight_sum = 0.0

            for sym, meta in stock_histories.items():
                start_dt = first_active_date[sym]
                if start_dt is None or dt < start_dt:
                    continue

                curr_price = aligned_prices[sym].iloc[idx]
                if pd.isna(curr_price):
                    continue

                if dt == start_dt:
                    daily_ret = (float(curr_price) - meta["buy_price"]) / meta["buy_price"]
                else:
                    prev_price = aligned_prices[sym].iloc[idx - 1]
                    if pd.isna(prev_price) or prev_price <= 0:
                        continue
                    daily_ret = (float(curr_price) - float(prev_price)) / float(prev_price)

                weighted_ret_sum += daily_ret * meta["weight"]
                active_weight_sum += meta["weight"]

            if active_weight_sum > 0:
                port_daily_ret = weighted_ret_sum / active_weight_sum
                port_index *= (1.0 + port_daily_ret)

            port_peak = max(port_peak, port_index)
            port_dd = round(((port_index - port_peak) / port_peak) * 100.0, 2)
            max_port_dd = min(max_port_dd, port_dd)

            port_ret_pct = round(port_index - 100.0, 2)
            bench_ret_pct = round(bench_index - 100.0, 2)

            chart_series.append({
                "date": dt.strftime("%Y-%m-%d"),
                "portfolio_return_pct": port_ret_pct,
                "benchmark_return_pct": bench_ret_pct,
                "alpha_pct": round(port_ret_pct - bench_ret_pct, 2),
                "portfolio_drawdown_pct": port_dd,
                "benchmark_drawdown_pct": bench_dd,
            })
    else:
        # 100% cash mode: last 30 trading days of NIFTY 500 only
        chart_bench = bench_hist.tail(30)
        bench_base = float(chart_bench.iloc[0])
        bench_peak = 100.0

        for idx, dt in enumerate(chart_bench.index):
            bench_index = (float(chart_bench.iloc[idx]) / bench_base) * 100.0
            bench_peak = max(bench_peak, bench_index)
            bench_dd = round(((bench_index - bench_peak) / bench_peak) * 100.0, 2)
            max_bench_dd = min(max_bench_dd, bench_dd)
            bench_ret_pct = round(bench_index - 100.0, 2)

            chart_series.append({
                "date": dt.strftime("%Y-%m-%d"),
                "portfolio_return_pct": 0.0,
                "benchmark_return_pct": bench_ret_pct,
                "alpha_pct": round(-bench_ret_pct, 2),
                "portfolio_drawdown_pct": 0.0,
                "benchmark_drawdown_pct": bench_dd,
            })

    # 5. Compute portfolio-level summary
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
        beating_count = sum(1 for h in holdings if h["alpha_pct"] is not None and h["alpha_pct"] > 0)
    else:
        port_return = 0.0
        bench_matched_ret = 0.0
        net_alpha = 0.0
        beating_count = 0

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
            "beating_benchmark_count": beating_count,
            "portfolio_return_pct": port_return,
            "benchmark_matched_return_pct": bench_matched_ret,
            "net_alpha_pct": net_alpha,
            "max_drawdown_pct": max_port_dd,
            "benchmark_max_drawdown_pct": max_bench_dd,
        },
        "holdings": holdings,
        "chart_series": chart_series,
    }

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    print(
        f"SUCCESS | NIFTY 500: {bench_last_close} ({bench_last_date}) | "
        f"Holdings: {len(holdings)} | Chart Points: {len(chart_series)} | "
        f"Max DD: {max_port_dd}% vs Bench {max_bench_dd}%"
    )


if __name__ == "__main__":
    main()
