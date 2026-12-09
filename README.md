# 📈 Mutual Fund Analyser

Compare Indian mutual funds the way a distributor would when advising a client: on return, risk,
consistency and SIP outcomes, against a Nifty 50 benchmark. It uses free daily NAV data from
[mfapi.in](https://www.mfapi.in/) (38,000+ schemes, no API key).

**Live app:** [mf-analyser-research.streamlit.app](https://mf-analyser-research.streamlit.app/)

![Summary tab](docs/screenshots/summary.png)

| Fund deep-dive (1 to 10 years) | Portfolio holdings by sector |
|---|---|
| ![Fund deep-dive](docs/screenshots/fund-deep-dive.png) | ![Holdings](docs/screenshots/holdings.png) |

| Fund facts: managers, costs, exit load | Portfolio overlap between funds |
|---|---|
| ![Fund facts](docs/screenshots/fund-facts.png) | ![Portfolio overlap](docs/screenshots/overlap.png) |

| Nifty 50 stocks: click one to see which funds hold it | Stocks only one fund holds |
|---|---|
| ![Nifty 50 stocks](docs/screenshots/nifty50-stocks.png) | ![Stocks only one fund holds](docs/screenshots/overlap-only-in.png) |

| Top funds in a category | Phone |
|---|---|
| ![Top funds](docs/screenshots/top-funds.png) | <img src="docs/screenshots/phone.png" alt="Phone view" width="260"> |

| Consistency (rolling returns) | SIP backtest |
|---|---|
| ![Consistency](docs/screenshots/consistency.png) | ![SIP backtest](docs/screenshots/sip-backtest.png) |

## Features
The app reads like a broker's research note ("Research Desk" design, dark theme; see [DESIGN.md](DESIGN.md)).
- **Header bar:** pick 1 to 4 funds, **Add fund** searches all schemes (a toggle keeps only Direct plan + Growth option), choose the period, and set the benchmark and risk-free rate.
- **Benchmark:** a Nifty 50 index fund's NAV, used as a proxy for the index. You can change it.
- **Periods:** any whole number of years from 1 to 10, since inception, or custom dates. The Summary's rating,
  key data, rating table, full metrics table and chart all follow it, for every fund at once. The risk-free rate can be edited (default 6.5%).
- **Headline:** one sentence naming the leading fund, e.g. "Flexi cap comparison: HDFC Flexi Cap Fund leads on return and risk-adjusted return".
- **Summary:** a computed rating (OUTPERFORM when CAGR beats the benchmark and alpha is positive, UNDERPERFORM when both are worse, IN-LINE otherwise), key data, three plain-English reasons (return, risk, skill), a rating table and a relative-performance chart. Below it, the full metrics table: best values starred, a hover definition on every metric, CSV download.
- **Spotlight:** highlight one fund across every chart and table.
- **Fund research:** search any of the 38,000+ schemes (or pick one of your compared funds) and look back 1 to 10
  years (a slider). A one-line verdict, the rating and key data for that window, growth of Rs 100 against the
  benchmark, and a year-by-year table: each 12-month return next to the benchmark's, and the CAGR from that year's
  start to today. Then its falls from peak, a Rs 5,000 monthly SIP, how it went through each listed market fall,
  rolling-return consistency, calendar-year returns and fund facts (costs, managers, exit load), with a button to
  add it to the comparison. Below it, the latest **portfolio**:
  fund size, number of holdings, top-10 concentration, the stock / debt / cash split, a sector allocation chart,
  and every sector opened up into its stocks with each one's % of the fund and % of the sector. Debt funds
  are grouped by instrument (commercial paper, T-bills, bonds) instead; futures used as hedges are listed
  apart with negative weights so they don't shrink a stock sector.
  - **Fund facts:** fund house, category, official benchmark, current fund managers and since when, expense
    ratio, exit load, lock-in, minimum SIP and lump sum, portfolio turnover.
- **Overlap:** how much of your funds' money sits in the same stocks: overlap % for every pair (the sum, over
  stocks both hold, of the smaller weight), read as low / moderate / high, the list of shared stocks with
  each fund's weight, and the stocks only one fund holds. It answers "does a second fund add diversification,
  or the same stocks twice?"
- **Nifty 50 stocks:** the 50 index stocks ranked by how many of about 225 actively managed equity funds hold
  them, e.g. "ICICI Bank is in 145 of 225 equity funds, the most of any Nifty 50 stock". Click a stock to see
  how many funds hold it, its average weight, its biggest holder, a split by category (most large caps hold
  it, few small caps do) and every fund that holds it, with your compared funds marked.
  - **Bought and sold:** what funds did in each Nifty 50 stock between their last two monthly portfolios: net
    rupees bought or sold, how many funds bought, sold, started or exited, and which ones, plus net buying by
    sector. A portfolio gives values, not share counts, so buying = value now − value last month × the stock's
    price change (NSE closing prices, adjusted for splits and bonus issues; e.g. Tech Mahindra's 1:1 bonus on
    30 Nov 2026 would otherwise look like every holder doubled its stake).
- **Client fit:** for a client meeting. Enter the client's risk appetite, goal and time horizon; the app follows an
  advisor's steps:
  1. Caps the risk where the horizon is short or the goal has a fixed date.
  2. Sets a growth / stability (equity / debt) split.
  3. Maps each part to fund categories (e.g. flexi, mid and small cap for long horizons; balanced advantage or
     short-duration debt for short ones; ELSS for tax saving; liquid funds for an emergency fund).
  4. Shortlists the best funds in each category by a fit score: percentile ranks on CAGR, Sharpe and worst fall,
     weighted for the client's risk level.
  5. Splits the client's monthly SIP and/or lump sum across the top pick of each category, in rupees (rounded to
     Rs 100, always adding up to the total). It flags amounts under common scheme minimums and suggests an STP
     for a large lump sum going into equity.

  Every rule is a small table in `src/advisor.py`, so each recommendation can be explained.
- **Top funds:** the top 5 funds of a category (equity: flexi, large, large & mid, mid, small cap, ELSS; hybrid and
  debt: balanced advantage, corporate bond, short duration, liquid) over 3, 5 and 10 years, ranked by CAGR with Sharpe and worst fall. Add any of them to the comparison in one click.
- **Risk:** drawdown chart and rolling 1-year volatility.
- **Crash replay:** pick a past market fall (COVID 2020, the 2022 rate hikes, election result day 2024, the
  2024–25 correction, IL&FS 2018, the 2015–16 sell-off), the benchmark's worst fall in your period, or your own
  dates. For each fund: how far it fell from the market's high, its share of the benchmark's fall (downside
  capture), and when it was back at its starting level, with a chart of Rs 100 invested at the high.
- **Consistency:** 1Y / 3Y / 5Y rolling CAGR, with worst / median / best, % of windows positive and % that beat the benchmark.
- **Calendar years:** each year's return vs the benchmark.
- **SIP backtest:** monthly amount, start date, SIP day and yearly step-up. Shows invested, value, profit and XIRR.
- **Glossary:** plain-English definitions with examples.
- Works on a phone (390px wide).

**Top funds caveats:** categories are matched by scheme name (the free data has no clean category field);
index funds, ETFs, fund-of-funds and international funds are excluded; funds that closed or merged are not
in the data, so the lists flatter each category (survivorship bias).

## Metrics explained
| Metric | Formula | What it tells a client |
|---|---|---|
| Absolute return | end NAV / start NAV − 1 | Total gain, ignoring time |
| CAGR | (end / start)^(365 / days) − 1 | Steady yearly growth rate (shown only for periods of 1 year or more) |
| Volatility | std(daily returns) × √252 | How bumpy the ride is |
| Sharpe ratio | (CAGR − rf) / volatility | Return earned per unit of total risk |
| Sortino ratio | (CAGR − rf) / downside deviation | Return earned per unit of *downside* risk |
| Max drawdown | worst fall from a peak to a later low | The worst loss an investor would have sat through, with peak, trough and recovery dates |
| Beta | cov(fund, bench) / var(bench), daily returns on common dates | Sensitivity to market moves |
| Jensen's alpha | CAGR − [rf + β × (bench CAGR − rf)] | Return beyond what the market risk taken explains |
| Rolling CAGR | CAGR for every N-year window | Consistency, independent of today's date |
| XIRR | rate where NPV of dated cash flows = 0 (bisection) | True annual return of a SIP |

**Assumptions:** NAV-based (expense ratio already deducted); no stamp duty, exit load or tax.
The benchmark is an index fund, so it trails the real index by its expense ratio and tracking error.

## Project structure
```
app.py               Streamlit layout only
src/data.py          API calls, cleaning, caching (scheme list 24h, NAVs 6h), search, categories, parallel fetch
src/metrics.py       returns, CAGR, volatility, Sharpe, Sortino, drawdown, beta, alpha, rolling, calendar,
                     rating, category leaderboard
src/sip.py           SIP backtest + XIRR (bisection)
src/advisor.py       Client fit: risk caps, allocation, categories, fit score
src/groww.py         fund pages from Groww: find the fund, fetch (cached 3h), fund facts
src/holdings.py      portfolio holdings: parse, group by sector / instrument, portfolio overlap
src/stocks.py        Nifty 50 stocks: which funds hold each one (builds and reads the monthly snapshot)
src/moves.py         Bought and sold: month-by-month portfolio history, NSE prices, split/bonus adjustment
src/crashes.py       Crash replay: the listed market falls, each fund's fall and recovery
data/                the Nifty 50 holdings snapshot: nifty50.csv, equity_funds.csv, nifty50_holdings.csv;
                     history: history_funds.csv, history_holdings.csv, nifty50_prices.csv (last 13 months)
src/charts.py        Plotly figure builders (dark theme)
src/ui.py            page CSS, research-note blocks (headline, rating, thesis), HTML tables, formatting
src/content.py       tooltips, glossary, footer text
tests/               293 pytest tests (known answers: CAGR, drawdown, XIRR, SIP; every client-fit profile;
                     holdings, overlap, fund facts, the Nifty 50 snapshot, buying and selling, split and bonus
                     detection, crash replay; sample data, no network)
.streamlit/          theme (colours, fonts)
DESIGN.md            design system: colours, type, layout, rules
```

**Data:** `https://api.mfapi.in/mf` (every scheme's code and name) and `https://api.mfapi.in/mf/{code}`
(one fund's full daily NAV history). mfapi.in republishes AMFI's daily NAVs.

**Holdings and fund facts:** mfapi.in has no portfolio or cost data, so the app reads what Groww shows on its
public fund pages, through the unofficial JSON endpoints its website uses (search by fund name, matched back by
AMFI code). Holdings come from the fund house's SEBI-mandated monthly portfolio disclosure, so they are about a
month old. The feed is undocumented and can change or be blocked; if it fails, the rest of the app keeps
working and the tab says so. The AMC's monthly portfolio file and factsheet are the official record.

**Nifty 50 stocks:** reading every equity fund's portfolio takes about 500 requests, too slow to do while someone
waits, so it is a monthly snapshot saved in `data/`. `python -m src.stocks` rebuilds it (about a minute): it
downloads NSE's Nifty 50 list, the portfolio of every fund in the six equity categories, and matches each stock
to the funds' holdings by NSE symbol and ISIN (renamed companies keep old ids, e.g. Eternal is still listed as
Zomato). Funds whose latest portfolio is months old (closed or merged) are left out. Run it after funds publish
their month-end portfolios, around the 10th of each month, and commit the CSV files in `data/`.

**Bought and sold:** each run also files every fund's portfolio under its month in the history files and adds
NSE's closing prices for each month-end, from NSE's free daily price files (the "bhavcopy" archive). It reads
every trading day in between, because a split or bonus issue shows up as the price dropping to about 1/2, 1/5
or 1/10 of the previous close on one day; that is adjusted for, so it isn't mistaken for a crash or for funds
doubling their stakes. The view needs two months of portfolios for the same funds, so it fills in after the
first refresh once a new month's portfolios are out.

## Run locally
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt   # app packages + pytest (the deployed app uses requirements.txt)
python -m pytest           # run the tests
python -m src.stocks       # refresh the Nifty 50 holdings snapshot and history (monthly)
streamlit run app.py       # opens http://localhost:8501
```

## Deploy (Streamlit Community Cloud, free)
1. Push this folder to a public GitHub repo.
2. Go to [share.streamlit.io](https://share.streamlit.io), sign in with GitHub, and click **Create app**.
3. Pick the repo, branch `main`, main file `app.py`. Under **Advanced settings**, choose Python 3.11.
4. Click **Deploy**. To update the app later, `git push` to `main`; it redeploys automatically.

---
Past performance does not guarantee future returns. Educational project, not investment advice. Data: mfapi.in.
