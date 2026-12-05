#!/usr/bin/env python3
"""Screen stocks with the quantitative model from "Good Stocks Cheap".

Examples
--------
  python screen.py --list-markets
  python screen.py --market sp500 ftse100 dax
  python screen.py --region se --min-mcap 300e6 --limit 200
  python screen.py --tickers AAPL MSFT SAP.DE NOVO-B.CO
  python screen.py --tickers-file my_tickers.txt
  python screen.py --detail KO           # year-by-year breakdown for one stock

Verdicts
--------
  BUY CANDIDATE      good (Ch.11 metrics) AND inexpensive (Ch.14 MCAP/FCF <= 8,
                     EV/OI <= 7 with and without cash subtracted)
  WATCHLIST          good but not inexpensive - wait for the limit price
  NOT GOOD           failed at least one Ch.11 performance benchmark
  INSUFFICIENT DATA  could not compute the required metrics

A BUY CANDIDATE has only passed the numbers. The book's qualitative steps
(understanding the business, strategic analysis, shareholder-friendliness)
still have to be done by you before buying.
"""
from __future__ import annotations

import argparse
import csv
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path

import metrics as M

ORDER = {"BUY CANDIDATE": 0, "WATCHLIST": 1, "GOOD - NO PRICE": 2, "NOT GOOD": 3, "INSUFFICIENT DATA": 4,
         "ERROR": 5}


def pct(x):
    return "" if x is None else f"{x * 100:.1f}%"


def num(x, d=1):
    return "" if x is None else f"{x:,.{d}f}"


def analyse(ticker: str, bm: M.Benchmarks, opts: M.Options, refresh: bool, cyclical: set[str],
            max_age_days: float | None = 7, prices: dict | None = None) -> dict:
    import data as D
    try:
        raw = D.fetch_raw(ticker, max_age_days=max_age_days, refresh=refresh)
        price_as_of = raw.get("fetched_at", "")[:10]
        if prices and ticker in prices:
            close, price_as_of = prices[ticker]
            raw = {**raw, "info": {**(raw.get("info") or {}), "currentPrice": close}}
        years = D.build_years(raw)
        snap, meta = D.build_snapshot(raw)
        o = M.Options(**{**opts.__dict__, "backvalue": ticker.upper() in cyclical})
        e = M.evaluate(years, snap, bm, o)
    except Exception as exc:
        return {"ticker": ticker, "verdict": "ERROR", "flags": f"{type(exc).__name__}: {exc}"}
    m = e.metrics
    r = {
        "ticker": ticker, "name": meta["name"], "country": meta["country"], "sector": meta["sector"],
        "industry": meta["industry"], "verdict": e.verdict,
        "price": snap.price, "currency": meta["currency"], "price_as_of": price_as_of,
        "limit_price": m.get("limit_price"), "limit_price_cash_subtracted": m.get("limit_price_cash_subtracted"),
        "price_to_limit": m.get("price_to_limit"),
        "roce_worst": m.get("roce_worst"), "fcfroce_worst": m.get("fcfroce_worst"),
        **{f"roce_{k}": v for k, v in (m.get("roce") or {}).items()},
        **{f"fcfroce_{k}": v for k, v in (m.get("fcfroce") or {}).items()},
        "d_oi_fds": m.get("d_oi_fds"), "d_fcf_fds": m.get("d_fcf_fds"),
        "d_bv_fds": m.get("d_bv_fds"), "d_tbv_fds": m.get("d_tbv_fds"),
        "liabilities_to_equity": m.get("liabilities_to_equity"),
        "mcap_fcf": m.get("mcap_fcf"), "ev_oi_high": m.get("ev_oi_high"), "ev_oi_low": m.get("ev_oi_low"),
        "mcap_bv": m.get("mcap_bv"), "mcap_tbv": m.get("mcap_tbv"),
        "mcap_fcf_backvalued": m.get("mcap_fcf_backvalued"),
        "ev_oi_backvalued_high": m.get("ev_oi_backvalued_high"),
        "market_cap_reporting_ccy": m.get("market_cap"), "reporting_currency": meta["financial_currency"],
        "insider_ownership": meta["insider_ownership"],
        "fiscal_years": " ".join(p[:4] for p in e.years_used),
        "balance_sheet_date": snap.balance_sheet_date,
        "failed_checks": "; ".join(e.failed()), "unknown_checks": "; ".join(e.unknown()),
        "flags": "; ".join(e.flags),
        "_eval": e, "_snap": snap,
    }
    return r


def print_detail(r: dict) -> None:
    e: M.Evaluation = r["_eval"]
    print(f"\n{r['ticker']} - {r.get('name')}  ({r.get('sector')} / {r.get('industry')})")
    print(f"Verdict: {r['verdict']}    price {num(r.get('price'), 2)} {r.get('currency')}"
          f"    limit price {num(r.get('limit_price'), 2)}"
          f" (cash-subtracted EV: {num(r.get('limit_price_cash_subtracted'), 2)})")
    print("\nKey numbers by fiscal year (reporting currency, millions):")
    hdr = ["year", "OI", "FCF", "CE w/cash", "CE w/o cash", "BV", "TBV", "FDS (m)",
           "OI/FDS", "FCF/FDS", "ROCE*", "FCFROCE*"]
    print("  " + "".join(f"{h:>12}" for h in hdr))
    for y in e.per_year:
        mil = lambda v: num(None if v is None else v / 1e6, 0)  # noqa: E731
        row = [y["period"][:4], mil(y["operating_income"]), mil(y["fcf"]), mil(y["ce_with_cash"]),
               mil(y["ce_without_cash"]), mil(y["book_value"]), mil(y["tangible_book_value"]),
               mil(y["diluted_shares"]), num(y["oi_per_share"], 2), num(y["fcf_per_share"], 2),
               pct(y["roce_end_with_cash"]), pct(y["fcfroce_end_with_cash"])]
        print("  " + "".join(f"{c:>12}" for c in row))
    print("  * single-year, end of period, cash not subtracted (information only)")
    m = e.metrics
    print("\nMulti-year averages (Ch.11):")
    for k in ("roce", "fcfroce"):
        vers = m.get(k) or {}
        print(f"  {k.upper():8} " + "  ".join(f"{n}={pct(v)}" for n, v in vers.items()))
    print("\nChecks:")
    for c in e.checks:
        status = {True: "PASS", False: "FAIL", None: "n/a "}[c.passed]
        val = pct(c.value) if ("ROCE" in c.name or "growth" in c.name or "FDS" in c.name) else num(c.value, 2)
        print(f"  [{status}] {c.name:<45} {val:>10}   rule {c.rule:<22} (Ch.{c.chapter})")
    print(f"\n  dBV/FDS {pct(m.get('d_bv_fds'))}   dTBV/FDS {pct(m.get('d_tbv_fds'))}   (information only)")
    if m.get("mcap_fcf_backvalued") is not None:
        print(f"  Backvalued to prior year: MCAP/FCF {num(m.get('mcap_fcf_backvalued'))}, "
              f"EV/OI {num(m.get('ev_oi_backvalued_high'))}  (only meaningful for cyclicals)")
    if e.flags:
        print("\nFlags:")
        for f in e.flags:
            print(f"  - {f}")
    print("\nStill to do by hand (qualitative steps): understand the business; breadth, forces,"
          "\nmoat and market-growth analysis; compensation, related-party transactions,"
          "\nbuybacks below value, dividends.")


def print_summary(rows: list[dict], top: int) -> None:
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    print("\nSummary: " + ", ".join(f"{k}: {v}" for k, v in sorted(counts.items(), key=lambda kv: ORDER[kv[0]])))
    cols = [("ticker", 11, str), ("name", 28, str), ("price", 10, lambda v: num(v, 2)),
            ("currency", 4, str), ("limit_price", 10, lambda v: num(v, 2)),
            ("roce_worst", 8, pct), ("fcfroce_worst", 8, pct), ("d_oi_fds", 8, pct),
            ("d_fcf_fds", 8, pct), ("liabilities_to_equity", 6, lambda v: num(v, 1)),
            ("mcap_fcf", 7, lambda v: num(v, 1)), ("ev_oi_high", 7, lambda v: num(v, 1))]
    heads = ["ticker", "name", "price", "ccy", "limit", "ROCE", "FCFROCE", "dOI/FDS", "dFCF/FDS",
             "L/E", "P/FCF", "EV/OI"]
    for verdict in ("BUY CANDIDATE", "WATCHLIST"):
        sel = [r for r in rows if r["verdict"] == verdict]
        if verdict == "WATCHLIST":
            sel.sort(key=lambda r: r.get("price_to_limit") or 1e9)
        if not sel:
            continue
        title = verdict + ("S" if verdict == "BUY CANDIDATE" else " (closest to limit price first)")
        print(f"\n{title}:")
        print("  " + " ".join(f"{h:>{w}}" if i > 1 else f"{h:<{w}}" for i, (h, (_, w, _)) in
                              enumerate(zip(heads, cols))))
        for r in sel[:top]:
            cells = []
            for i, (key, w, fmt) in enumerate(cols):
                v = r.get(key)
                s = fmt(v) if v is not None else ""
                s = s[:w]
                cells.append(f"{s:<{w}}" if i <= 1 else f"{s:>{w}}")
            print("  " + " ".join(cells))
            if r.get("flags"):
                print(f"  {'':11} flags: {r['flags']}")


def write_csv(rows: list[dict], path: Path) -> None:
    keys = [k for k in rows[0].keys() if not k.startswith("_")] if rows else []
    for r in rows:
        for k in r:
            if not k.startswith("_") and k not in keys:
                keys.append(k)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k) for k in keys})


def write_tickers(tickers: list[str], path: Path) -> None:
    """One Yahoo symbol per line, so the file can be fed back in with --tickers-file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(tickers) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = p.add_argument_group("universe")
    src.add_argument("--market", nargs="+", default=[], help="index key(s) or group (eu, korea, australia, canada), see --list-markets")
    src.add_argument("--region", nargs="+", default=[], help="Yahoo screener country code(s) or group (eu, korea, australia, canada)")
    src.add_argument("--min-mcap", type=float, default=300e6, help="min market cap for --region (USD-ish)")
    src.add_argument("--limit", type=int, default=250, help="max tickers per country for --region")
    src.add_argument("--tickers", nargs="+", default=[], help="explicit Yahoo symbols")
    src.add_argument("--tickers-file", help="file with Yahoo symbols (whitespace/comma separated)")
    src.add_argument("--list-markets", action="store_true")
    p.add_argument("--detail", nargs="+", default=[], help="print a full breakdown for these tickers")
    p.add_argument("--cyclical", nargs="+", default=[],
                   help="tickers in definitively cyclical industries: also accept backvalued multiples (Ch.14)")
    p.add_argument("--subtract-goodwill", action="store_true", help="remove goodwill from capital employed (Ch.7)")
    p.add_argument("--lease-adjust", action="store_true",
                   help="add interest on lease liabilities back to operating income (Ch.8). Off by "
                        "default: the conservative choice")
    p.add_argument("--refresh", action="store_true", help="ignore cached downloads")
    p.add_argument("--max-age-days", type=float, default=7,
                   help="re-download financial statements older than this (default 7)")
    p.add_argument("--prices-only", action="store_true",
                   help="daily mode: reuse cached financial statements of any age and fetch only "
                        "the latest closing prices (a few batched requests)")
    p.add_argument("--universe-out", help="also write every screened ticker to this file, "
                                          "for later --tickers-file --prices-only runs")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--top", type=int, default=40, help="rows per section in the console summary")
    p.add_argument("--out", default=f"results/screen_{date.today():%Y%m%d}.csv")
    p.add_argument("--tickers-out", default=f"results/qualified_{date.today():%Y%m%d}.txt",
                   help="where to write the tickers that pass every quantitative check "
                        "(written only if there are any)")
    th = p.add_argument_group("benchmarks (book defaults; bend deliberately, Ch.14)")
    bm_defaults = M.Benchmarks()
    for name, val in bm_defaults.__dict__.items():
        th.add_argument(f"--{name.replace('_', '-')}", type=type(val), default=val, dest=f"bm_{name}")
    a = p.parse_args(argv)

    import universe as U
    if a.list_markets:
        U.list_markets()
        return 0

    tickers: list[str] = list(a.tickers) + list(a.detail)
    if a.tickers_file:
        tickers += U.file_tickers(a.tickers_file)
    for key in U.expand(a.market, U.MARKET_GROUPS):
        if key not in U.MARKETS:
            p.error(f"unknown market '{key}'. Use --list-markets")
        try:
            got = U.market_tickers(key)
            print(f"{key}: {len(got)} tickers", file=sys.stderr)
            tickers += got
        except Exception as exc:
            print(f"warning: {key}: {exc}", file=sys.stderr)
    for reg in U.expand(a.region, U.REGION_GROUPS):
        try:
            got = U.region_tickers(reg, a.min_mcap, a.limit)
            print(f"region {reg}: {len(got)} tickers", file=sys.stderr)
            tickers += got
        except Exception as exc:
            print(f"warning: region {reg}: {exc}", file=sys.stderr)
    tickers = list(dict.fromkeys(t.strip().upper() for t in tickers if t.strip()))
    if not tickers:
        p.error("no tickers: give --market, --region, --tickers or --tickers-file")

    bm = M.Benchmarks(**{k[3:]: v for k, v in vars(a).items() if k.startswith("bm_")})
    opts = M.Options(subtract_goodwill=a.subtract_goodwill, lease_adjust=a.lease_adjust)
    cyclical = {t.upper() for t in a.cyclical}

    if a.universe_out:
        write_tickers(tickers, Path(a.universe_out))
    prices, max_age = None, a.max_age_days
    if a.prices_only:
        import data as D
        prices = D.fetch_prices(tickers)
        max_age = None
        print(f"prices: {len(prices)}/{len(tickers)} tickers", file=sys.stderr)

    rows: list[dict] = []
    with ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        futs = {pool.submit(analyse, t, bm, opts, a.refresh, cyclical, max_age, prices): t
                for t in tickers}
        for i, f in enumerate(as_completed(futs), 1):
            r = f.result()
            rows.append(r)
            print(f"\r[{i}/{len(tickers)}] {r['ticker']:<12} {r['verdict']:<18}", end="", file=sys.stderr)
    print(file=sys.stderr)

    rows.sort(key=lambda r: (ORDER.get(r["verdict"], 9), r.get("price_to_limit") or 1e9))
    for t in a.detail:
        r = next((r for r in rows if r["ticker"] == t.upper()), None)
        if r and "_eval" in r:
            print_detail(r)
        elif r:
            print(f"\n{t}: {r['verdict']} {r.get('flags', '')}")
    if len(rows) > len(a.detail) or not a.detail:
        print_summary(rows, a.top)
    errors = [r for r in rows if r["verdict"] == "ERROR"]
    if errors:
        print(f"\n{len(errors)} ticker(s) failed to download, e.g. {errors[0]['ticker']}: {errors[0]['flags']}")
    out = Path(a.out)
    write_csv(rows, out)
    print(f"\nFull results: {out}")
    qualified = [r["ticker"] for r in rows if r["verdict"] == "BUY CANDIDATE"]
    if qualified:
        tick_path = Path(a.tickers_out)
        write_tickers(qualified, tick_path)
        print(f"Qualifying tickers ({len(qualified)}): {tick_path}")
    else:
        print("No ticker passed every quantitative check; no ticker file written.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
