"""The routing agent owns only per-process files under /run. No DB credentials."""

import concurrent.futures
import datetime
import json
import os
from pathlib import Path
import socket
import ssl
import http.client
import sys
import time

HOSTS = {1: "8.211.120.109", 2: "13.42.147.134"}
APPS = ("investment", "ternvane")
ROOT = Path("/run/zh-app-balance")


def assess(data, node, now):
    sample = datetime.datetime.fromisoformat(data["sampledAt"].replace("Z", "+00:00"))
    if data["serverId"] != node or not -3 <= now - sample.timestamp() <= 15:
        raise ValueError("stale metrics")
    cpu, mem, svc = data["cpu"], data["memory"], data.get("services", {})
    usage, memory = float(cpu["usedPercent"]), float(mem["usedPercent"])
    available = mem["availableBytes"] / 1048576
    if not (0 <= usage <= 100 and 0 <= memory <= 100 and 0 <= available):
        raise ValueError("bad metrics")
    load = min(100, 100 * cpu["load1"] / max(cpu["cores"], 1))
    pressure = float(svc.get("pressure", {}).get("some") or 0)
    if (
        available < 180
        or pressure >= 10
        or svc.get("assessment", {}).get("state") == "critical"
    ):
        return 100
    return round(0.4 * usage + 0.2 * load + 0.4 * memory + min(25, 2 * pressure), 2)


TLS = ssl.create_default_context()


def fetch(host, address, path):
    # Resolve only to the two configured origins. Verify SNI and the
    # certificate chain for the actual hostname. Share the CA store.
    client = http.client.HTTPSConnection(host, timeout=3, context=TLS)
    try:
        with socket.create_connection((address, 443), timeout=2) as plain:
            client.sock = TLS.wrap_socket(plain, server_hostname=host)
            client.sock.settimeout(3)
            client.request(
                "GET", path, headers={"X-ZH-Hop": "probe", "Connection": "close"}
            )
            with client.getresponse() as response:
                if response.status != 200:
                    raise ValueError("health response failed")
                return json.loads(response.read(65536))
    finally:
        client.close()


def healthy(app, n, local):
    address = "127.0.0.1" if local else HOSTS[n]
    if app == "investment":
        data = fetch("investment.zhongjiehuang.com", address, "/api/session")
        return data.get("authenticated") is False and "server_time" in data
    data = fetch("ternvane.zhongjiehuang.com", address, "/api/health")
    return (
        data.get("status") == "ok"
        and str(data.get("node")) == str(n)
        and data.get("database") == "MySQL"
    )


def buckets(app, node, here, peer, local_ok, other_ok):
    if not other_ok or peer is None or peer >= 85:
        return 0
    if not local_ok:
        return 4
    if here is None:
        return 0
    # An overview cache hit takes less time than a round trip to the peer.
    # Keep its warm copy local except under load or during a local failure.
    if app == "overview" and here < 60 and here - peer < 18:
        return 0
    # The extra round trips to London cost more than one HTTPS relay on
    # uncached data. Keep a deadband around a tie. Never move a write.
    bias = 16 if app == "investment" else 9
    difference = here - peer + (bias if node == 1 else -bias)
    if here >= 95:
        return 4
    return sum(difference >= threshold for threshold in (5, 14, 29))


def signal_watchdog():
    addr = os.environ.get("NOTIFY_SOCKET")
    if addr:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.sendto(
                b"WATCHDOG=1",
                addr.replace("@", "\x00", 1) if addr.startswith("@") else addr,
            )


def update(flags, root=ROOT):
    for key, count in flags.items():
        for i in range(1, 5):
            marker = root / f"{key}-{i}"
            if i <= count:
                if not marker.exists():
                    marker.touch(mode=0o644)
            else:
                marker.unlink(missing_ok=True)


def main(node):
    peer = 3 - node
    local_file = Path(f"/run/portfolio-metrics-{node}/metrics.json")
    streak = {(app, n): 0 for app in APPS for n in HOSTS}
    scores = {node: None, peer: None}
    last = None
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
        while True:
            began = time.monotonic()
            remote = executor.submit(
                fetch,
                "www.zhongjiehuang.com",
                HOSTS[peer],
                f"/api/portfolio-metrics/{peer}",
            )
            checks = {
                k: executor.submit(healthy, k[0], k[1], k[1] == node) for k in streak
            }
            for n in HOSTS:
                try:
                    data = (
                        json.loads(local_file.read_bytes())
                        if n == node
                        else remote.result()
                    )
                    current = assess(data, n, time.time())
                    old = scores[n]
                    scores[n] = (
                        current
                        if old is None or current == 100
                        else round(0.55 * old + 0.45 * current, 2)
                    )
                except (
                    ValueError,
                    KeyError,
                    TypeError,
                    AttributeError,
                    OSError,
                    http.client.HTTPException,
                ):
                    scores[n] = None
            for key, future in checks.items():
                try:
                    ok = future.result()
                except (
                    ValueError,
                    KeyError,
                    TypeError,
                    AttributeError,
                    OSError,
                    http.client.HTTPException,
                ):
                    ok = False
                previous = streak[key]
                streak[key] = (
                    min(3, max(previous, 0) + 1)
                    if ok
                    else max(-3, min(0, previous) - 1)
                )
            flags = {}
            for app in APPS:
                local_ok = streak[app, node] > -2
                other_ok = streak[app, peer] >= 2
                flags[app] = buckets(
                    app, node, scores[node], scores[peer], local_ok, other_ok
                )
                flags[app + "-static"] = 4 if not local_ok and flags[app] == 4 else 0
            flags["overview"] = buckets(
                "overview", node, scores[node], scores[peer],
                streak["ternvane", node] > -2, streak["ternvane", peer] >= 2,
            )
            # Only server 2 runs the Ternvane scheduler. This flag allows
            # external publication indexing on 1 if it has the capacity.
            flags["source"] = int(
                node == 2
                and scores[1] is not None
                and scores[2] is not None
                and scores[1] < 72
                and scores[2] - scores[1] >= 3
                and streak["ternvane", 1] >= 2
            )
            update(flags)
            report = dict(
                at=int(time.time()),
                node=node,
                scores=scores,
                buckets=flags,
                healthy={f"{a}-{n}": s for (a, n), s in streak.items()},
            )
            tmp = ROOT / "state.next"
            tmp.write_text(json.dumps(report) + "\n")
            tmp.replace(ROOT / "state.json")
            if flags != last:
                print(json.dumps(report), flush=True)
                last = flags
            signal_watchdog()
            time.sleep(max(1, 10 - (time.monotonic() - began)))


if __name__ == "__main__":
    main(int(sys.argv[1]))
