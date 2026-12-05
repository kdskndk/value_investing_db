"""
Quantitative methods from Kenneth Jeffrey Marshall,
"Good Stocks Cheap: Value Investing with Confidence for a Lifetime of Stock
Market Outperformance" (McGraw-Hill, 2017).

Only the book's *quantitative* tools are implemented here. The qualitative
steps (understanding the business, breadth/forces/moat analysis, most of
shareholder-friendliness) cannot be automated and are left to the reader.

This module is pure Python (no third-party imports) so it can be unit-tested
against the book's worked examples (see tests/test_metrics.py).

Chapter map
-----------
Ch. 7  Capital employed  = total assets - excess cash - non-interest-bearing
                           current liabilities (- goodwill, optional)
                           (+ capitalized operating leases)
Ch. 8  Operating income  (+ lease expense - new depreciation if leases capitalized)
Ch. 9  Levered free cash flow = cash flow from operations - capex
                           (all capex treated as maintenance when unknown)
Ch. 10 Book value (equity excl. non-controlling interest), tangible book value,
       fully diluted shares
Ch. 11 Seven performance metrics: ROCE, FCFROCE, dOI/FDS, dFCF/FDS, dBV/FDS,
       dTBV/FDS, liabilities-to-equity; multi-year averages; benchmarks
Ch. 13 Executive-pay screen (the only numeric shareholder-friendliness rule)
Ch. 14 Price metrics: MCAP/FCF, EV/OI, MCAP/BV, MCAP/TBV; backvaluing;
       limit price
Ch. 17 Sell signal: EV/OI over 25
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from math import prod
from typing import Optional

Num = Optional[float]


# --------------------------------------------------------------------------
# Benchmarks -- every number below is stated in the book.
# --------------------------------------------------------------------------
@dataclass
class Benchmarks:
    # Ch. 11: "Instead I use 15 percent" (ROCE)
    roce_min: float = 0.15
    # Ch. 11: FCFROCE -- "10.2 percent is too high ... I use 8 percent"
    fcfroce_min: float = 0.08
    # Ch. 11: "if we're looking at a growth rate under 3 percent, we're
    # probably looking at a business that's shrinking"
    inflation: float = 0.03
    # Ch. 11: "As a general rule I like it to be no higher than 2 ...
    # I can be comfortable with a ratio as high as 7" (with buybacks funded
    # by cheap debt and otherwise great metrics)
    liab_to_equity_max: float = 2.0
    liab_to_equity_exception_max: float = 7.0
    # Ch. 14: "I like MCAP/FCF to be no higher than 8, and EV/OI to be no
    # higher than 7" ... "I prefer both MCAP/BV and MCAP/TBV to be no higher
    # than 3. But these are just qualifiers for me."
    mcap_fcf_max: float = 8.0
    ev_oi_max: float = 7.0
    mcap_bv_max: float = 3.0
    mcap_tbv_max: float = 3.0
    # Ch. 17: "If EV/OI is over 25, and there are no mitigating facts, I find
    # it hard to justify holding."
    ev_oi_sell: float = 25.0
    # Ch. 13: "if it's over $30,000,000, or over 5 percent of the lower of
    # free cash flow or net income, I'm not interested."
    exec_pay_max_usd: float = 30_000_000.0
    exec_pay_max_share: float = 0.05
    # Ch. 4 / Ch. 11: three years is the minimum for a meaningful average.
    min_years: int = 3


# --------------------------------------------------------------------------
# Input records
# --------------------------------------------------------------------------
@dataclass
class YearData:
    """Key numbers for one fiscal year (all in the reporting currency).

    capex is a positive number (cash spent).
    nibcl = non-interest-bearing current liabilities (accounts payable,
    accrued expenses, deferred income, income taxes payable).
    """
    period: str
    operating_income: Num = None
    cfo: Num = None
    capex: Num = None
    total_assets: Num = None
    cash: Num = None
    nibcl: Num = None
    goodwill: Num = None
    intangibles: Num = None          # goodwill + all other intangible assets
    total_liabilities: Num = None
    book_value: Num = None           # shareholders' equity excl. NCI
    diluted_shares: Num = None       # (weighted average) fully diluted shares
    net_income: Num = None
    lease_liability: Num = None      # present value of leases on balance sheet
    interest_expense: Num = None
    total_debt: Num = None
    repurchases: Num = None          # positive number (cash spent)
    dividends: Num = None            # positive number (cash paid)


@dataclass
class Snapshot:
    """Current market data plus the most recent balance sheet (Ch. 14 uses
    the most recent quarterly report for EV components and book values)."""
    market_cap: Num = None           # in reporting currency
    shares_outstanding: Num = None
    price: Num = None                # in trading currency
    fx_trading_to_reporting: float = 1.0
    preferred: Num = 0.0
    noncontrolling_interest: Num = 0.0
    debt: Num = None                 # short + long term interest-bearing debt
    cash: Num = None
    book_value: Num = None
    intangibles: Num = None
    total_liabilities: Num = None
    balance_sheet_date: str = ""
    max_exec_pay: Num = None         # reporting currency
    fx_reporting_to_usd: Num = None


@dataclass
class Options:
    subtract_goodwill: bool = False   # Ch. 7: "I often leave it in."
    lease_adjust: bool = False        # Ch. 8/9 lease capitalization adjustment
    lease_rate_default: float = 0.04  # used when no cost of debt can be derived
    backvalue: bool = False           # Ch. 14: only for definitively cyclical firms


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------
def safe_div(a: Num, b: Num) -> Num:
    if a is None or b is None or b == 0:
        return None
    return a / b


def _v(x: Num) -> float:
    return 0.0 if x is None else x


# --------------------------------------------------------------------------
# Ch. 7 -- Capital employed and present value
# --------------------------------------------------------------------------
def present_value(payments: list[float], rate: float) -> float:
    """Discount a stream of year-end payments (like the spreadsheet NPV
    function the book uses for capitalizing operating leases)."""
    return sum(p / (1 + rate) ** (i + 1) for i, p in enumerate(payments))


def capital_employed(total_assets: float, nibcl: Num, cash: Num = 0.0,
                     goodwill: Num = 0.0, capitalized_leases: Num = 0.0, *,
                     subtract_cash: bool, subtract_goodwill: bool = False) -> float:
    """Total assets, minus excess cash, minus non-interest-bearing current
    liabilities, possibly minus goodwill, plus capitalized operating leases.

    Because excess cash is hard to identify, the book computes two versions:
    all cash subtracted, and no cash subtracted."""
    ce = total_assets - _v(nibcl) + _v(capitalized_leases)
    if subtract_cash:
        ce -= _v(cash)
    if subtract_goodwill:
        ce -= _v(goodwill)
    return ce


# --------------------------------------------------------------------------
# Ch. 8 / Ch. 9 -- Operating income and free cash flow with leases capitalized
# --------------------------------------------------------------------------
def lease_adjusted_operating_income(operating_income: float, lease_expense: float,
                                    capitalized_leases: float, rate: float) -> float:
    """Add back the old lease expense, subtract the new depreciation, where
    depreciation = lease expense - (capitalized leases x interest rate).
    Net effect: operating income + interest on the pretend loan."""
    interest = capitalized_leases * rate
    depreciation = lease_expense - interest
    return operating_income + lease_expense - depreciation


def levered_free_cash_flow(cfo: float, capex: float, lease_payments: float = 0.0,
                           lease_interest: float = 0.0) -> float:
    """Cash flow from operations minus capex (all capex when maintenance capex
    cannot be separated), plus lease payments, minus interest on the
    capitalized leases."""
    return cfo - capex + lease_payments - lease_interest


# --------------------------------------------------------------------------
# Ch. 10 -- Book values
# --------------------------------------------------------------------------
def tangible_book_value(book_value: float, intangibles: Num) -> float:
    return book_value - _v(intangibles)


# --------------------------------------------------------------------------
# Ch. 11 -- Performance metrics
# --------------------------------------------------------------------------
def growth(first: Num, second: Num) -> Num:
    """(second - first) / first. Undefined when the base is not positive."""
    if first is None or second is None or first <= 0:
        return None
    return (second - first) / first


def geometric_mean_growth(rates: list[Num]) -> Num:
    """Ch. 4 / Ch. 11: add 100% to each year's rate, take the geometric mean,
    subtract 100%. Undefined if any year is missing or <= -100%."""
    if not rates or any(r is None or r <= -1 for r in rates):
        return None
    return prod(1 + r for r in rates) ** (1 / len(rates)) - 1


def per_share_growth(values: list[Num], shares: list[Num]) -> tuple[Num, list[Num]]:
    """Year-over-year growth of value per fully diluted share and its
    geometric-mean average. Returns (average, yearly_rates)."""
    ps = [safe_div(v, s) for v, s in zip(values, shares)]
    yearly = [growth(a, b) for a, b in zip(ps, ps[1:])]
    return geometric_mean_growth(yearly), yearly


def averaged_return(numerators: list[Num], capital: list[Num], *, beginning: bool) -> Num:
    """Normalized multi-year return: sum of numerators / sum of capital employed.

    End-of-period: year t numerator over year t capital employed.
    Beginning-of-period: year t numerator over year t-1 capital employed
    (so one fewer year is available)."""
    if beginning:
        nums, dens = numerators[1:], capital[:-1]
    else:
        nums, dens = numerators, capital
    if not nums or any(x is None for x in nums) or any(x is None for x in dens):
        return None
    den = sum(dens)
    if den <= 0:
        return None
    return sum(nums) / den


def four_return_versions(numerators: list[Num], ce_with_cash: list[Num],
                         ce_without_cash: list[Num]) -> dict[str, Num]:
    """The book's four measures: beginning/end of period x with/without cash."""
    return {
        "begin_with_cash": averaged_return(numerators, ce_with_cash, beginning=True),
        "begin_without_cash": averaged_return(numerators, ce_without_cash, beginning=True),
        "end_with_cash": averaged_return(numerators, ce_with_cash, beginning=False),
        "end_without_cash": averaged_return(numerators, ce_without_cash, beginning=False),
    }


def worst(values) -> Num:
    vals = [v for v in values if v is not None]
    return min(vals) if vals else None


def liabilities_to_equity(total_liabilities: Num, book_value: Num) -> Num:
    if total_liabilities is None or book_value is None or book_value <= 0:
        return None
    return total_liabilities / book_value


# --------------------------------------------------------------------------
# Ch. 14 -- Price metrics
# --------------------------------------------------------------------------
def enterprise_value(market_cap: float, preferred: Num, nci: Num, debt: Num,
                     cash: Num, *, subtract_cash: bool) -> float:
    """Market cap + preferred equity + noncontrolling interest + debt
    (- cash). Two versions because excess cash is unknowable."""
    ev = market_cap + _v(preferred) + _v(nci) + _v(debt)
    if subtract_cash:
        ev -= _v(cash)
    return ev


def positive_multiple(price: Num, denominator: Num) -> Num:
    """A multiple is only meaningful against a positive denominator."""
    if price is None or denominator is None or denominator <= 0:
        return None
    return price / denominator


def limit_price(shares: Num, fcf: Num, oi: Num, other_claims: float,
                mcap_fcf_max: float, ev_oi_max: float) -> Num:
    """Ch. 14: "What would the stock price have to sink to such that MCAP/FCF
    is no more than 8 and EV/OI is no more than 7? That becomes our limit
    price." other_claims = EV - market cap (preferred + NCI + debt - cash)."""
    if not shares or fcf is None or oi is None or fcf <= 0 or oi <= 0:
        return None
    max_mcap = min(mcap_fcf_max * fcf, ev_oi_max * oi - other_claims)
    return max(max_mcap, 0.0) / shares


# --------------------------------------------------------------------------
# The model: "Is it good?" then "Is it inexpensive?"
# --------------------------------------------------------------------------
@dataclass
class Check:
    name: str
    value: Num
    rule: str
    passed: Optional[bool]   # None = could not be evaluated
    chapter: str


@dataclass
class Evaluation:
    verdict: str = "INSUFFICIENT DATA"
    years_used: list[str] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)
    checks: list[Check] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    per_year: list[dict] = field(default_factory=list)

    def failed(self) -> list[str]:
        return [c.name for c in self.checks if c.passed is False]

    def unknown(self) -> list[str]:
        return [c.name for c in self.checks if c.passed is None]


def _cost_of_debt(y: YearData, default: float) -> float:
    """Ch. 7: the discount rate is the percentage the company pays to borrow.
    Approximated as interest expense / total debt."""
    r = safe_div(abs(y.interest_expense) if y.interest_expense else None, y.total_debt)
    return r if r is not None and r > 0 else default


def _usable(y: YearData) -> bool:
    return y.total_assets is not None and (y.operating_income is not None or y.cfo is not None)


def evaluate(years: list[YearData], snap: Snapshot,
             bm: Benchmarks | None = None, opts: Options | None = None) -> Evaluation:
    bm = bm or Benchmarks()
    opts = opts or Options()
    ev_ = Evaluation()
    years = sorted([y for y in years if _usable(y)], key=lambda y: y.period)
    ev_.years_used = [y.period for y in years]
    m = ev_.metrics

    if len(years) < bm.min_years:
        ev_.flags.append(f"only {len(years)} usable fiscal years (need {bm.min_years})")
        return ev_

    # ---- Key numbers per year (Ch. 7-10) --------------------------------
    oi, fcf, ce_with, ce_without, bv, tbv, fds = [], [], [], [], [], [], []
    for y in years:
        o = y.operating_income
        f = (y.cfo - y.capex) if (y.cfo is not None and y.capex is not None) else None
        if opts.lease_adjust and y.lease_liability:
            # Leases already sit on the balance sheet (inside total assets), so
            # only the income-statement half of the book's adjustment remains:
            # OI + lease expense - (lease expense - interest) = OI + interest.
            rate = _cost_of_debt(y, opts.lease_rate_default)
            if o is not None:
                o = o + y.lease_liability * rate
        oi.append(o)
        fcf.append(f)
        if y.total_assets is not None:
            # Leases are already inside total assets on post-2019 balance sheets
            # (IFRS 16 / ASC 842), so no capitalized-lease amount is added here.
            ce_with.append(capital_employed(y.total_assets, y.nibcl, y.cash, y.goodwill,
                                            subtract_cash=False,
                                            subtract_goodwill=opts.subtract_goodwill))
            ce_without.append(capital_employed(y.total_assets, y.nibcl, y.cash, y.goodwill,
                                               subtract_cash=True,
                                               subtract_goodwill=opts.subtract_goodwill))
        else:
            ce_with.append(None)
            ce_without.append(None)
        bv.append(y.book_value)
        tbv.append(tangible_book_value(y.book_value, y.intangibles) if y.book_value is not None else None)
        fds.append(y.diluted_shares)

    for i, y in enumerate(years):
        ev_.per_year.append({
            "period": y.period, "operating_income": oi[i], "fcf": fcf[i],
            "ce_with_cash": ce_with[i], "ce_without_cash": ce_without[i],
            "book_value": bv[i], "tangible_book_value": tbv[i], "diluted_shares": fds[i],
            "oi_per_share": safe_div(oi[i], fds[i]), "fcf_per_share": safe_div(fcf[i], fds[i]),
            "bv_per_share": safe_div(bv[i], fds[i]), "tbv_per_share": safe_div(tbv[i], fds[i]),
            "roce_end_with_cash": safe_div(oi[i], ce_with[i]) if ce_with[i] and ce_with[i] > 0 else None,
            "fcfroce_end_with_cash": safe_div(fcf[i], ce_with[i]) if ce_with[i] and ce_with[i] > 0 else None,
        })

    # ---- Ch. 11: seven performance metrics ------------------------------
    roce = four_return_versions(oi, ce_with, ce_without)
    fcfroce = four_return_versions(fcf, ce_with, ce_without)
    m["roce"] = roce
    m["fcfroce"] = fcfroce
    m["roce_worst"] = worst(roce.values())
    m["fcfroce_worst"] = worst(fcfroce.values())
    m["d_oi_fds"], m["d_oi_fds_yearly"] = per_share_growth(oi, fds)
    m["d_fcf_fds"], m["d_fcf_fds_yearly"] = per_share_growth(fcf, fds)
    m["d_bv_fds"], m["d_bv_fds_yearly"] = per_share_growth(bv, fds)
    m["d_tbv_fds"], m["d_tbv_fds_yearly"] = per_share_growth(tbv, fds)

    latest = years[-1]
    tl = snap.total_liabilities if snap.total_liabilities is not None else latest.total_liabilities
    bv_now = snap.book_value if snap.book_value is not None else latest.book_value
    intang_now = snap.intangibles if snap.intangibles is not None else latest.intangibles
    m["liabilities_to_equity"] = liabilities_to_equity(tl, bv_now)

    if all(v is None for v in roce.values()):
        ev_.flags.append("capital employed not positive / missing - ROCE undefined")

    # ROCE / FCFROCE: the book judges by the worst of the four versions.
    ev_.checks.append(Check("ROCE (worst of 4)", m["roce_worst"], f">= {bm.roce_min:.0%}",
                            None if m["roce_worst"] is None else m["roce_worst"] >= bm.roce_min, "11"))
    ev_.checks.append(Check("FCFROCE (worst of 4)", m["fcfroce_worst"], f">= {bm.fcfroce_min:.0%}",
                            None if m["fcfroce_worst"] is None else m["fcfroce_worst"] >= bm.fcfroce_min,
                            "11"))

    # Growth: negative average is disqualifying; under inflation means
    # shrinking in real terms, and an underwhelming growth metric is only
    # acceptable if another growth metric compensates.
    g_oi, g_fcf = m["d_oi_fds"], m["d_fcf_fds"]
    for name, g in (("dOI/FDS", g_oi), ("dFCF/FDS", g_fcf)):
        ev_.checks.append(Check(f"{name} not negative", g, ">= 0%",
                                None if g is None else g >= 0, "11"))
    known = [g for g in (g_oi, g_fcf) if g is not None]
    ev_.checks.append(Check("growth above inflation (dOI/FDS or dFCF/FDS)",
                            max(known) if known else None, f"> {bm.inflation:.0%}",
                            (max(known) > bm.inflation) if known else None, "11"))

    # Liabilities-to-equity: most recent figure only (no normalization).
    le = m["liabilities_to_equity"]
    fds_known = [s for s in fds if s]
    shrinking_shares = len(fds_known) >= 2 and fds_known[-1] < fds_known[0]
    buying_back = shrinking_shares and _v(latest.repurchases) > 0
    returns_great = (m["roce_worst"] is not None and m["roce_worst"] >= bm.roce_min and
                     m["fcfroce_worst"] is not None and m["fcfroce_worst"] >= bm.fcfroce_min)
    if le is None:
        le_pass = None if bv_now is None else False
        if bv_now is not None and bv_now <= 0:
            ev_.flags.append("book value is zero or negative")
    elif le <= bm.liab_to_equity_max:
        le_pass = True
    elif le <= bm.liab_to_equity_exception_max and returns_great and buying_back:
        le_pass = True
        ev_.flags.append(f"liabilities/equity {le:.1f} accepted only because of buybacks with strong "
                         "returns (Ch.11 exception) - verify the debt is cheap and buybacks are below value")
    else:
        le_pass = False
    ev_.checks.append(Check("liabilities/equity", le, f"<= {bm.liab_to_equity_max:g} "
                            f"(<= {bm.liab_to_equity_exception_max:g} with buybacks)", le_pass, "11"))

    # ---- Ch. 14: price metrics -----------------------------------------
    oi_now, fcf_now = oi[-1], fcf[-1]
    mcap = snap.market_cap
    m["market_cap"] = mcap
    if mcap is not None:
        ev_cash_sub = enterprise_value(mcap, snap.preferred, snap.noncontrolling_interest,
                                       snap.debt, snap.cash, subtract_cash=True)
        ev_no_sub = enterprise_value(mcap, snap.preferred, snap.noncontrolling_interest,
                                     snap.debt, snap.cash, subtract_cash=False)
        m["ev_low"], m["ev_high"] = ev_cash_sub, ev_no_sub
        m["mcap_fcf"] = positive_multiple(mcap, fcf_now)
        m["ev_oi_low"] = positive_multiple(ev_cash_sub, oi_now)
        m["ev_oi_high"] = positive_multiple(ev_no_sub, oi_now)
        m["mcap_bv"] = positive_multiple(mcap, bv_now)
        tbv_now = tangible_book_value(bv_now, intang_now) if bv_now is not None else None
        m["mcap_tbv"] = positive_multiple(mcap, tbv_now)

        # Backvaluing: today's price against last year's results (Ch. 14).
        if len(years) >= 2:
            m["mcap_fcf_backvalued"] = positive_multiple(mcap, fcf[-2])
            m["ev_oi_backvalued_high"] = positive_multiple(ev_no_sub, oi[-2])

        # Limit price (in trading currency). Conservative version requires
        # EV/OI <= 7 even with no cash subtracted; the book's Flowserve
        # example matches the cash-subtracted version, reported alongside.
        shares = snap.shares_outstanding
        fx = snap.fx_trading_to_reporting or 1.0
        for key, ev_val in (("limit_price", ev_no_sub), ("limit_price_cash_subtracted", ev_cash_sub)):
            lp = limit_price(shares, fcf_now, oi_now, ev_val - mcap, bm.mcap_fcf_max, bm.ev_oi_max)
            m[key] = None if lp is None else lp / fx
        if m.get("limit_price") is not None and snap.price:
            m["price_to_limit"] = snap.price / m["limit_price"] if m["limit_price"] > 0 else None

    def price_check(name, key, maximum, required=True):
        val = m.get(key)
        ev_.checks.append(Check(name, val, f"<= {maximum:g}",
                                None if mcap is None else (val is not None and val <= maximum),
                                "14" + ("" if required else " (qualifier)")))

    price_check("MCAP/FCF", "mcap_fcf", bm.mcap_fcf_max)
    price_check("EV/OI (no cash subtracted)", "ev_oi_high", bm.ev_oi_max)
    price_check("EV/OI (all cash subtracted)", "ev_oi_low", bm.ev_oi_max)
    price_check("MCAP/BV", "mcap_bv", bm.mcap_bv_max, required=False)
    price_check("MCAP/TBV", "mcap_tbv", bm.mcap_tbv_max, required=False)

    if m.get("mcap_bv") and (m.get("mcap_tbv") is None or m["mcap_tbv"] > 2 * m["mcap_bv"]):
        ev_.flags.append("MCAP/TBV far above MCAP/BV: large goodwill - check whether past "
                         "acquisitions were overpriced (Ch.10, Ch.14)")
    if m.get("ev_oi_high") is not None and m["ev_oi_high"] > bm.ev_oi_sell:
        ev_.flags.append(f"EV/OI above {bm.ev_oi_sell:g}: the book's sell zone if held (Ch.17)")
    if m.get("ev_oi_high") is None and mcap is not None:
        ev_.flags.append("latest operating income not positive")

    # ---- Ch. 13: executive pay (data from Yahoo is incomplete: flag only) --
    if snap.max_exec_pay:
        ni = latest.net_income
        base = worst([fcf_now, ni])
        if base is not None and base > 0 and snap.max_exec_pay > bm.exec_pay_max_share * base:
            ev_.flags.append("top executive pay > 5% of min(FCF, net income) (Ch.13) - verify in proxy")
        if snap.fx_reporting_to_usd and snap.max_exec_pay * snap.fx_reporting_to_usd > bm.exec_pay_max_usd:
            ev_.flags.append("top executive pay > $30M (Ch.13) - verify in proxy")

    # ---- Verdict ---------------------------------------------------------
    past = [c for c in ev_.checks if c.chapter == "11"]
    price_req = [c for c in ev_.checks if c.chapter == "14"]
    qualifiers = [c for c in ev_.checks if c.chapter == "14 (qualifier)"]

    backvalued_ok = False
    if opts.backvalue:
        bv_fcf, bv_evoi = m.get("mcap_fcf_backvalued"), m.get("ev_oi_backvalued_high")
        backvalued_ok = (bv_fcf is not None and bv_fcf <= bm.mcap_fcf_max and
                         bv_evoi is not None and bv_evoi <= bm.ev_oi_max)

    if any(c.passed is False for c in past):
        ev_.verdict = "NOT GOOD"
    elif any(c.passed is None for c in past):
        ev_.verdict = "INSUFFICIENT DATA"
    elif mcap is None:
        ev_.verdict = "GOOD - NO PRICE"
    elif all(c.passed for c in price_req) or backvalued_ok:
        ev_.verdict = "BUY CANDIDATE"
        if backvalued_ok and not all(c.passed for c in price_req):
            ev_.flags.append("inexpensive only when backvalued to the prior year - valid only "
                             "for definitively cyclical industries (Ch.14)")
        if not all(c.passed for c in qualifiers):
            ev_.flags.append("fails MCAP/BV or MCAP/TBV qualifier (<= 3)")
    else:
        ev_.verdict = "WATCHLIST"
    return ev_


def evaluation_to_dict(e: Evaluation) -> dict:
    return asdict(e)
