# Investment operations and research methods

[English](OPERATIONS.md) · [简体中文](OPERATIONS.zh-CN.md)

The owner signs in at [investment.zhongjiehuang.com](https://investment.zhongjiehuang.com) with a designated email address. Registration is closed. The Mac login keychain entry uses the domain as the service and the email address as the account. Reset the password over the administrative SSH connection to AWS.

```sh
sudo investment-admin passwd
```

The command asks for the password twice without echoing it. It keeps the account name unless you specify `--username NEW_EMAIL` and invalidates existing sessions. Update the password manager after the change.

## Production topology

| Node | Responsibilities | Local HTTP connector |
| --- | --- | --- |
| 2 · AWS | Nginx, Tomcat, research, scheduling and MySQL | 127.0.0.1:882 |
| 1 · Alibaba Cloud | Nginx, Tomcat and research, with a dedicated SSH connection to MySQL on node 2 | 127.0.0.1:881 |

Both A records use a 600-second TTL. The last DNS check found no AAAA or CNAME record. Each host holds its own certificate. HTTP redirects to HTTPS and either endpoint can complete ACME validation. Cookies belong to the shared host. Both endpoints use one database for authentication, writes and jobs.

Each machine runs one `tomcat.service`. Nginx preserves `Host: investment.zhongjiehuang.com` on local and peer requests. The virtual host loads `/opt/investment/current/tomcat/ROOT.war`. Other applications share the connector. The servlet forwards each request over `/run/investment-wsgi.sock` to `investment-wsgi.service`. Only root and the tomcat group can connect. One Python process runs two threads. Each reuses idle database connections only after a successful commit.

### Job placement

With `INV_DYNAMIC_TASKS=1`, an idle worker publishes a score about every eight seconds based on CPU, one-minute load, memory and pressure. Lower scores take priority. [`dispatch_load.py`](dispatch_load.py) accepts samples aged −3 through 25 seconds, allowing for clock skew. The `meta` table stores worker scores and job ownership.

Node 2 schedules work, handles market settlement and commits final strategy results. The dispatcher also supports collection on nodes 1 and 4. Each collector commits its evidence and the handoff to node 2 in one transaction. [`worker.py`](worker.py) reuses the result only for the matching job when its age is between 0 and 900 seconds, inclusive. Progress, retries and final writes check the running job's lease token.

Drain both queues before an upgrade. Update node 2, verify health and job state, then repeat on node 1. Finish outstanding handoffs before reverting. To suspend dynamic placement, configure both workers consistently and verify their job records.

### Read routing

The `zh-app-balance@NODE.service` instance checks both endpoints and host metrics about every ten seconds. Nginx can route allowlisted GET requests to the peer and fall back locally once. Login and approval requests stay on their receiving node and are never replayed.

Deploy `ops/cluster` separately under `/opt/zh-app-balance/releases`. Verify both HTTPS templates and backends and run `bash install.sh NODE` on one host at a time. The installer tests alternating routes and an unreachable peer on loopback under an unprivileged account before it checks and reloads Nginx.

### Timing logs and application admission

Investment and Ternvane write their timing logs in `/var/log/nginx/zh-timing/`. Keep the directory itself stable. With `ProtectSystem=strict`, a writable mount on an individual file follows the old inode during rotation. The next admission check then fails to open the new log, clears its health results and returns HTTP 503.

Provision the following files from `ops/cluster` as root, mode 0644, before the first installation. Keep the directory grant limited to these timing logs.

| Source | Destination |
| --- | --- |
| `zh-timing.tmpfiles` | `/etc/tmpfiles.d/zh-timing.conf` |
| `zh-timing.logrotate` | `/etc/logrotate.d/zh-timing` |
| `zh-read-timing.conf` | `/etc/systemd/system/application-admission.service.d/zh-read-timing.conf` |

Run `systemd-tmpfiles --create /etc/tmpfiles.d/zh-timing.conf` and `systemctl daemon-reload`. On an existing node, switch the two timing log paths in the active server includes together with the directory grant. Preserve local tracing headers. Check the candidate under admission's filesystem restrictions, then restart admission and its dependent Nginx together, one node at a time. Keep previous logs under their original rotation policy.

Use `bash test_timing_rotation.sh` as root to compare both policies with disposable logs and a transient systemd unit. Verify two consecutive successful checks, fresh admission with all four local applications, working HTTPS endpoints and new timing entries before proceeding to the other node. A configuration check from an unrestricted root shell alone misses the mount restriction.

## Source, updates and migrations

The project root contains Python modules, `static/`, `data/`, `tests/` and `ops/`. Production uses `/opt/investment/releases/<digest>` with a `current` link. Each node reads its identity and client settings from `/etc/investment/mysql.env`. Node 2 uses a Unix socket. Node 1 verifies the MySQL CA and server identity through `investment-db-link.socket`. The remote key is restricted to the MySQL socket. Static assets use the same origin. Private pages and API responses disable caching.

Node 1 uses `/etc/investment-ssh/destination.env` and `ssh.conf`. Pin the host key, restrict the private key to the tunnel account and the client socket to the application. Before switching traffic, check each local probe and compare the MySQL instance identities. The `investment-db-link-cleanup.timer` checks each minute. At 1,000 connection directories it removes empty directories older than ten minutes from completed connections to protect the inode budget in `/run`.

Run the local checks from the repository root in an isolated environment.

```sh
python3 -m unittest discover -s tests -q
node --check static/app.js
node --check static/research.js
node --check static/workbench.js
```

For a production release, use verified SSH host keys. Check node 2 before proceeding to node 1.

```sh
python3 ops/deploy.py "$INV_SERVER_2" --identity "$INV_SSH_IDENTITY"
python3 ops/deploy.py "$INV_SERVER_1" --socket "$INV_SSH_SOCKET"
```

The release allowlist excludes credentials, browser state, screenshots, temporary databases and virtual environments. The installer verifies dependency hashes and schema compatibility, atomically changes the active link and restarts the request and research processes. A changed WAR also restarts shared Tomcat. Check other applications on that node before proceeding. Record schema changes in `investment_schema`, include migrations and verify compatibility with the previous code.

## Health and certificates

A private probe checks schema version and worker heartbeats every five minutes. Inspect progress, attempts and data availability in `last_auto`. Run the following on each host.

```sh
# Use 881 on node 1 and 882 on node 2.
curl --fail -H 'Host: investment.zhongjiehuang.com' "http://127.0.0.1:${PORT:?set the local connector port}/healthz"
sudo systemctl start investment-health.service
systemctl is-active tomcat investment-wsgi.socket investment-wsgi investment-worker
systemctl list-timers 'investment-*'
sudo journalctl -u investment-wsgi -u investment-worker -u investment-health --since today
```

Each node uses its own Certbot account and timer. When changing this host's proxy configuration, use `ops/nginx.py primary --https` or `ops/nginx.py edge --https` as root on the corresponding host. Both sites connect to local Tomcat.

```sh
sudo certbot renew --cert-name investment.zhongjiehuang.com --dry-run --no-random-sleep-on-renew
```

Verify each HTTPS address with certificate checking enabled. The root should show the sign-in page and anonymous access to `/api/state` should return 401.

```sh
for ip in 8.211.120.109 13.42.147.134; do
  curl --resolve "investment.zhongjiehuang.com:443:$ip" -s -o /dev/null -w '%{http_code}\n' https://investment.zhongjiehuang.com/api/state
done
```

## Recovery and retention

The owner manages recovery copies on a local device through OneDrive. Production nodes retain no database dumps, replica archives, superseded configurations or previous application releases. A schema template is part of the runtime. Keep it with the active database settings.

A failed release health check switches back while the previous application is still available. After a successful switch the installer retires the replaced version. To revert later, deploy the required compatible revision from source. Freeze pending approvals before reverting across a strategy change and review them again afterwards.

Restore data in an isolated environment. Check schema version, counts, foreign keys, research snapshots, tasks, simulated positions and access before switching over. Stop writers for the cutover. A restored database can include past sessions. Reset credentials to revoke them when necessary.

## Workspace and investment assumptions

Overview shows cash, risks, decisions, benchmarks, data timestamps and job heartbeats. Cognition connects disclosures, inventory turnover, research and development intensity and relative returns to hypotheses, counterevidence and the next check. Evidence distinguishes the reporting period, first publication and actual retrieval time. Decision supports candidate review, frozen assumptions, approval, Apple research and valuation snapshots. Learning tracks errors, counterexamples, withdrawals and isolated experiments. Validation compares historical holdouts with the prospective ledger and identifies gaps.

### Valuation inputs and units

The Apple worksheet in [`finance.py`](finance.py) starts from the latest annual filing in the selected data version. The default operating margin is operating income divided by revenue. The other defaults are 6% annual revenue growth, 20% tax, 22% reinvestment, 9% weighted average cost of capital (`wacc`) and 2.5% perpetual growth (`terminal`). User inputs can override these assumptions within `BOUNDS`. Rates are stored as fractions.

1. Project five years of revenue. Each year's free cash flow to the firm (FCFF) equals after-tax operating profit less reinvestment.
2. Calculate terminal value as `FCFF₅ × (1 + terminal) / (wacc − terminal)`. The discount rate must exceed perpetual growth. Discount the annual flows and terminal value to the reporting year end.
3. Add cash and marketable securities to enterprise value and subtract debt. Divide by period-end shares. Amounts in USD millions divided by shares in millions give USD per share. Missing debt or share data leaves the base value unavailable.

The strategy uses [`strategy_engine.py`](strategy_engine.py) and the assumptions in `POLICY`. It estimates growth from historical revenue and the terminal growth prior, uses the median operating margin over three years and cross-checks FCFF against operating cash flow less capital expenditure. It rolls discounted flows forward to the quote date before adding net cash to the operating valuation. The [63-session policy](strategy_v2.py) keeps the valuation score separate from a calibrated probability.

### Simulated orders and fills

Only a valid, human-approved system proposal can submit simulated orders. Historical records remain traceable. Limits are 70% total exposure, 20% per name and 35% per two-digit SIC sector. Positions are unleveraged. USD cash earns no interest. Equity and SPY comparisons use split-adjusted price returns excluding dividends, tax and currency conversion.

Strategy fills require the next common trading day's opening data. Each order costs USD 0.50 plus one basis point and five basis points of one-way slippage. Missing prices or risk limits can halt execution. The legacy manual account accepts no new orders. [`portfolio.py`](portfolio.py) retains its close-based settlement for existing records. Historical replay uses an isolated ledger.

### Forecasts and verification

Valuation scenarios model long-term cash flow. Trading probability concerns outperformance of SPY by more than 13 basis points over the next 63 common trading days. Growth, profit, valuation score, probability and intended exposure remain separate. Use only information available at each calibration, validation and monitoring date. Inadequate coverage, drift or stale evidence can trigger withdrawal.

The shadow experiment uses eight completed periods. At least six errors in the same direction and a 25-basis-point threshold can support a proposed valuation adjustment capped at five percentage points either way. Freeze the reference method, flat-to-SPY baseline and strongest comparable fixed method, then compare over eight future periods. Abstain when training or controls are insufficient.

Scheduled research runs after 16:40 Eastern on weekdays within daily UTC budgets. Inspect partial completion when sources fail. Frozen material remains readable. Prices cover completed sessions.

The optional language model drafts research only. On AWS use a restricted editor for root-only `/etc/investment/model.env` with `INV_MODEL_KEY` and `INV_MODEL_NAME`. Restart the web and worker services and set the daily limit in the workspace. Upstream requests use approved HTTPS sources. The interface reports session expiry and the HTTPS node.

## Independent verification and cleanup

See the [historical holdout archive](archives/holdout_2025/README.md) for registration dates, membership, corporate actions and missing data. Historical financial, audit and decision text retains original rule identifiers. Run the following checks from the repository root.

```sh
python3 -B -m unittest discover -s tests -q
python3 -B -m strategy_replay --verify
python3 -B archives/holdout_2025/run.py --verify
python3 -B archives/holdout_2025/check.py
```

The following scripts also run controlled experiments with isolated test inputs. Their results describe the test cases only.

```sh
python3 -B verification/operations/independent.py
python3 -B verification/operations/method_experiment.py
```

Use the [browser checks](verification/browser_workbench.py) to verify each endpoint.

### Retiring inactive releases

Preview inactive releases first. Applying the command removes verified inactive code directories without archiving them. It preserves the active directory and database.

```sh
sudo /opt/investment/current/ops/prune-releases
sudo /opt/investment/current/ops/prune-releases --apply
```
