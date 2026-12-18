# Investment Production Verification

[English](INTEGRATION.md) · [简体中文](INTEGRATION.zh-CN.md)

2 December 2026, London. The production simulation held USD 100,000 in cash with trading paused. Prospective results were incomplete. This dated record describes the original deployment. See [current operations](../OPERATIONS.md) for the live MySQL architecture and retention policy.

## Local verification

Follow the [development instructions](../README.md#development) to isolate the test database. Run these commands from the repository root to check the simulated workflows, routing, interface language and frozen replay.

```sh
python3 -m pip install --require-hashes -r requirements.txt
python3 -B -m unittest discover -s tests -q
python3 -B -m unittest discover -s ops/cluster
node --test tests/language.test.mjs
python3 -B -m strategy_replay --verify
```

The historical results below apply to the recorded deployment and sample. See the [operations guide](../OPERATIONS.md) for the current setup.

## From sources to the next decision

| Stage | Action | Verification boundary |
| --- | --- | --- |
| Discovery | Scan SEC disclosures within request budgets and check issuer, acceptance time, tags and prices. | Preserve missing values and source limitations. |
| Business research | Connect evidence, mechanisms, companies and the next verifiable metric. | Inspect sources and counterevidence at each step. |
| Forecast and valuation | Revise operating scenarios and cash flows when comparable evidence arrives. | Pause for missing, conflicting or unverified results. |
| Portfolio and execution | Compare return, costs, risk, sector exposure and alternatives. | Simulated orders require explicit approval. |
| Verification | Compare frozen forecasts with later prices, the same-period benchmark and the next comparable filing. | Separate forecast errors from market and execution effects. |
| Learning | Evaluate calibration, drift and withdrawal over mature non-overlapping periods. | Shadow experiments run separately from the portfolio. |

The workspace has five sections. Overview links to disclosures, trading pauses, holdings, sources and tasks. Research and Decision show the evidence behind proposals. Learning and Validation show mature outcomes and gaps.

## Examples and performance

- **Operating evidence.** Isolated tests exercised strategy, risk, approval and ledger paths with valid disclosures, duplicates, conflicts, later publications and pending orders at withdrawal. The production NVDA inventory record used the year ending 25 January 2026 and retained links to more recent disclosures.
- **Both directions.** At the end of 2024 AMGN scored −3.70% and subsequently beat SPY by 27.12 points over 63 common days. NVDA scored −19.35% and subsequently trailed SPY by 16.21 points. Neither generated a trading probability. Of 160 mature relative-price continuation observations, 73 supported the hypothesis and 87 contradicted it. Mean absolute error was 8.85 percentage points. Both the inventory and R&D samples contained counterexamples. [Holdout evidence](../archives/holdout_2025/README.md) · [Diagnostic examples](../data/world_seed.json)
- **Missing prices and splits.** Preserve delistings, missing opens, late filings and conflicts. The independent split-adjusted NVDA example reproduced +21.4826% after standard costs. This validates only the particular label calculation.

A separate controlled experiment learned a **+2.37 percentage point** adjustment from eight mature periods. It won over eight subsequent periods with similar bias and was rejected after the bias disappeared. In another test it beat the original and flat-to-SPY methods in all eight periods but lost to the preselected fixed method in each, so it was rejected.

The holdout included additions and removals from three 2020 and 2024 index announcements. The protocol and strategy source were fingerprinted before retrieval.

| Holdout | Cumulative return | Maximum drawdown | Sharpe ratio |
| --- | --- | --- | --- |
| Full strategy, 12 companies | Unavailable | Unavailable | Unavailable |
| Original six and November 2024 four, measured separately | 0.00% each | 0.00% each | Undefined at zero volatility |
| 100% SPY | +24.20% | −18.94% | 0.73 |
| 70% SPY and 30% cash | +16.78% | −13.50% | 0.73 |
| Prospective production | Awaiting a common close | Awaiting a common close | Insufficient sample |

The full cohort retains delisted WBA. Historical daily prices and final contingent proceeds were unavailable. Both measurable cohorts held cash throughout, so the incremental effect of the variants could not be identified.

This retrospective replay tests a frozen strategy. It does not establish prospective performance for later error-correction methods.

## Deployment at the time of the test

The initial test used SQLite on AWS and a proxy on Alibaba Cloud. A replica existed at the time. The current shared MySQL deployment supersedes that layout. The test pinned both HTTPS addresses, checked certificates, authentication, expiry, decision IDs and cash, and exercised the interface at widths of 1440, 390 and 320 pixels.

Only the approval-controlled simulated strategy ledger accepted orders. Legacy manual accounts stopped taking new orders. The migration preserved 44 original records across 22 research and decision tables. The team retained fingerprints for 24 historical audit records.

The original review ran 126 tests on isolated local and server databases. Both historical studies matched their frozen digests. A separate standard-library implementation checked daily benchmark values and labels. Stable summation resolved a small difference between Python versions.

The existing private account uses the hidden password prompt in `sudo investment-admin passwd`. During this review model integration was disabled. Deterministic research, data ingestion and simulated decisions were operational. Evidence of investment performance requires prospective forecasts, comparable risks, costs and subsequent observations.
