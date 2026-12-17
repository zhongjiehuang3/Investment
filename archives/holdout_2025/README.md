# Historical holdout evaluation, 2025–2026

[English](README.md) · [简体中文](README.zh-CN.md)

On 2 December 2026 the team registered the cohorts, methods, original summary and strategy source hashes at 13:11:10 UTC. Retrieval of new financial and price records began at 13:12:19 UTC. The cutoff was 30 November 2026. The design is retrospective. The system may previously have shown some of these securities or recent prices.

## Sample and timing

The main cohort includes all six securities from the 2020 announcement and all six DJIA additions and removals in two 2024 S&P Dow Jones announcements. Each announcement also defines a fixed subcohort. The dataset retains removals, delistings and missing records.

[2020 announcement](https://press.spglobal.com/2020-08-24-Salesforce-com-Amgen-and-Honeywell-International-Set-to-Join-Dow-Jones-Industrial-Average) · [February 2024](https://press.spglobal.com/2024-02-20-Amazon-com-Set-to-Join-Dow-Jones-Industrial-Average-Uber-to-Join-Dow-Jones-Transportation-Average) · [November 2024](https://press.spglobal.com/2024-11-01-NVIDIA-and-Sherwin-Williams-Set-to-Join-Dow-Jones-Industrial-Average-Vistra-to-Join-Dow-Jones-Utility-Average)

The original six companies supplied monthly calibration history for 2021–2024. Of 66 scores, 62 had observable outcomes by the end of 2024. Four crossed the boundary and were excluded from training. Each evaluation starts from the same frozen calibration. Newly public operating evidence can still revise assumptions under the registered rules. Inputs freeze at 16:40 New York time each month end. Execution uses the first common opening price the next month. The label tests whether the stock beat SPY by more than 13 basis points at the close of the 63rd common trading day, including entry.

Each portfolio starts at USD 100,000. Cash earns no interest. Price returns exclude dividends. Whole-share trades cost USD 0.50 plus one basis point of commission and five basis points of one-way slippage. Both SPY benchmarks set dollar budgets at the prior close. Annual slices carry holdings and cash forward from that close. Their drawdowns reset at the start of the year.

## Results

| Registered cohort | Measurability | Full strategy | No operating evidence | No learning | SPY | 70% SPY and 30% cash |
| --- | --- | --- | --- | --- | --- | --- |
| All 12 | Missing WBA prices and final contingent proceeds | Unknown | Unknown | Unknown | +24.20% | +16.78% |
| Six from 2020 | Complete | 0.00% | 0.00% | 0.00% | +24.20% | +16.78% |
| Two from February 2024 | Missing WBA prices and final contingent proceeds | Unknown | Unknown | Unknown | +24.20% | +16.78% |
| Four from November 2024 | Complete | 0.00% | 0.00% | 0.00% | +24.20% | +16.78% |

There were 23 monthly observations over 479 trading days. Of 276 company-months, 231 had calculable outcomes, 22 had yet to mature, eight lacked prices or exit values and 15 were delisted before scheduled entry. Just 27 had numeric scores, including 23 for NVDA and two each for AMGN and CRM. Of the 25 with outcomes in the period, at most seven windows were non-overlapping. No cohort produced calibrated probabilities. Brier scores and log loss remain blank. Neither measurable cohort traded, so no return difference between variants could be identified. Maximum drawdown was −18.94% for SPY and −13.50% for the 70% allocation.

On 31 December 2024 AMGN scored −3.70% and subsequently beat SPY by 27.12 percentage points over 63 days. NVDA scored −19.35% and trailed SPY by 16.21 points. Neither generated a trading probability. The independent check compared revenue, operating income and prices from entry to maturity. [AMGN 10-Q](https://www.sec.gov/Archives/edgar/data/318154/000031815424000044/amgn-20240930.htm) · [NVDA 10-Q](https://www.sec.gov/Archives/edgar/data/1045810/000104581024000316/nvda-20241027.htm)

## Gaps and corporate actions

- WBA stopped trading before the open on 28 August 2025. The fixed price feed returned HTTP 404. The acquisition offered USD 11.45 per share plus a non-transferable right worth up to USD 3. Payment timing and amounts remained uncertain on 30 November 2026. Affected cohorts retain WBA and the gap. Their strategy curves show only a common starting point. [Acquisition](https://www.sycamorepartners.com/news-article/sycamore-partners-completes-acquisition-of-walgreens-boots-alliance) · [Contingent rights](https://www.sycamorepartners.com/news-article/villagemd-enters-into-definitive-agreements-to-sell-substantially-all-its-operations)
- For HON the vendor combined distributions into price factors of 1.061 and 0.9535. Replay reverses those factors for nominal prices and uses exchange notices for share counts. The Solstice distribution on 30 October 2025 left the parent share count unchanged. The Aerospace distribution on 29 June 2026 included a one-for-two consolidation. The price-return convention excludes distributed shares. [2025 exchange notice](https://www.nasdaqtrader.com/TraderNews.aspx?id=ECA2025-559) · [2026 exchange notice](https://www.nasdaqtrader.com/TraderNews.aspx?id=ECA2026-399)
- XOM exchanged CIK 34088 shares one for one for CIK 2115436 shares in 2026, retaining its ticker. The financial source switched only after the new registration became public at 16:36:49 UTC on 1 July 2026. The previous entity's filings remain separate. [Issuer 8-K12B](https://investor.exxonmobil.com/sec-filings/all-sec-filings/content/0001193125-26-291990/d71068d8k12b.htm)

The price history was downloaded after the evaluation period. Vendor revisions and missing contemporaneous versions can affect reconstruction. SEC facts are checked by accession, period, unit and acceptance time. Earlier company announcements elsewhere may be missing. These cohorts share market dates and training priors. Non-overlapping windows alone cannot establish independence.

## Reproduction

From the project root, verify the original archive, recompute four holdout cohorts with the same frozen policy, then independently check 276 labels and both benchmarks over 479 days, including fees, drawdowns, Sharpe ratios, corporate actions and examples.

```shell
python3 -B -m strategy_replay --verify
python3 -B archives/holdout_2025/run.py --verify
python3 -B archives/holdout_2025/check.py
python3 -B -m unittest discover -s tests -p test_holdout.py
```

`registration.json` pins the protocol. `protocol.json` contains the original results and source hashes. `policy.zip` contains the frozen executable source. `sources/manifest.json` indexes announcements, filings and prices with response URLs, retrieval times and SHA-256 hashes. `corporate/manifest.json` and `corporate/exhibits.json` record corporate actions. `observations.json.gz` holds point-in-time decisions and simulated ledgers. `independent.json` records independent results. The validation page reads `data/holdout.json` and `data/holdout_curves.json`. Running `fetch.py --output` in an empty destination retrieves another vintage without changing the published report.
