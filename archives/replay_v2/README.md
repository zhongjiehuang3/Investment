# Historical strategy replay with a fixed universe

[English](README.md) · [简体中文](README.zh-CN.md)

This retrospective experiment was registered on 2 December 2026 before the data was downloaded. It retains the three additions and three removals in the S&P Dow Jones announcement of 24 August 2020. XOM uses historical CIK 34088. The sample represents that single index change.

[Index change](https://press.spglobal.com/2020-08-24-Salesforce-com-Amgen-and-Honeywell-International-Set-to-Join-Dow-Jones-Industrial-Average) · [2021 calendar](https://ir.theice.com/press/news-details/2020/NYSE-Group-Announces-2021-2022-and-2023-Holiday-and-Early-Closings-Calendar/default.aspx) · [2022–24 calendar](https://s2.q4cdn.com/154085107/files/doc_news/NYSE-Group-Announces-2022-2023-and-2024-Holiday-and-Early-Closings-Calendar-2021.pdf)

## Sources and timing

`protocol.json` fixes dates, costs, comparisons and statistical definitions. `manifest.json` verifies the uncompressed SHA-256 digest of each source. Each file records the URL, time, byte count and response hash. `sec-*.json.gz` retains accession numbers, publication times and dollar and share facts from the same filing. Replay checks the nine manually reviewed balance-sheet rows in `statement_bindings.json` against XBRL values. Other missing facts remain unknown. [SEC data](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)

`notices-manifest.json` and `notices-*.json.gz` cover 8-K and 8-K/A indexes for six CIKs. Combining current submissions with overlapping archive segments and date buffers yielded 510 filings. By 31 December 2024, 154 accepted filings listed Item 2.02. Each decision uses only information already public. An earnings announcement pauses an existing assumption until comparable results can be verified. Event dates and reporting periods are separate. The retrospective index cannot establish earlier press release timing. Retrieve a separate vintage with `python3 -B archives/replay_v2/fetch_results_notices.py --output /tmp/investment-notices-new-vintage`. [SEC filings](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)

`market-*.json.gz` stores 1,510 trading days of USD opens, closes, volume and splits for each of seven securities. Later vendor corrections remain possible. Replay reconstructs nominal share units, then applies only splits effective by each decision. It decides at month-end close, enters at the next common monthly open and measures through the 63rd common close including entry. Missing prices, suspensions or uncertain delisting proceeds can make a period unmeasurable. Keep securities and gaps visible. [SPY history](https://finance.yahoo.com/quote/SPY/history/)

Training covers 2021–22, validation covers 2023 and the sealed test covers 2024. Each starts with USD 100,000. Training and validation use only outcomes observable before the respective cutoff. Calibration is fixed at the first decision in each evaluation. Later disclosures may verify or pause assumptions. Overlapping forecasts do not increase the count of independent training periods. Reconstructed receipt times simulate visibility and cannot establish past retrieval times.

## Results and reproduction

The 2024 test covers 252 trading days and 12 monthly decisions. Of 23 numeric scores, 19 outcomes matured and four crossed the cutoff. Of 72 company-months, 31 had announced results awaiting comparable verification and 41 were verified. No probabilities passed calibration, so Brier and log loss are blank. The strategy and both variants stayed in cash. SPY returned 23.98% after costs with a −8.38% maximum drawdown. The 70% allocation returned 16.48% with a −5.95% drawdown. Both benchmarks fix dollar budgets at the previous close and buy whole shares with available cash after costs. Cash earned 0% with no drawdown and an undefined Sharpe ratio. Operating evidence changed seven scores. The period cannot isolate its contribution to trading returns.

Decisions, fees and labels precede rounding. Published floats use 12 decimal places in their original units with ties to even. The 13-basis-point label uses exact decimal comparisons. Verify source bytes, missing values, dates, labels and states exactly. Summary and detail files have separate SHA-256 hashes.

Run the following commands at the project root to verify the full replay, check examples independently and test timing, fees, missing data and null values.

```shell
python3 -B -m strategy_replay --verify
python3 -B archives/replay_v2/check_examples.py
python3 -B -m unittest discover -s tests -p test_strategy_replay.py
```

`results.json.gz` stores input availability, operating evidence, probabilities or abstentions, labels, six daily ledgers and simulated trades. `examples.json` records positive and negative operating forecasts and both directions of market observations. The interface reads `data/strategy_replay_v2.json`. Use `python3 -B archives/replay_v2/fetch.py --output /tmp/investment-replay-new-vintage` with an empty destination for another vintage.

RTX announced results on 26 January 2021. The 29 January decision remained pending. Its 10-K was accepted on 8 February and available on 26 February. No intervening Item 2.02 was found. Both records were checked against acceptance times, accessions and source links. [Earnings release](https://www.sec.gov/Archives/edgar/data/101829/000010182921000004/rtx-20210126.htm) · [2020 10-K](https://www.sec.gov/Archives/edgar/data/101829/000010182921000008/rtx-20201231.htm)
