# Investment

[English](README.md) · [简体中文](README.zh-CN.md)

The [observability dashboard](https://www.zhongjiehuang.com/observability/) measures entry, Tomcat, WSGI and MySQL durations. Deploy the compatible bridge.py reader before the servlet. Only a validated gateway ID is appended to the internal peer field. The reader strips it before invoking WSGI. Timing packets contain no SQL or parameters.

[Open Investment](https://investment.zhongjiehuang.com/) · [Operations](OPERATIONS.md) · [Integration checks](verification/INTEGRATION.md) · [Holdout evidence](archives/holdout_2025/README.md)

Investment is a private workspace for company research, cash-flow valuation and simulated investment decisions. Review source disclosures, record assumptions and compare forecasts with subsequent results. Trading is simulated and orders require approval.

## Language and records

The interface opens in English. Select **中文** or use `?lang=zh`. Select **English** or use `?lang=en` to switch back. When only essential cookies are allowed the URL carries the choice. With preferences enabled the browser can remember it. Changing languages keeps evidence, personal notes, database keys and historical observations intact.

## Development

Use a virtual environment and the locked packages in `requirements.txt`. From the repository root run the following checks with an isolated test database.

```sh
python3 -B -m unittest discover -s tests -q
python3 -B -m strategy_replay --verify
node --check static/app.js
node --check static/research.js
node --check static/workbench.js
```

The Python request handler and worker share a database. Production uses two Tomcat gateways with a single MySQL database on server 2. Keep private settings and operator-managed recovery copies outside deployment packages. See the operations guide for rolling updates, health checks and recovery.
