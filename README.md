# Good Stocks Cheap – quantitative screener

Screens companies from many markets using **only the quantitative methods** in
Kenneth Jeffrey Marshall, *Good Stocks Cheap* (2017). The book's qualitative steps,
covered in Ch. 5, 12 and most of 13, cannot be automated. They are left to you.

## Setup

```bash
sudo apt install python3-pip python3-venv      # this machine's Python has no pip yet
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### Or with Docker

```bash
docker compose build
docker compose run --rm screener --market sp500 ftse100 dax     # same arguments as screen.py
docker compose run --rm screener --detail KO
docker compose run --rm --entrypoint python screener -m unittest discover -s tests
```

The `results/` and `cache/` folders are mounted into the container, so output and
downloads stay on your machine between runs. The container runs as UID/GID 1000.
If `id -u` gives a different number, put `UID=...` and `GID=...` in a `.env` file.
On WSL, turn on WSL integration for this distro in Docker Desktop
(Settings → Resources → WSL integration).

## Usage

```bash
.venv/bin/python screen.py --list-markets                      # available index universes and groups
.venv/bin/python screen.py --market eu korea australia canada  # ~1,040 stocks from index lists
.venv/bin/python screen.py --region eu korea --min-mcap 5e8    # Yahoo screener: whole countries
.venv/bin/python screen.py --market sp500 ftse100 dax omxs30   # whole indices
.venv/bin/python screen.py --region se fi --min-mcap 2e8       # Yahoo screener by country
.venv/bin/python screen.py --tickers KO SAP.DE NOVO-B.CO       # specific stocks
.venv/bin/python screen.py --detail KO                         # year-by-year breakdown
.venv/bin/python -m unittest discover -s tests                 # check formulas vs the book
```

**Market groups.** `--market` accepts these shortcuts:
- `eu`: EURO STOXX 50, DAX, MDAX, CAC 40, CAC Next 20, AEX, AMX, IBEX 35, FTSE MIB,
  PSI, ISEQ 20, BUX and OMX Stockholm/Helsinki/Copenhagen (402 unique stocks)
- `korea`: KOSPI 200
- `australia`: ASX 200
- `canada`: TSX Composite

`--region` takes the same group names. With `--region`, `eu` expands to the 20 EU
countries that Yahoo's screener covers. The country screener also reaches markets
that have no index list here, such as Korea's KOSDAQ, the Baltics (`lv ee lt`),
Poland and Austria. `--limit` applies per country.

The console shows the BUY CANDIDATES and the WATCHLIST. Every metric for every
stock goes to `results/screen_YYYYMMDD.csv`. If any stock is a BUY CANDIDATE, its
ticker is also written to `results/qualified_YYYYMMDD.txt`, one per line. Change
the path with `--tickers-out`. Feed the file back in with `--tickers-file` to
re-check just those stocks later. Downloads are cached in `cache/` for
7 days (`--refresh` forces a new download). Every benchmark can be overridden, for
example `--roce-min 0.12` or `--ev-oi-max 8`. The book allows "slight, constructive
benchmark bending" (Ch. 14), but bend them deliberately.

| Verdict | Meaning |
|---|---|
| BUY CANDIDATE | Passes every Ch. 11 performance check **and** the Ch. 14 price checks |
| WATCHLIST | Good business that isn't inexpensive yet. Wait for the *limit price* |
| NOT GOOD | Fails at least one Ch. 11 performance benchmark |
| INSUFFICIENT DATA | Required numbers are missing (fewer than 3 years, no operating income, …) |

## The model, as implemented

**Key numbers (Ch. 7–10), per fiscal year**
- **Capital employed** = total assets − cash − non-interest-bearing current liabilities
  (payables, accrued expenses, deferred income, taxes payable). There are two versions:
  all cash subtracted and no cash subtracted. Goodwill is left in by default
  ("I often leave it in"); use `--subtract-goodwill` to remove it.
- **Operating income**, as reported.
- **Levered free cash flow** = cash flow from operations − *all* capex. The book
  treats all capex as maintenance capex when the split is unknown.
- **Book value** = shareholders' equity excluding noncontrolling interest.
  **Tangible book value** = book value − goodwill − other intangibles.
- **Fully diluted shares** = weighted-average diluted shares.

**Is it good? (Ch. 11)**
| Metric | Rule |
|---|---|
| ROCE = OI / capital employed | worst of 4 versions (start/end of year × with/without cash), multi-year Σ/Σ ≥ **15%** |
| FCFROCE = FCF / capital employed | worst of 4 versions ≥ **8%** |
| ΔOI/FDS, ΔFCF/FDS (geometric mean) | neither negative; at least one > **3%** inflation |
| ΔBV/FDS, ΔTBV/FDS | reported for information only ("of limited use by itself") |
| Liabilities / equity (latest) | ≤ **2**; up to **7** only with strong returns and shrinking share count (buybacks) |

**Is it inexpensive? (Ch. 14)**
| Metric | Rule |
|---|---|
| MCAP / FCF | ≤ **8** |
| EV / OI, where EV = MCAP + preferred + NCI + debt (− cash) | ≤ **7** with **both** EV versions ("Don't buy before both versions put the company squarely in the bargain bin") |
| MCAP / BV, MCAP / TBV | ≤ **3**. These are qualifiers: a failure is flagged, not disqualifying |
| Limit price | highest price at which MCAP/FCF ≤ 8 and EV/OI ≤ 7 |
| Backvaluing | current price against last year's FCF/OI. Used only for tickers you mark `--cyclical` |

**Flags.** These are listed beside each stock but do not change the verdict:
- MCAP/TBV far above MCAP/BV (check for past acquisitions bought too dear, Ch. 10/14)
- EV/OI > 25 (the Ch. 17 sell signal)
- Top executive pay > $30M or > 5% of min(FCF, net income) (Ch. 13). Yahoo's pay
  data is incomplete, so check this against the proxy statement.

## Where the data forces approximations

- **History length.** Yahoo usually provides 4 fiscal years; the book's example uses 5.
  Start-of-year versions therefore average 3 years. At least 3 years are required.
- **Leases.** Since IFRS 16 / ASC 842 (2019), leases already sit on balance sheets,
  so capital employed includes them automatically. That replaces the book's manual
  capitalization; `present_value()` in `metrics.py` still implements it.
  Operating income is not adjusted by default, which is the conservative choice.
  `--lease-adjust` adds back interest on lease liabilities (the net effect of the
  book's Ch. 8 adjustment), estimating the cost of debt as interest expense ÷ debt.
- **Cash.** Only "cash and cash equivalents" counts as cash. Short-term investments
  do not ("When in doubt, assume that they aren't").
- **IFRS interest** reported under financing is not moved into operations (Ch. 9).
- **Market cap** = price × shares outstanding, converted into the reporting currency.
  GBp, ZAc and ILA quotes are handled.
- **Geometric mean.** This uses the book's add-100% procedure. Its printed GEOMEAN
  examples apply the function to the raw percentages; the add-100% method gives true
  compound growth.

## Files

- `metrics.py`: every formula and benchmark from the book. Pure Python, unit-tested
  against the Gap and Flowserve case studies.
- `data.py`: Yahoo Finance download, caching, FX, and mapping line items to the key numbers.
- `universe.py`: tickers from Wikipedia index lists, the Yahoo screener, or a file.
- `screen.py`: the command-line entry point.
- `Dockerfile`, `docker-compose.yml`, `.dockerignore`: container setup.

This is a screening tool, not investment advice. A BUY CANDIDATE has only passed
the numbers.

## Supabase upload and web dashboard

- `upload.py` loads the newest `results/screen_*.csv` into `public.stock_screen`,
  replacing its contents in one transaction. Put a Supabase **Session pooler**
  connection string in `con_string_supabase.txt` (git-ignored), then run
  `docker compose run --rm upload`. `scripts/run.sh daily|weekly` screens and uploads;
  see `SETUP.md` for running it on a schedule on another machine.
- `web/` is a Next.js dashboard for Vercel (set the project's Root Directory to `web`).
  Sign-in is by magic link for existing Supabase users only. Access rules are in
  `supabase/dashboard_access.sql`: only signed-in users with
  `app_metadata.dashboard = true` can read the table; the public key reads nothing.
