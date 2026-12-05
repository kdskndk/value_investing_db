"""Download financial statements from Yahoo Finance (via yfinance) and map
them onto the key numbers the book uses (Ch. 7-10).

Raw downloads are cached as JSON under ./cache so re-runs are fast and do not
hammer Yahoo. Use --refresh in screen.py to force a new download.
"""
from __future__ import annotations

import json
import math
import random
import time
from datetime import datetime, timedelta
from pathlib import Path

from metrics import Snapshot, YearData

CACHE_DIR = Path(__file__).resolve().parent / "cache"

# Quote currencies that are sub-units of the reporting currency.
SUBUNITS = {"GBp": ("GBP", 0.01), "GBX": ("GBP", 0.01), "ZAc": ("ZAR", 0.01),
            "ZAC": ("ZAR", 0.01), "ILA": ("ILS", 0.01)}


# --------------------------------------------------------------------------
# Download + cache
# --------------------------------------------------------------------------
def _df_to_dict(df) -> dict:
    """DataFrame (rows = line items, columns = period dates) -> {date: {item: value}}."""
    import pandas as pd
    out: dict = {}
    if df is None or getattr(df, "empty", True):
        return out
    for col in df.columns:
        try:
            key = pd.Timestamp(col).strftime("%Y-%m-%d")
        except Exception:
            key = str(col)
        row = {}
        for item, val in df[col].items():
            try:
                f = float(val)
                row[str(item)] = None if math.isnan(f) else f
            except (TypeError, ValueError):
                row[str(item)] = None
        out[key] = row
    return out


def _retry(fn, tries=4):
    for k in range(tries):
        try:
            return fn()
        except Exception as exc:  # rate limits, transient network errors
            if k == tries - 1:
                raise
            msg = str(exc).lower()
            wait = (2 ** k) * (5 if "rate" in msg or "too many" in msg else 1)
            time.sleep(wait + random.random())


def fetch_raw(ticker: str, max_age_days: float | None = 7, refresh: bool = False) -> dict:
    """Financial statements + info for one ticker, from cache when fresh enough.

    max_age_days=None accepts a cached copy of any age (used by --prices-only).
    """
    CACHE_DIR.mkdir(exist_ok=True)
    path = CACHE_DIR / f"{ticker.replace('/', '_')}.json"
    cached = None
    if path.exists():
        try:
            cached = json.loads(path.read_text())
        except ValueError:
            cached = None
    if cached and not refresh:
        age = datetime.now() - datetime.fromisoformat(cached.get("fetched_at", "2000-01-01"))
        if max_age_days is None or age < timedelta(days=max_age_days):
            return cached

    import yfinance as yf
    # When Yahoo rate-limits it often answers with empty data instead of an error.
    # Back off and try again; never cache an empty download, or the stock would
    # show as INSUFFICIENT DATA for the next 7 days.
    for attempt in range(3):
        t = yf.Ticker(ticker)
        raw = {
            "ticker": ticker,
            "fetched_at": datetime.now().isoformat(timespec="seconds"),
            "info": _retry(lambda: t.info) or {},
            "income": _df_to_dict(_retry(lambda: t.income_stmt)),
            "balance": _df_to_dict(_retry(lambda: t.balance_sheet)),
            "cashflow": _df_to_dict(_retry(lambda: t.cashflow)),
            "q_balance": _df_to_dict(_retry(lambda: t.quarterly_balance_sheet)),
        }
        if raw["income"] or raw["balance"]:
            path.write_text(json.dumps(raw, default=str))
            return raw
        if attempt < 2:
            time.sleep(60 * (attempt + 1) + random.random() * 10)
    if cached and (cached.get("income") or cached.get("balance")):
        return cached  # keep last good download rather than losing the stock this run
    raise RuntimeError("Yahoo returned no financial statements (rate limit or no data)")


def fetch_prices(tickers: list[str], chunk: int = 200) -> dict[str, tuple[float, str]]:
    """Latest daily close for many tickers in a few batched requests.

    Returns {ticker: (close, 'YYYY-MM-DD')}. Prices are in the same quote currency
    (and sub-unit, e.g. GBp) as Ticker.info, so they can replace info['currentPrice'].
    """
    import pandas as pd
    import yfinance as yf
    out: dict[str, tuple[float, str]] = {}
    for i in range(0, len(tickers), chunk):
        part = tickers[i:i + chunk]
        df = _retry(lambda: yf.download(part, period="5d", interval="1d", group_by="ticker",
                                        auto_adjust=False, progress=False, threads=True))
        if df is None or df.empty:
            continue
        for t in part:
            try:
                col = df[t]["Close"] if isinstance(df.columns, pd.MultiIndex) else df["Close"]
            except KeyError:
                continue
            s = col.dropna()
            if len(s):
                out[t] = (float(s.iloc[-1]), str(s.index[-1])[:10])
        time.sleep(1 + random.random())
    return out


_FX_CACHE: dict[tuple[str, str], float | None] = {}


def fx_rate(frm: str, to: str) -> float | None:
    """Units of `to` per one unit of `frm` (handles GBp-style sub-units)."""
    if not frm or not to:
        return None
    mult = 1.0
    if frm in SUBUNITS:
        frm, mult = SUBUNITS[frm]
    if to in SUBUNITS:
        to, div = SUBUNITS[to]
        mult /= div
    if frm == to:
        return mult
    key = (frm, to)
    if key not in _FX_CACHE:
        try:
            import yfinance as yf
            hist = _retry(lambda: yf.Ticker(f"{frm}{to}=X").history(period="5d"))
            _FX_CACHE[key] = float(hist["Close"].dropna().iloc[-1])
        except Exception:
            _FX_CACHE[key] = None
    rate = _FX_CACHE[key]
    return None if rate is None else rate * mult


# --------------------------------------------------------------------------
# Mapping Yahoo line items to the book's key numbers
# --------------------------------------------------------------------------
def pick(row: dict, *labels):
    for lab in labels:
        v = row.get(lab)
        if v is not None:
            return v
    return None


def _sum(*vals):
    vals = [v for v in vals if v is not None]
    return sum(vals) if vals else None


def nibcl(bs: dict):
    """Ch. 7: non-interest-bearing current liabilities = accounts payable,
    accrued expenses, deferred income, income taxes payable."""
    payables_accrued = pick(bs, "Payables And Accrued Expenses")
    if payables_accrued is None:
        payables = pick(bs, "Payables")
        if payables is None:
            payables = _sum(pick(bs, "Accounts Payable"),
                            pick(bs, "Total Tax Payable", "Income Tax Payable"))
        payables_accrued = _sum(payables, pick(bs, "Current Accrued Expenses"))
    deferred = pick(bs, "Current Deferred Revenue", "Current Deferred Liabilities")
    total = _sum(payables_accrued, deferred)
    if total is None:
        # Ch. 7: "One may decide to simply deduct all non-interest-bearing
        # current liabilities without scrutiny. That should work acceptably."
        cl = pick(bs, "Current Liabilities")
        if cl is not None:
            debt = pick(bs, "Current Debt And Capital Lease Obligation", "Current Debt") or 0.0
            total = max(cl - debt, 0.0)
    return total


def intangibles(bs: dict):
    v = pick(bs, "Goodwill And Other Intangible Assets")
    if v is None:
        v = _sum(pick(bs, "Goodwill"), pick(bs, "Other Intangible Assets"))
    return v or 0.0


def book_value(bs: dict):
    # Ch. 10: shareholders' equity, excluding noncontrolling interests
    return pick(bs, "Stockholders Equity", "Common Stock Equity")


def total_liabilities(bs: dict):
    v = pick(bs, "Total Liabilities Net Minority Interest", "Total Liabilities")
    if v is None:
        ta, eq = pick(bs, "Total Assets"), pick(bs, "Total Equity Gross Minority Interest")
        if ta is not None and eq is not None:
            v = ta - eq
    return v


def lease_liability(bs: dict):
    v = pick(bs, "Capital Lease Obligations")
    if v is None:
        v = _sum(pick(bs, "Long Term Capital Lease Obligation"),
                 pick(bs, "Current Capital Lease Obligation"))
    return v


def _nearest(table: dict, date: str, days: int = 45) -> dict:
    if date in table:
        return table[date]
    d0 = datetime.fromisoformat(date)
    best, gap = {}, timedelta(days=days)
    for k, row in table.items():
        try:
            g = abs(datetime.fromisoformat(k) - d0)
        except ValueError:
            continue
        if g <= gap:
            best, gap = row, g
    return best


def build_years(raw: dict) -> list[YearData]:
    years = []
    for date, inc in raw.get("income", {}).items():
        bs = _nearest(raw.get("balance", {}), date)
        cf = _nearest(raw.get("cashflow", {}), date)
        cfo = pick(cf, "Operating Cash Flow", "Cash Flow From Continuing Operating Activities")
        capex = pick(cf, "Capital Expenditure", "Purchase Of PPE")
        if capex is None and cfo is not None and pick(cf, "Free Cash Flow") is not None:
            capex = cfo - pick(cf, "Free Cash Flow")
        shares = pick(inc, "Diluted Average Shares", "Basic Average Shares")
        if shares is None:
            shares = pick(bs, "Ordinary Shares Number", "Share Issued")
        years.append(YearData(
            period=date,
            operating_income=pick(inc, "Operating Income", "Total Operating Income As Reported"),
            cfo=cfo,
            capex=None if capex is None else abs(capex),
            total_assets=pick(bs, "Total Assets"),
            cash=pick(bs, "Cash And Cash Equivalents", "Cash Financial") or 0.0,
            nibcl=nibcl(bs) if bs else None,
            goodwill=pick(bs, "Goodwill") or 0.0,
            intangibles=intangibles(bs) if bs else None,
            total_liabilities=total_liabilities(bs) if bs else None,
            book_value=book_value(bs) if bs else None,
            diluted_shares=shares,
            net_income=pick(inc, "Net Income Common Stockholders", "Net Income"),
            lease_liability=lease_liability(bs) if bs else None,
            interest_expense=pick(inc, "Interest Expense", "Interest Expense Non Operating"),
            total_debt=pick(bs, "Total Debt"),
            repurchases=abs(pick(cf, "Repurchase Of Capital Stock", "Common Stock Payments") or 0.0),
            dividends=abs(pick(cf, "Cash Dividends Paid", "Common Stock Dividend Paid") or 0.0),
        ))
    return sorted(years, key=lambda y: y.period)


def build_snapshot(raw: dict) -> tuple[Snapshot, dict]:
    """Current price data + most recent balance sheet (quarterly when available)."""
    info = raw.get("info", {}) or {}
    trade_ccy = info.get("currency")
    fin_ccy = info.get("financialCurrency") or (SUBUNITS.get(trade_ccy, (trade_ccy,))[0])

    bs_date, bs = "", {}
    for table in (raw.get("q_balance", {}), raw.get("balance", {})):
        dated = sorted((d for d, r in table.items() if r.get("Total Assets") is not None), reverse=True)
        if dated:
            bs_date, bs = dated[0], table[dated[0]]
            break

    price = info.get("currentPrice") or info.get("regularMarketPrice") or info.get("previousClose")
    shares = info.get("impliedSharesOutstanding") or info.get("sharesOutstanding")
    if not shares:
        shares = pick(bs, "Ordinary Shares Number", "Share Issued")

    fx = fx_rate(trade_ccy, fin_ccy) if trade_ccy and fin_ccy else 1.0
    mcap = price * shares * fx if (price and shares and fx) else None

    pays = [o.get("totalPay") for o in info.get("companyOfficers", []) or []
            if isinstance(o, dict) and o.get("totalPay")]
    snap = Snapshot(
        market_cap=mcap,
        shares_outstanding=shares,
        price=price,
        fx_trading_to_reporting=fx or 1.0,
        preferred=pick(bs, "Preferred Stock", "Preferred Stock Equity") or 0.0,
        noncontrolling_interest=pick(bs, "Minority Interest") or 0.0,
        debt=pick(bs, "Total Debt") or _sum(pick(bs, "Current Debt And Capital Lease Obligation",
                                                 "Current Debt"),
                                            pick(bs, "Long Term Debt And Capital Lease Obligation",
                                                 "Long Term Debt")) or 0.0,
        cash=pick(bs, "Cash And Cash Equivalents", "Cash Financial") or 0.0,
        book_value=book_value(bs) if bs else None,
        intangibles=intangibles(bs) if bs else None,
        total_liabilities=total_liabilities(bs) if bs else None,
        balance_sheet_date=bs_date,
        max_exec_pay=max(pays) if pays else None,
        fx_reporting_to_usd=fx_rate(fin_ccy, "USD") if pays and fin_ccy else None,
    )
    meta = {
        "name": info.get("longName") or info.get("shortName") or raw.get("ticker"),
        "country": info.get("country", ""),
        "sector": info.get("sector", ""),
        "industry": info.get("industry", ""),
        "exchange": info.get("exchange", ""),
        "currency": trade_ccy or "",
        "financial_currency": fin_ccy or "",
        "insider_ownership": info.get("heldPercentInsiders"),
        "quote_type": info.get("quoteType", ""),
    }
    return snap, meta
