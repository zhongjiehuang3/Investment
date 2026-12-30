"""Single-writer work placement for Investment workers."""

import datetime as dt
import json
import os
from pathlib import Path

import storage as st

WORKERS = (1, 2, 4)
SAMPLE_TTL = 25
HANDOFF = "dispatch:strategy:payload"
READY = "dispatch:strategy:ready"
FEATURE = "INV_DYNAMIC_TASKS"


def enabled():
    return os.environ.get(FEATURE) == "1"


def load_score(data, node, now):
    if data["serverId"] != node:
        raise ValueError("wrong node")
    sample = dt.datetime.fromisoformat(data["sampledAt"].replace("Z", "+00:00")).timestamp()
    if not -3 <= now - sample <= 12:
        raise ValueError("stale sample")
    cpu, mem = data["cpu"], data["memory"]
    usage = float(cpu["usedPercent"])
    available = float(mem["availableBytes"]) / (1024 * 1024)
    memory = float(mem["usedPercent"])
    if not (0 <= usage <= 100 and 0 <= memory <= 100 and 0 <= available):
        raise ValueError("bad sample")
    load = min(100, 100 * float(cpu["load1"]) / max(1, int(cpu["cores"])))
    if "services" in data:
        services = data["services"]
    else:
        services = {}
    pressure = float(services.get("pressure", {}).get("some") or 0)
    state = services.get("assessment", {}).get("state")
    score = 0.40 * usage + 0.20 * load + 0.40 * memory + min(25, 2 * pressure)
    if available < 180 or state == "critical" or pressure >= 10:
        return 100
    return round(min(99, score + (8 if state == "spike" else 0)), 2)


def publish(db, now, model):
    node = st.node_id()
    try:
        path = Path(f"/run/portfolio-metrics-{node}/metrics.json")
        score = load_score(json.loads(path.read_bytes()), node, now)
    except (OSError, ValueError, KeyError, TypeError, OverflowError, AttributeError):
        score = None
    st.put(db, f"dispatch:node:{node}", {"time": now, "score": score, "model": model})


def placement(job, nodes, busy, at, prepared=None):
    # The scheduler, ledger and final strategy transaction stay beside MySQL.
    if job["kind"] == "market" or job["dkey"] == "strategy:observe" or prepared == job["id"]:
        return 2
    candidates = {
        i: m for i, m in nodes.items() if m and i not in busy and -3 <= at - m["time"] <= SAMPLE_TTL
    }
    if job["kind"] == "research" and any(m and m.get("model") for m in nodes.values()):
        candidates = {i: m for i, m in candidates.items() if m.get("model")}
        if not candidates:
            return None  # Wait for a fresh, free model worker.
    scored = {i: m["score"] for i, m in candidates.items() if m["score"] is not None}
    if not scored:
        if 2 in candidates or not candidates:
            return 2
        return min(candidates)
    if min(scored.values()) >= 100:
        return None
    # Prefer the database host on a tie to avoid remote SQL. Use the idle
    # host for collection when its measured load is materially lower.
    best = min(scored, key=lambda i: (scored[i] + (0 if i == 2 else 2), i))
    return best


def pending(db, now):
    for table in ("strategy_jobs", "jobs"):
        if db.execute(
            f"""SELECT 1 FROM {table} WHERE (status='queued' AND available<=?)
                      OR (status='running' AND lease_until<?) LIMIT 1""",
            (now, now),
        ).fetchone():
            return True
    return False


def samples(db):
    # Read the three heartbeats in one round trip inside the same transaction.
    keys = tuple(f"dispatch:node:{n}" for n in WORKERS)
    rows = db.execute("SELECT `key`, value FROM meta WHERE `key` IN (?,?,?)", keys)
    values = {row[0]: st.load(row[1]) for row in rows}
    return {n: values.get(key) for n, key in zip(WORKERS, keys)}


def choose(db, now):
    nodes = samples(db)
    prepared = st.meta(db, READY)
    rows = db.execute("""SELECT id,kind,dkey,status,available,created_at,'jobs' AS queue
                         FROM jobs WHERE status IN ('running','queued')
                         UNION ALL SELECT id,kind,dkey,status,available,created_at,'strategy_jobs'
                         FROM strategy_jobs WHERE status IN ('running','queued')
                         ORDER BY created_at,id""").fetchall()
    busy = {st.meta(db, r["id"], 2) for r in rows if r["status"] == "running"}
    for r in rows:
        if r["status"] != "queued" or r["available"] > now:
            continue
        target = placement(r, nodes, busy, now, prepared)
        if target == st.node_id():
            st.put(db, r["id"], target)
            print(
                "claim",
                r["kind"],
                "node",
                target,
                "scores",
                [(nodes[n] or {}).get("score") for n in WORKERS],
                flush=True,
            )
            return r
        if target:
            busy.add(target)
    return None


def clear_bundle(db, ident):
    if st.meta(db, READY) == ident:
        db.execute("DELETE FROM meta WHERE `key` IN (?,?)", (READY, HANDOFF))
