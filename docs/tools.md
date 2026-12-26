# market-mcp tool list

This is the tool list home_agents is wired against. It was taken from a real run, not from the
OpenBB documentation:

- Image `market-mcp:0.1.0` (python 3.11.18, openbb-mcp-server 2.0.1, openbb-core 2.0.1,
  openbb-cboe 2.0.0, openbb-fred 2.0.0, openbb-sec 2.0.0, fastmcp 4.2.11), run with the image's
  default command: `--allowed-categories cboe,fred,sec --tool-discovery false`.
- Listed with `scripts/list-tools.py` through the official MCP Python SDK 1.30 client (the stack
  ADK's `McpToolset` uses), streamable HTTP, Bearer server auth. The server reported
  `OpenBB MCP` version 4.2.11 (the FastMCP version), protocol `2025-11-25`, **111 tools**.
- The same 111 names came back from a plain `openbb-mcp` run in a local venv with no category
  restriction: in 2.0 each data extension ships its own router, so the categories are exactly the
  extension names `cboe`, `fred` and `sec`. `--allowed-categories` keeps any extension added
  later out until it is named there.
- Date of the run: 2026-12-25 (a market holiday; the latest daily bar was 2026-12-24).

Regenerate after any version change: run the image, then
`python scripts/list-tools.py` (summary) and `python scripts/list-tools.py --json` (full input
schemas), and update this file.

## Conventions the schemas share

- Every data tool has a `provider` argument whose only value is the category's provider
  (`"const": "cboe" | "fred" | "sec"`, default set). Callers can omit it.
- `symbol` accepts several comma-separated values where the description says "Multiple comma
  separated items allowed" (`cboe_index_historical`, `cboe_equity_historical`,
  `fred_economy_fred_series`, ...). **One unknown symbol empties the whole call**: Cboe returned an
  empty text result, not an error, for `SPX,NDX` (see NDX below). Request only verified symbols,
  or one symbol per call when a miss must not hide the rest.
- Successful calls return structured content `{"id", "results": [rows], "provider", "warnings",
  ...}`. Failures are MCP tool errors (`isError: true`) with text
  `Error calling tool '<name>': <reason>`.
- Dates are `YYYY-MM-DD`. Cboe daily history does not include the current session.

## Daily market snapshot mapping

Verified = called against the running server during the run above. FRED could not be verified:
no FRED key was available (see "Verification calls").

| Snapshot field | Tool | Arguments | Provider | Status |
|---|---|---|---|---|
| S&P 500 | `cboe_index_historical` | `symbol=SPX` | cboe | verified (close 7430.93 on 2026-12-24; open/high/low are null for SPX) |
| Nasdaq 100 | `fred_economy_fred_series` | `symbol=NASDAQ100` | fred | **not verified** (no key). Cboe has no NDX history: `cboe_index_historical symbol=NDX` returned an empty result |
| Dow | `cboe_index_historical` | `symbol=DJX` | cboe | verified (DJX = DJIA / 100: 505.39 on 2026-12-24). Alternative: FRED `DJIA` (not verified) |
| Russell 2000 | `cboe_index_historical` | `symbol=RUT` | cboe | verified (2701.40 on 2026-12-24) |
| VIX | `cboe_index_historical` | `symbol=VIX` | cboe | verified (OHLC; close 14.82 on 2026-12-24) |
| VIX term structure (spot indices) | `cboe_index_historical` | `symbol=VIX1D,VIX9D,VIX,VIX3M,VIX6M,VIX1Y` | cboe | verified: each symbol alone, and `SPX,DJX,RUT,VIX,VIX9D,VIX3M,VIX6M,VIX1Y` in one call (16 rows for two days) |
| VIX term structure (VX futures) | `cboe_futures_settlement_prices` | none (optional `date`); keep rows with `product == "VX"` | cboe | verified (rows: `symbol`, `expiration`, `price`, `settlement_date`; weeklies and monthlies) |
| VIX term structure (VX futures, preferred upstream) | `cboe_futures_curve` | `symbol=VX_EOD` or `VX_AM` | cboe | **fails**: HTTP 403 from `cdn-api.cboe.com` (see below) |
| 3-month Treasury | `fred_economy_fred_series` | `symbol=DGS3MO` | fred | not verified (no key) |
| 2-year Treasury | `fred_economy_fred_series` | `symbol=DGS2` | fred | not verified |
| 10-year Treasury | `fred_economy_fred_series` | `symbol=DGS10` | fred | not verified |
| 30-year Treasury | `fred_economy_fred_series` | `symbol=DGS30` | fred | not verified |
| Fed funds | `fred_economy_fred_series` | `symbol=DFF` (daily) or `FEDFUNDS` (monthly) | fred | not verified. `fred_fixedincome_rate_effr` is a dedicated alternative |
| 10y-2y spread | `fred_economy_fred_series` | `symbol=T10Y2Y` | fred | not verified |
| CPI | `fred_economy_fred_series` | `symbol=CPIAUCSL` | fred | not verified |
| Unemployment rate | `fred_economy_fred_series` | `symbol=UNRATE` | fred | not verified |

All FRED fields can be one call:
`fred_economy_fred_series symbol=DGS3MO,DGS2,DGS10,DGS30,DFF,T10Y2Y,CPIAUCSL,UNRATE` (with a
`start_date` to bound the rows; `limit` defaults to 100000). Without a key it answered the
"Missing credential" error below; how the multi-series result is shaped has not been seen yet.
Check it, and NASDAQ100, as soon as a key is configured.

### Cboe endpoints that answered 403

From this network, every OpenBB Cboe call that goes to `cdn-api.cboe.com/api/global/delayed_quotes/...`
failed with `403, message='Attempt to decode JSON with unexpected mimetype: text/html; charset=utf-8'`:
`cboe_equity_historical` (AAPL, SPY, QQQ), `cboe_equity_quote`, `cboe_index_snapshots`,
`cboe_futures_curve` (both symbols) and `cboe_index_historical` with `interval=1m`. Daily index
history (`cdn.cboe.com/api/global/us_indices/daily_prices`), the index directory and futures
settlement prices worked. Whether the cluster's egress gets the same 403 is not known yet: test
`cboe_equity_historical symbol=AAPL` from the pod before wiring any of these tools.

## Verification calls

| Call | Result |
|---|---|
| `cboe_index_historical {"symbol": "SPX,VIX", "start_date": "2026-12-15"}` | ok, 16 rows |
| `cboe_index_historical {"symbol": "VIX", "start_date": "2026-12-22"}` (in the container) | ok |
| `cboe_equity_historical {"symbol": "AAPL", "start_date": "2026-12-22"}` | error: 403 from `cdn-api.cboe.com/.../charts/historical/AAPL.json` |
| `sec_company_filings {"symbol": "AAPL", "form_type": "10-K", "limit": 1}` | ok: 10-K filed 2026-11-03, accession 0000320193-26-000026 (sent with OpenBB's placeholder User-Agent, before `SEC_USER_AGENT` existed) |
| `cboe_futures_settlement_prices {}` | ok, 57 rows (VX and other products) |
| `fred_economy_fred_series {"symbol": "DGS10"}`, no key | error: `HTTP error 400: Bad Request - {"detail": "Missing credential 'fred_api_key'. Check https://fred.stlouisfed.org to get it. Refer to the documentation for setting provider credentials at https://docs.openbb.co/odp/python/settings/user_settings/api_keys."}` |
| same, with `FRED_API_KEY` set to an obviously fake placeholder | error from FRED (HTTP 502 HTML for the bad key); the key in the echoed URL is `api_key=********`, so the env var is read and redacted |
| `install_skill` (bundled skills disabled by the image) | error: `Target provider 'bundled' not found or not loaded`, nothing written |
| any request without, or with a wrong, `Authorization` header | HTTP 401 |

### SEC User-Agent

Every `sec_*` tool sends the User-Agent from `SEC_USER_AGENT` when it is set (chart: `sec.enabled`,
see README.md, "SEC User-Agent"); unset, OpenBB's placeholder. Tool names and arguments are the same
either way. With `sec.enabled=true`, rerun one SEC call (for example `sec_company_filings` above)
from the pod after deploying.

## Tools that are not data tools

Six tools come from the server itself, not from the allowed categories, and are always listed:
`get_prompt`, `list_prompts`, `list_resources`, `read_resource`, `run_pipeline` (chains other tools
server-side) and `install_skill` (writes skill files; inert in this image because the bundled skills
directory is disabled and the root filesystem is read-only). home_agents must not expose any of
them: expose data tools by name only.

## Full list

Provider is the only value the `provider` argument takes ("-" = the tool has no `provider`
argument). Required arguments are those in the schema's `required` list; `--json` gives every
argument and enum.

### cboe (28 tools)

| Tool | Provider | Required args | Description |
|---|---|---|---|
| `cboe_equity_historical` | cboe | `symbol` | Historical equity and ETF prices from Cboe, daily or one-minute. |
| `cboe_equity_quote` | cboe | `symbol` | Delayed Cboe quotes, with 30/60/90-day implied and realized volatility. |
| `cboe_equity_search` | cboe | - | Search the Cboe US company directory for listed options symbols. |
| `cboe_equity_symbol_choices` | - | - | ``[{label, value}]`` of every symbol in the Cboe company directory. |
| `cboe_futures_curve` | cboe | `symbol` | Get the VIX (VX) futures term structure, at mid-morning TWAP or end-of-day levels. |
| `cboe_futures_instruments` | cboe | - | Get the Cboe futures roots, names, and their underlying symbols. |
| `cboe_futures_settlement_prices` | cboe | - | Get the settlement prices for Cboe futures contracts. |
| `cboe_index_available` | cboe | - | All indices available from Cboe, US and European. |
| `cboe_index_constituent_choices` | - | - | ``[{label, value}]`` of the Cboe European proprietary indices with constituents. |
| `cboe_index_constituents` | cboe | `symbol` | Get current trading day prices for the constituents of a Cboe European index. |
| `cboe_index_document_choices` | - | - | ``[{label, value}]`` of index documents, where the value is the PDF URL. |
| `cboe_index_documents` | cboe | - | Get the factsheets, methodologies, and governance documents Cboe publishes. |
| `cboe_index_documents_viewer` | - | `params` | Open the selected Cboe index documents for the Workspace file viewer. |
| `cboe_index_historical` | cboe | `symbol` | Historical Cboe index levels, daily or one-minute. |
| `cboe_index_search` | cboe | - | Filter the Cboe index directory for rows containing the query. |
| `cboe_index_snapshots` | cboe | - | Get current levels for all Cboe indices, grouped by region. |
| `cboe_index_symbol_choices` | - | - | ``[{label, value}]`` of every index in the Cboe index directory. |
| `cboe_options_chains` | cboe | `symbol` | Delayed Cboe options chains, with greeks and implied volatility. |
| `cboe_options_get_tickers` | - | - | Serve expiry/strike dropdown choices for a symbol, loading it on first call. |
| `cboe_options_payoff` | - | - | Draw the payoff of one optimized strategy at expiration. |
| `cboe_options_smile` | - | - | Implied-volatility smile / skew across strikes. |
| `cboe_options_spreads` | - | - | Price all four vertical spreads at each expiration. |
| `cboe_options_stats` | - | - | Open-interest or volume statistics by strike or expiration. |
| `cboe_options_straddle` | - | - | Price a long straddle at each expiration. |
| `cboe_options_strangle` | - | - | Price a long strangle at each expiration for a given moneyness. |
| `cboe_options_surface` | - | - | Implied-volatility or greeks 3-D surface over DTE and strike. |
| `cboe_options_term_structure` | - | - | Price or IV term structure across expirations. |
| `cboe_options_trade_optimizer` | - | - | Rank the option strategies that reach a target price by an expiration. |

### fred (37 tools)

| Tool | Provider | Required args | Description |
|---|---|---|---|
| `fred_commodity_price_spot` | fred | - | Commodity Spot Prices. |
| `fred_economy_balance_of_payments` | fred | - | Balance of Payments Reports. |
| `fred_economy_calendar` | fred | - | Economic release calendar. |
| `fred_economy_cpi` | fred | - | Consumer Price Index (CPI). |
| `fred_economy_fred_regional` | fred | `symbol` | Query the Geo Federal Reserve Economic Data (GeoFRED) Regional Data API. |
| `fred_economy_fred_release_table` | fred | `release_id` | Get economic release data by ID and/or element from FRED. |
| `fred_economy_fred_search` | fred | - | Search for FRED series or economic releases by ID or string. |
| `fred_economy_fred_series` | fred | `symbol` | Get data by series ID from FRED. |
| `fred_economy_pce` | fred | - | Personal Consumption Expenditures (PCE). |
| `fred_economy_release_table` | - | - | Read a published release table, with the periods across the columns. |
| `fred_economy_retail_prices` | fred | - | Retail prices for common items. |
| `fred_economy_survey_economic_conditions_chicago` | fred | - | Survey of Economic Conditions - Chicago Fed. |
| `fred_economy_survey_manufacturing_outlook_ny` | fred | - | Empire State Manufacturing Survey. |
| `fred_economy_survey_manufacturing_outlook_texas` | fred | - | Texas Manufacturing Outlook Survey. |
| `fred_economy_survey_nonfarm_payrolls` | fred | - | Nonfarm Payrolls Survey. |
| `fred_economy_survey_sloos` | fred | - | Senior Loan Officer Opinion Survey on Bank Lending Practices. |
| `fred_economy_survey_university_of_michigan` | fred | - | Get University of Michigan Consumer Sentiment and Inflation Expectations Surveys. |
| `fred_fixedincome_bond_indices` | fred | - | Bond Indices. |
| `fred_fixedincome_corporate_commercial_paper` | fred | - | Commercial Paper. |
| `fred_fixedincome_corporate_hqm` | fred | - | High Quality Market Corporate Bond. |
| `fred_fixedincome_corporate_spot_rates` | fred | - | Spot Rates. |
| `fred_fixedincome_government_tips_yields` | fred | - | Get current Treasury inflation-protected securities yields. |
| `fred_fixedincome_government_yield_curve` | fred | - | Get yield curve data by country and date. |
| `fred_fixedincome_mortgage_indices` | fred | - | Mortgage Indices. |
| `fred_fixedincome_rate_ameribor` | fred | - | Ameribor. |
| `fred_fixedincome_rate_dpcredit` | fred | - | Discount Window Primary Credit Rate. |
| `fred_fixedincome_rate_ecb` | fred | - | European Central Bank Interest Rates. |
| `fred_fixedincome_rate_effr` | fred | - | Fed Funds Rate. |
| `fred_fixedincome_rate_effr_forecast` | fred | - | Fed Funds Rate Projections. |
| `fred_fixedincome_rate_estr` | fred | - | Euro Short-Term Rate. |
| `fred_fixedincome_rate_iorb` | fred | - | Interest on Reserve Balances. |
| `fred_fixedincome_rate_overnight_bank_funding` | fred | - | Overnight Bank Funding. |
| `fred_fixedincome_rate_sofr` | fred | - | Secured Overnight Financing Rate. |
| `fred_fixedincome_rate_sonia` | fred | - | Sterling Overnight Index Average. |
| `fred_fixedincome_spreads_tcm` | fred | - | Treasury Constant Maturity. |
| `fred_fixedincome_spreads_tcm_effr` | fred | - | Select Treasury Constant Maturity. |
| `fred_fixedincome_spreads_treasury_effr` | fred | - | Select Treasury Bill. |

### sec (40 tools)

| Tool | Provider | Required args | Description |
|---|---|---|---|
| `sec_adviser_documents` | sec | - | List available Form ADV and brochure documents by firm CRD. |
| `sec_adviser_firms` | sec | - | Search SEC investment adviser firms. |
| `sec_adviser_individuals` | sec | - | Search SEC adviser individuals, with one row per current employer. |
| `sec_adviser_universe` | sec | - | Get current registered or exempt Form ADV Part 1 data, optionally by CRD. |
| `sec_balance_sheet` | sec | `symbol` | Get the balance sheet for a given company. |
| `sec_balance_sheet_growth` | sec | `symbol` | Get the growth of a company's balance sheet items over time. |
| `sec_beneficial_ownership` | sec | - | Get the 5%+ beneficial owners table from a company's proxy statement (DEF 14A). |
| `sec_cash_flow` | sec | `symbol` | Get the cash flow statement for a given company. |
| `sec_cash_flow_growth` | sec | `symbol` | Get the growth of a company's cash flow statement items over time. |
| `sec_cik_map` | sec | `symbol` | Map a ticker symbol to a CIK number. |
| `sec_company_filings` | sec | - | Get public company filings. |
| `sec_company_overview` | sec | - | Get the company overview - entity profile and Business (Item 1) section - from a filing. |
| `sec_compare_company_facts` | sec | - | Compare reported company facts and fundamental data points. |
| `sec_disclosures` | sec | - | Get the disclosure text blocks and tables - notes to the financial statements - from a filing. |
| `sec_equity_ftd` | sec | `symbol` | Get reported Fail-to-deliver (FTD) data. |
| `sec_equity_search` | sec | - | Search for stock symbol, CIK, LEI, or company name. |
| `sec_executive_compensation` | sec | - | Get the Summary Compensation Table from a company's proxy statement (DEF 14A). |
| `sec_exhibit` | sec | - | Get a single attached exhibit document from a filing, rendered as markdown. |
| `sec_filing_headers` | sec | - | Download the index headers, and cover page if available, for any SEC filing. |
| `sec_financial_statements` | sec | - | Get the financial statements exactly as reported in a company's latest 10-K/10-Q filing. |
| `sec_form_13f` | sec | `symbol` | Get the form 13F. |
| `sec_full_text_search` | sec | - | Search the full text of all SEC EDGAR filings since 2001. |
| `sec_htm_file` | sec | - | Download a raw HTML object from the SEC website. |
| `sec_income_statement` | sec | `symbol` | Get the income statement for a given company. |
| `sec_income_statement_growth` | sec | `symbol` | Get the growth of a company's income statement items over time. |
| `sec_insider_trading` | sec | `symbol` | Get data about trading by a company's management team and board of directors. |
| `sec_institutions_search` | sec | - | Search SEC-regulated institutions by name and return a list of results with CIK numbers. |
| `sec_latest_financial_reports` | sec | - | Get the newest quarterly, annual, and current reports for all companies. |
| `sec_legal_proceedings` | sec | - | Get the Legal Proceedings section (Item 3 / Part II Item 1) from a filing. |
| `sec_management_discussion_analysis` | sec | `symbol` | Get the Management Discussion & Analysis section from the financial statements for a given company. |
| `sec_management_profiles` | sec | - | Get management profiles from annual filings and referenced proxy statements. |
| `sec_nport_disclosure` | sec | `symbol` | Get SEC NPORT-P disclosure filings for a given ETF or mutual fund (US only). |
| `sec_nport_fund_metrics` | sec | - | Get fund performance, net assets, and flows from the latest NPORT-P filing. |
| `sec_pay_versus_performance` | sec | - | Get the Pay Versus Performance disclosure (Item 402(v)) XBRL facts from a proxy. |
| `sec_risk_factors` | sec | - | Get the Risk Factors (Item 1A) section from a company's latest 10-K/10-Q filing. |
| `sec_rss_litigation` | sec | - | Get the RSS feed that provides links to litigation releases concerning civil lawsuits brought by the Commission in fe... |
| `sec_schema_files` | sec | - | Explore SEC and FASB XBRL taxonomy schemas, labels, and presentation structures. |
| `sec_segment_revenue` | sec | - | Get the segment and geographic breakdown of revenues from a filing's XBRL data. |
| `sec_sic_search` | sec | - | Search for Industry Titles, Reporting Office, and SIC Codes. An empty query string returns all results. |
| `sec_symbol_map` | sec | `query` | Map a CIK number to a ticker symbol, leading 0s can be omitted or included. |

### server (6 tools)

| Tool | Provider | Required args | Description |
|---|---|---|---|
| `get_prompt` | - | `name` | Get a prompt by name with optional arguments. |
| `install_skill` | - | `skill_name`, `files` | Install a skill (SKILL.md plus supporting files) and make it readable via list_resources and read_resource. |
| `list_prompts` | - | - | List all available prompts. |
| `list_resources` | - | - | List all available resources and resource templates. |
| `read_resource` | - | `uri` | Read a resource by its URI. |
| `run_pipeline` | - | `steps` | Run tools in sequence on the server, feeding the `results` of earlier steps (their whole output when they have none) ... |
