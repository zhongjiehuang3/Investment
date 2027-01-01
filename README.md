# Investment

[English](README.md) · [简体中文](README.zh-CN.md)

[Open Investment](https://investment.zhongjiehuang.com/) · [Operations](OPERATIONS.md) · [Integration checks](verification/INTEGRATION.md) · [Holdout evidence](archives/holdout_2025/README.md)

Investment is a private workspace for company research, cash-flow valuation and simulated investment decisions. Review source disclosures, record assumptions and compare forecasts with subsequent results. Trading is simulated and orders require approval.

## Language and records

The interface opens in English. Select **中文** or use `?lang=zh`. Select **English** or use `?lang=en` to switch back. With essential cookies only, the URL carries the choice. With preferences enabled, the browser can remember it. Changing languages keeps evidence, personal notes, database keys and historical observations intact.

## Development

[`server.py`](server.py) handles requests. [`worker.py`](worker.py) claims queued jobs and checks the lease before writing progress or results. [`workbench.py`](workbench.py) prepares records for the [browser interface](static/). See the [valuation methods](OPERATIONS.md#valuation-inputs-and-units) and [replay windows](verification/INTEGRATION.md#replay-windows-and-exclusions) for the inputs behind each result.

### Install and run locally

Use a fresh virtual environment and a private development database. Leave `INV_MYSQL_CONFIG` unset for local SQLite. From the repository root, run the following commands in a shell without production settings.

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install --require-hashes -r requirements.txt
export INV_DB="$PWD/.local/investment-dev.sqlite"
export INV_DEV=1
python3 manage.py init
python3 manage.py passwd
python3 server.py
```

Open [the local workspace](http://127.0.0.1:19473/). The server binds to `127.0.0.1` and uses port `19473` unless `INV_PORT` is set. The worker is a separate process. Use `INV_DEV=1` only for local HTTP development.

### Run offline checks

Run these checks from the repository root with the virtual environment active and `INV_MYSQL_CONFIG` unset. The Python tests use isolated databases. Node.js runs the language tests and checks the browser modules.

```sh
python3 -B -m unittest discover -s tests -q
python3 -B -m unittest discover -s ops/cluster
node --test tests/language.test.mjs
node --check static/app.js
node --check static/language.js
node --check static/research-text.js
node --check static/research.js
node --check static/workbench.js
```

Verify the [original replay](archives/replay_v2/README.md), then the [registered holdout](archives/holdout_2025/protocol.json) and its independent check. Both replays use the frozen policy in `archives/holdout_2025/policy.zip`. If a file is missing or its checksum differs, report the mismatch and preserve the archive.

```sh
python3 -B -m strategy_replay --verify
python3 -B archives/holdout_2025/run.py --verify
python3 -B archives/holdout_2025/check.py
```

## Operations

The Python request handler and worker share a database. Production uses two Tomcat gateways with a single MySQL database on server 2. Keep private settings and operator-managed recovery copies outside deployment packages. See the [operations guide](OPERATIONS.md) for rolling updates, health checks and recovery.

The [observability dashboard](https://www.zhongjiehuang.com/observability/) measures entry, Tomcat, WSGI and MySQL durations. Deploy the compatible [`bridge.py` reader](ops/tomcat/bridge.py) before the servlet. Only a validated gateway ID is appended to the internal peer field. The reader strips it before invoking WSGI. Timing packets contain no SQL or parameters.

## Release and recovery

Track each deployment by Git commit, UTC time and package digest. Restoring the application does not rewind portfolios or decision records. Keep dated, encrypted database copies off the serving hosts and check a restore separately.
