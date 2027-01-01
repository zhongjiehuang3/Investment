"""Read models for the five private Investment views. All live observations share one SQLite snapshot."""

import gzip
import json
from functools import lru_cache
from pathlib import Path

import adaptive_learning
import evidence_policy
import method_lab
import storage as st
import strategy
import strategy_book
import strategy_engine
import strategy_replay
import world_signals

ROOT = Path(__file__).resolve().parent
_INTERNAL = {
    "version",
    "policy_version",
    "calibration_version",
    "model_version",
    "shadow_version",
    "archived_by_rule",
    "rule",
    "rule_version",
    "fingerprints",
    "protocol_id",
}


def public_record(value):
    """Expose research and provenance. Original stored proposals retain all internal rule identities."""
    if isinstance(value, list):
        return [public_record(item) for item in value]
    if isinstance(value, dict):
        return {
            ("forward" if key == "forward_v2" else key): public_record(item)
            for key, item in value.items()
            if key not in _INTERNAL and not (key == "policy" and isinstance(item, str))
        }
    return value


def approval_token(version):
    return st.stamp_id(["review-model-state", version])


@lru_cache(maxsize=3)
def historical(name):
    if name not in {"holdout", "holdout_curves"}:
        raise ValueError("未知检验档案")
    path = ROOT / "data" / (name + ".json")
    try:
        return json.loads(path.read_bytes())
    except (OSError, ValueError):
        return {}


@lru_cache(maxsize=1)
def prior_curves():
    with gzip.open(ROOT / "archives/replay_v2/results.json.gz", "rt", encoding="utf-8") as f:
        period = next(row for row in json.load(f) if row["phase"] == "test")
    books = period["books"]
    days = books["full"]["dates"]
    return [
        {"date": day, **{k: b["equity"][i] for k, b in books.items()}} for i, day in enumerate(days)
    ]


def curve(db, key):
    if key == "forward":
        return {
            "basis": "USD",
            "rows": [
                dict(r)
                for r in db.execute(
                    "SELECT day AS date,equity AS full,spy_value AS spy_100,limited_value AS spy_70 FROM v2_forward_marks ORDER BY day"
                )
            ],
        }
    if key == "prior":
        return {"basis": "USD", "rows": prior_curves()}
    curves = historical("holdout_curves").get("cohorts", {})
    if key not in curves:
        raise KeyError(key)
    return {"basis": "USD", "rows": curves[key]}


def brief(phase):
    return {
        k: phase.get(k)
        for k in (
            "id",
            "start",
            "end",
            "session_count",
            "decision_count",
            "variants",
            "ablation",
            "calibration",
            "operating_validation",
        )
    }


def view(db, model_configured):
    now = strategy.now()
    current = strategy.view(db, st.meta(db, "strategy_latest"), now)
    ledger = strategy_book.ledger(db, strategy.current_day(db, now))
    forward = strategy_book.forward_report(db)
    validation = adaptive_learning.context(db, now)
    measured = {
        k: validation.get(k)
        for k in (
            "status",
            "summary",
            "count",
            "matured",
            "archived_count",
            "archived_matured",
            "cohorts",
            "validation",
            "monitor",
            "activation_metrics",
            "audit",
            "rows",
        )
    }
    measured["can_withdraw"] = bool(
        validation.get("model_version") or validation.get("shadow_version")
    )
    measured["review_token"] = approval_token(validation["version"])
    measured["operating"] = evidence_policy.stats(db, now)
    jobs = [
        st.job_dict(row)
        for row in db.execute("""SELECT * FROM (
        SELECT * FROM jobs UNION ALL SELECT * FROM strategy_jobs) AS combined_jobs
        ORDER BY created_at DESC,id DESC LIMIT 30""")
    ]
    history = []
    for row in db.execute(
        """SELECT d.id,d.created,d.as_of,d.payload,r.status FROM strategy_decisions d
        LEFT JOIN strategy_reviews r ON r.decision_id=d.id ORDER BY d.rowid DESC LIMIT 40"""
    ):
        stored = st.load(row["payload"])
        history.append(
            {
                "id": row["id"],
                "created": row["created"],
                "as_of": row["as_of"],
                "status": row["status"]
                or (current["status"] if current["id"] == row["id"] else "superseded"),
                "action": stored["action"],
                "summary": stored["summary"],
            }
        )
    heartbeat = st.meta(db, st.heartbeat_key())
    heartbeat_time = strategy_engine.date_utc(heartbeat)
    if heartbeat_time:
        heartbeat_age_seconds = (now - heartbeat_time).total_seconds()
    else:
        heartbeat_age_seconds = None
    prior_replay = strategy_replay.report()
    holdout = historical("holdout")
    financial_checked = st.meta(db, "financial_checked")
    market_checked = st.meta(db, "market_checked")
    return public_record(
        dict(
            as_of=strategy_engine.iso(now),
            latest=current,
            book=ledger,
            forward=forward,
            history=history,
            settings=strategy.settings(db, now),
            research_settings=st.meta(db, "settings", st.DEFAULTS),
            opportunities=strategy.opportunities(db),
            calibration=measured,
            methods=method_lab.report(db, now),
            world=world_signals.dashboard(db, when=now),
            jobs=jobs,
            validation={
                "prior": [brief(x) for x in prior_replay.get("phases", []) if x["id"] == "test"],
                "prior_sources": prior_replay.get("source_urls", []),
                "prior_limits": prior_replay.get("limitations", []),
                "holdout": holdout,
                "seen_before": bool(prior_replay.get("phases")),
            },
            snapshots=st.snapshot_list(db),
            archive={
                "manual_trades": db.execute("SELECT count(*) FROM trades").fetchone()[0],
                "strategy_snapshots": db.execute(
                    "SELECT count(*) FROM strategy_decisions"
                ).fetchone()[0],
            },
            runtime={
                "heartbeat": heartbeat,
                "worker": (
                    "ready"
                    if heartbeat_age_seconds is not None and -30 <= heartbeat_age_seconds <= 420
                    else ("stale" if heartbeat else "missing")
                ),
                "model": "configured" if model_configured else "unconfigured",
                "financial_checked": financial_checked,
                "market_checked": market_checked,
            },
        )
    )
