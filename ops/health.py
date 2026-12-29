"""Local database and worker probe for systemd. No research or credentials in output."""

import datetime as dt
import json
import os
from urllib.request import Request, build_opener, ProxyHandler

node = os.environ["INV_NODE_ID"]
if node not in ("1", "2", "4"):
    raise SystemExit("Unknown Investment host")
request = Request(f"http://127.0.0.1:88{node}/healthz", headers={"Host": "investment.zhongjiehuang.com"})
with build_opener(ProxyHandler({})).open(request, timeout=20 if node == "4" else 5) as response:
    if response.headers.get("X-Investment-App-Node") != node:
        raise SystemExit("Investment health check reached the wrong host")
    health = json.load(response)
stamp = health.get("worker_heartbeat")
if not health.get("ok") or not stamp:
    raise SystemExit("Investment database or worker unavailable")
age = dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
if age.total_seconds() > 420 or age.total_seconds() < -30:
    raise SystemExit("Investment worker heartbeat unavailable or stale")
print("Investment database and worker healthy")
auto = health.get("last_auto")
if auto:
    priority = {"failed": "<3>", "partial": "<4>"}.get(auto["status"], "<6>")
    print(priority + "Investment automatic strategy " + auto["status"],
          "updated", auto["updated_at"], "stage", auto["stage"],
          "attempts", auto["attempts"], "last available result", auto["last_result"])
