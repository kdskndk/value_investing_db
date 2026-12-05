"""Build the list of tickers (Yahoo Finance symbols) to screen.

Sources:
  * index constituents scraped from Wikipedia (--market)
  * Yahoo Finance equity screener by country/region (--region)
  * your own list (--tickers / --tickers-file)

The book (Ch. 19) lists screeners and small caps among idea sources; which
universe to feed the model is up to you.
"""
from __future__ import annotations

import io
import re
import sys
from dataclasses import dataclass

WIKI = "https://en.wikipedia.org/wiki/"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; value-screener/1.0)"}

# Yahoo exchange suffixes we recognise as "already complete".
KNOWN_SUFFIXES = (".DE", ".F", ".PA", ".ST", ".L", ".AS", ".MC", ".MI", ".SW", ".HE", ".CO",
                  ".OL", ".TO", ".V", ".T", ".HK", ".AX", ".NS", ".BO", ".BR", ".LS", ".VI",
                  ".IR", ".WA", ".RG", ".TL", ".VS", ".KS", ".KQ", ".SI", ".SA", ".MX", ".JO", ".NZ",
                  ".IC", ".BD", ".PR", ".AT")


@dataclass
class Market:
    label: str
    page: str
    columns: tuple = ("Ticker", "Symbol")
    suffix: str = ""
    dot: str = "-"            # replacement for '.' inside a local ticker (BT.A -> BT-A)
    pad: int = 0              # zero-pad numeric codes (Hong Kong: 5 -> 0005)
    text_pattern: str = ""    # regex for pages that list codes in text, not tables
    static: tuple = ()        # fixed Yahoo symbols, for indices Wikipedia does not list


MARKETS: dict[str, Market] = {
    # North America
    "sp500": Market("S&P 500 (US)", "List_of_S%26P_500_companies", ("Symbol",)),
    "nasdaq100": Market("Nasdaq-100 (US)", "Nasdaq-100", ("Ticker", "Symbol")),
    "dow30": Market("Dow Jones Industrial Average (US)", "Dow_Jones_Industrial_Average", ("Symbol",)),
    "sp400": Market("S&P MidCap 400 (US)", "List_of_S%26P_400_companies", ("Symbol", "Ticker")),
    "sp600": Market("S&P SmallCap 600 (US)", "List_of_S%26P_600_companies", ("Symbol", "Ticker")),
    "tsx60": Market("S&P/TSX 60 (Canada)", "S%26P/TSX_60", ("Symbol", "Ticker"), ".TO"),
    "tsx": Market("S&P/TSX Composite (Canada, ~220)", "S%26P/TSX_Composite_Index", ("Ticker", "Symbol"), ".TO"),
    # Europe
    "ftse100": Market("FTSE 100 (UK)", "FTSE_100_Index", ("Ticker", "EPIC"), ".L"),
    "ftse250": Market("FTSE 250 (UK)", "FTSE_250_Index", ("Ticker", "EPIC"), ".L"),
    "dax": Market("DAX (Germany)", "DAX", ("Ticker",), ".DE"),
    "mdax": Market("MDAX (Germany)", "MDAX", ("Symbol", "Ticker"), ".DE"),
    "cac40": Market("CAC 40 (France)", "CAC_40", ("Ticker",), ".PA"),
    "aex": Market("AEX (Netherlands)", "AEX_index", ("Ticker symbol", "Ticker"), ".AS"),
    "ibex35": Market("IBEX 35 (Spain)", "IBEX_35", ("Ticker",), ".MC"),
    "ftsemib": Market("FTSE MIB (Italy)", "FTSE_MIB", ("Ticker",), ".MI"),
    "smi": Market("SMI (Switzerland)", "Swiss_Market_Index", ("Ticker", "Symbol"), ".SW"),
    "omxs30": Market("OMX Stockholm 30 (Sweden)", "OMX_Stockholm_30", ("Ticker", "Symbol"), ".ST"),
    "omxh25": Market("OMX Helsinki 25 (Finland)", "OMX_Helsinki_25", ("Ticker", "Symbol"), ".HE"),
    "omxc25": Market("OMX Copenhagen 25 (Denmark)", "OMX_Copenhagen_25", ("Ticker", "Symbol"), ".CO"),
    "obx": Market("OBX (Norway)", "OBX_Index", ("Ticker", "Symbol"), ".OL"),
    "eurostoxx50": Market("EURO STOXX 50 (Eurozone)", "EURO_STOXX_50", ("Ticker",), ""),
    "cacnext20": Market("CAC Next 20 (France)", "CAC_Next_20", ("Ticker symbol", "Ticker"), ".PA"),
    "amx": Market("AMX midcaps (Netherlands)", "AMX_index", ("Ticker symbol", "Ticker"), ".AS"),
    "psi": Market("PSI (Portugal)", "PSI-20", ("Ticker",), ".LS"),
    "iseq20": Market("ISEQ 20 (Ireland)", "ISEQ_20", ("MNEM code", "Ticker"), ".IR"),
    "bux": Market("BUX (Hungary)", "BUX", ("Ticker",), ".BD"),
    # Asia-Pacific
    "nikkei225": Market("Nikkei 225 (Japan)", "Nikkei_225", (), ".T",
                        text_pattern=r"(?:TYO|TSE)\s*:\s*([0-9][0-9A-Z]{3})\b"),
    "hsi": Market("Hang Seng (Hong Kong)", "Hang_Seng_Index", ("Ticker", "Stock code", "Code"), ".HK",
                  pad=4, text_pattern=r"SEHK\s*:\s*(\d{1,5})\b"),
    "asx20": Market("S&P/ASX 20 (Australia)", "S%26P/ASX_20", ("Symbol", "Code", "Ticker"), ".AX"),
    "asx50": Market("S&P/ASX 50 (Australia)", "S%26P/ASX_50", ("Code", "Symbol", "Ticker"), ".AX"),
    "asx200": Market("S&P/ASX 200 (Australia)", "S%26P/ASX_200", ("Code", "Symbol", "Ticker"), ".AX"),
    "kospi200": Market("KOSPI 200 (South Korea)", "KOSPI_200", ("Symbol", "Code", "Ticker"), ".KS", pad=6),
    "nifty50": Market("NIFTY 50 (India)", "NIFTY_50", ("Symbol",), ".NS"),
    # Latin America. Wikipedia has no IPC member list, and Yahoo's Mexico screener
    # returns mostly US/European shares traded on the BMV's international market
    # (ADBE.MX), so this is a fixed list of IPC members, checked on Yahoo 2026-12-05.
    "ipc": Market("S&P/BMV IPC (Mexico)", "", static=(
        "AC.MX", "ALPEKA.MX", "ALSEA.MX", "AMXB.MX", "ASURB.MX", "BBAJIOO.MX", "BIMBOA.MX",
        "BOLSAA.MX", "CEMEXCPO.MX", "CHDRAUIB.MX", "CUERVO.MX", "FEMSAUBD.MX", "FIBRAMQ12.MX",
        "FUNO11.MX", "GAPB.MX", "GCARSOA1.MX", "GCC.MX", "GENTERA.MX", "GFINBURO.MX",
        "GFNORTEO.MX", "GMEXICOB.MX", "GRUMAB.MX", "KIMBERA.MX", "KOFUBL.MX", "LABB.MX",
        "LACOMERUBC.MX", "LIVEPOLC-1.MX", "MEGACPO.MX", "OMAB.MX", "ORBIA.MX", "PE&OLES.MX",
        "PINFRA.MX", "Q.MX", "RA.MX", "TLEVISACPO.MX", "VESTA.MX", "WALMEX.MX")),
}

# Shortcuts usable with --market. Duplicates (e.g. a stock in both the DAX
# and the EURO STOXX 50) are removed automatically.
MARKET_GROUPS: dict[str, list[str]] = {
    "eu": ["eurostoxx50", "dax", "mdax", "cac40", "cacnext20", "aex", "amx", "ibex35", "ftsemib",
           "psi", "iseq20", "bux", "omxs30", "omxh25", "omxc25"],
    "korea": ["kospi200"],
    "australia": ["asx200"],
    "canada": ["tsx"],
}

# Shortcuts usable with --region (Yahoo screener country codes). "eu" lists the
# EU member states Yahoo's screener supports.
REGION_GROUPS: dict[str, list[str]] = {
    "eu": ["at", "be", "cz", "de", "dk", "ee", "es", "fi", "fr", "gr", "hu", "ie", "it", "lt",
           "lv", "nl", "pl", "pt", "ro", "se"],
    "korea": ["kr"],
    "australia": ["au"],
    "canada": ["ca"],
}


def expand(keys: list[str], groups: dict[str, list[str]]) -> list[str]:
    out: list[str] = []
    for k in keys:
        out.extend(groups.get(k.lower(), [k.lower()]))
    return list(dict.fromkeys(out))


_VALID = re.compile(r"^[A-Z0-9][A-Z0-9.\-&]{0,14}$")


def normalize(raw: str, m: Market) -> str | None:
    s = re.sub(r"\[.*?\]", "", str(raw)).strip().upper()
    if not s or s in ("NAN", "NONE"):
        return None
    if ":" in s:                          # "NYSE: X", "SEHK: 5"
        s = s.split(":")[-1].strip()
    if any(s.endswith(suf) for suf in KNOWN_SUFFIXES):
        return s if _VALID.match(s) else None
    s = s.replace(".", m.dot).replace("/", m.dot)
    s = re.sub(r"\s+", "-", s)
    if m.pad and s.isdigit():
        s = s.zfill(m.pad)
    s = s + m.suffix
    return s if _VALID.match(s) else None


def _fetch_html(url: str) -> str:
    import requests
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r.text


def _flat(col) -> str:
    if isinstance(col, tuple):
        return " ".join(str(c) for c in col if not str(c).startswith("Unnamed"))
    return str(col)


def market_tickers(key: str) -> list[str]:
    m = MARKETS[key]
    if m.static:
        return list(m.static)
    import pandas as pd
    html = _fetch_html(WIKI + m.page)
    found: list[str] = []
    if m.columns:
        try:
            tables = pd.read_html(io.StringIO(html))
        except ValueError:
            tables = []
        best: list[str] = []
        for t in tables:
            cols = {_flat(c).strip().lower(): c for c in t.columns}
            for want in m.columns:
                hit = next((orig for name, orig in cols.items()
                            if name == want.lower() or name.startswith(want.lower())), None)
                if hit is not None:
                    vals = [normalize(v, m) for v in t[hit].tolist()]
                    vals = [v for v in vals if v]
                    if len(vals) > len(best):
                        best = vals
                    break
        found = best
    if not found and m.text_pattern:
        text = re.sub(r"<[^>]+>", " ", html)
        found = [normalize(c, m) for c in re.findall(m.text_pattern, text)]
        found = [f for f in found if f]
    if not found:
        raise RuntimeError(f"could not find a ticker list on {WIKI + m.page}; "
                           "use --tickers-file instead")
    return list(dict.fromkeys(found))


# Depositary receipts: local listings that stand for (a fraction of) a foreign share.
# Yahoo reports the parent's market cap and share count for them, so per-share
# metrics come out wrong (MSFT01.BK looked absurdly cheap), and they crowd real
# local companies out of the country screener. Brazil: BDRs end in 31-35 or 39
# (ordinary shares end in 3-6 or 11). Thailand: DRs end in two digits (AAPL19.BK).
RECEIPT_PATTERNS = [re.compile(r"^[A-Z0-9]{4}(3[1-5]|39)\.SA$"), re.compile(r"^[A-Z0-9]+\d{2}\.BK$")]


def is_receipt(symbol: str) -> bool:
    return any(p.match(symbol.upper()) for p in RECEIPT_PATTERNS)


def region_tickers(region: str, min_market_cap: float, limit: int) -> list[str]:
    """Yahoo Finance equity screener: largest companies of a country/region.

    Depositary receipts are skipped, and paging continues until `limit` local
    companies are found or the screener runs out.
    """
    import yfinance as yf
    try:
        from yfinance import EquityQuery
    except ImportError as exc:
        raise RuntimeError("this yfinance version has no screener; upgrade yfinance") from exc
    query = EquityQuery("and", [EquityQuery("eq", ["region", region.lower()]),
                                EquityQuery("gte", ["intradaymarketcap", min_market_cap])])
    out: list[str] = []
    offset = 0
    for _ in range(20):                       # at most 20 pages of 250
        resp = yf.screen(query, offset=offset, size=250, sortField="intradaymarketcap", sortAsc=False)
        quotes = (resp or {}).get("quotes", [])
        if not quotes:
            break
        for q in quotes:
            sym = q.get("symbol")
            if sym and not is_receipt(sym) and sym not in out:
                out.append(sym)
        offset += len(quotes)
        if len(out) >= limit or len(quotes) < 250:
            break
    return out[:limit]


def file_tickers(path: str) -> list[str]:
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.split("#")[0].strip()
            out.extend(t.strip().upper() for t in re.split(r"[,\s]+", line) if t.strip())
    return out


def list_markets() -> None:
    print("Index lists (--market):")
    for k, m in MARKETS.items():
        print(f"  {k:<12} {m.label}")
    print("\nGroups (--market):")
    for k, v in MARKET_GROUPS.items():
        print(f"  {k:<12} {' '.join(v)}")
    print("\nGroups (--region, Yahoo screener by country):")
    for k, v in REGION_GROUPS.items():
        print(f"  {k:<12} {' '.join(v)}")
    print("  (or any single country code, e.g. --region lv ee lt)")


if __name__ == "__main__":
    for key in sys.argv[1:] or ["sp500"]:
        t = market_tickers(key)
        print(key, len(t), t[:10])
