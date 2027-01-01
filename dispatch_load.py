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
    sample_time = dt.datetime.fromisoformat(data["sampledAt"].replace("Z", "+00:00")).timestamp()
    if not -3 <= now - sample_time <= 12:
        raise ValueError("stale sample")
    cpu, memory_stats = data["cpu"], data["memory"]
    cpu_pct = float(cpu["usedPercent"])
    available_mib = float(memory_stats["availableBytes"]) / (1024 * 1024)
    memory_pct = float(memory_stats["usedPercent"])
    if not (0 <= cpu_pct <= 100 and 0 <= memory_pct <= 100 and 0 <= available_mib):
        raise ValueError("bad sample")
    load_pct = min(100, 100 * float(cpu["load1"]) / max(1, int(cpu["cores"])))
    if "services" in data:
        services = data["services"]
    else:
        services = {}
    pressure = float(services.get("pressure", {}).get("some") or 0)
    state = services.get("assessment", {}).get("state")
    score = 0.40 * cpu_pct + 0.20 * load_pct + 0.40 * memory_pct + min(25, 2 * pressure)
    if available_mib < 180 or state == "critical" or pressure >= 10:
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
    busy = {st.meta(db, job["id"], 2) for job in rows if job["status"] == "running"}
    for job in rows:
        if job["status"] != "queued" or job["available"] > now:
            continue
        target = placement(job, nodes, busy, now, prepared)
        if target == st.node_id():
            st.put(db, job["id"], target)
            print(
                "claim",
                job["kind"],
                "node",
                target,
                "scores",
                [(nodes[n] or {}).get("score") for n in WORKERS],
                flush=True,
            )
            return job
        if target:
            busy.add(target)
    return None


def clear_bundle(db, ident):
    if st.meta(db, READY) == ident:
        db.execute("DELETE FROM meta WHERE `key` IN (?,?)", (READY, HANDOFF))
