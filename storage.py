import contextlib
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import secrets
import sqlite3
from urllib.parse import urlsplit

from finance import Invalid
import market
from research_sources import load_apple

ROOT = Path(__file__).resolve().parent
DEFAULTS = dict(enabled=False, scope="AAPL", interval_hours=24, daily_limit=2, model_daily_limit=0)
CAPITAL = 100000.0
RESEARCH_STAGES = ["拆解问题", "核验资料", "分析商业机制", "寻找反证", "计算估值", "保存研究记录"]
MARKET_STAGES = ["确认数据范围", "获取共同交易日", "核对价格口径", "更新账本"]
DISCOVERY_STAGES = ["拆解问题", "匹配发行人", "核对申报索引", "保存研究线索"]


def path():
    return Path(os.environ.get("INV_DB", str(ROOT / ".local" / "investment.sqlite")))


def node_id():
    node = os.environ.get("INV_NODE_ID", "2")
    if node not in ("1", "2", "4"):
        raise RuntimeError("Invalid Investment node ID")
    return int(node)


def heartbeat_key():
    return f"worker_heartbeat:{node_id()}" if node_id() in (1, 4) else "worker_heartbeat"


def utc():
    return market.now()


def uid():
    return secrets.token_hex(12)


def dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def load(value):
    return json.loads(value)


def stamp_id(value):
    return hashlib.sha256(dump(value).encode()).hexdigest()


def text_field(value, label, limit=2000, required=True):
    if not isinstance(value, str) or len(value.strip()) > limit or required and not value.strip():
        raise Invalid(f"请检查{label}（上限 {limit} 字）")
    return value.strip()


def link(value, required=False):
    value = text_field(value or "", "来源链接", 2000, required)
    if not value:
        return ""
    u = urlsplit(value)
    if u.scheme != "https" or not u.hostname or u.username or u.password or any(c.isspace() for c in value):
        raise Invalid("来源须为完整 HTTPS 链接")
    host = u.hostname.lower().rstrip(".")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if (
        ip is not None
        and not ip.is_global
        or ip is None
        and ("." not in host or host.endswith((".localhost", ".local", ".internal", ".home.arpa")))
    ):
        raise Invalid("资料来源须指向公开站点")
    return value


@contextlib.contextmanager
def session(write=False):
    if mysql_config := os.environ.get("INV_MYSQL_CONFIG"):
        import mysql_store

        with mysql_store.session(mysql_config, write) as db:
            yield db
        return
    if os.environ.get("INV_NODE_ID"):
        raise RuntimeError("A deployed Investment node requires MySQL configuration")
    db = sqlite3.connect(path(), timeout=12, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS datasets(id TEXT PRIMARY KEY, data TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users(username TEXT PRIMARY KEY, salt TEXT NOT NULL, hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, username TEXT NOT NULL REFERENCES users(username), csrf TEXT NOT NULL, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS failures(bucket TEXT PRIMARY KEY, since REAL NOT NULL, count INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS hypotheses(id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notes(id TEXT PRIMARY KEY, query TEXT NOT NULL, text TEXT NOT NULL, source_url TEXT NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS snapshots(id TEXT PRIMARY KEY, title TEXT NOT NULL, reason TEXT NOT NULL, judgment TEXT NOT NULL, created_at TEXT NOT NULL,
 dataset_id TEXT NOT NULL REFERENCES datasets(id), price REAL, inputs TEXT NOT NULL, payload TEXT NOT NULL, signature TEXT NOT NULL UNIQUE);
CREATE TRIGGER IF NOT EXISTS immutable_snapshot BEFORE UPDATE ON snapshots BEGIN SELECT RAISE(ABORT, 'immutable snapshot'); END;
CREATE TRIGGER IF NOT EXISTS nodelete_snapshot BEFORE DELETE ON snapshots BEGIN SELECT RAISE(ABORT, 'immutable snapshot'); END;
CREATE TABLE IF NOT EXISTS reviews(id TEXT PRIMARY KEY, snapshot_id TEXT NOT NULL REFERENCES snapshots(id), hypothesis_id TEXT NOT NULL,
 actual TEXT NOT NULL,outcome TEXT NOT NULL,source_url TEXT NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, kind TEXT NOT NULL, query TEXT NOT NULL, dkey TEXT NOT NULL, status TEXT NOT NULL,
 stage INTEGER NOT NULL, attempts INTEGER NOT NULL, message TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 available REAL NOT NULL, lease TEXT, lease_until REAL, output TEXT NOT NULL DEFAULT '{}', automatic INTEGER NOT NULL DEFAULT 0);
CREATE UNIQUE INDEX IF NOT EXISTS active_job ON jobs(dkey) WHERE status IN ('queued','running');
CREATE INDEX IF NOT EXISTS next_job ON jobs(status,available);
CREATE TABLE IF NOT EXISTS model_usage(day TEXT PRIMARY KEY, calls INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS changes(id TEXT PRIMARY KEY,title TEXT NOT NULL,detail TEXT NOT NULL,at TEXT NOT NULL,source_id TEXT);
CREATE TABLE IF NOT EXISTS bars(symbol TEXT NOT NULL, date TEXT NOT NULL, price REAL NOT NULL CHECK(price>0), adjusted REAL NOT NULL CHECK(adjusted>0),
 split REAL NOT NULL CHECK(split>0), PRIMARY KEY(symbol,date));
CREATE TABLE IF NOT EXISTS trades(id TEXT PRIMARY KEY,side TEXT NOT NULL,quantity INTEGER NOT NULL,fee REAL NOT NULL,snapshot_id TEXT NOT NULL REFERENCES snapshots(id),
 quote_id TEXT NOT NULL, status TEXT NOT NULL,requested_at TEXT NOT NULL,executed_at TEXT,price REAL,reason TEXT NOT NULL,idem TEXT NOT NULL UNIQUE);
CREATE INDEX IF NOT EXISTS fills ON trades(status,executed_at);
PRAGMA user_version=1;
COMMIT;
"""


def meta(db, key, default=None):
    row = db.execute("SELECT value FROM meta WHERE `key`=?", (key,)).fetchone()
    return load(row[0]) if row else default


def put(db, key, value):
    db.execute(
        "INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, dump(value))
    )


def store_company(db, c):
    prior = meta(db, "company")
    fingerprint = c["source_fingerprint"]
    prior_row = db.execute("SELECT data FROM datasets WHERE id=?", (prior,)).fetchone() if prior else None
    changed = not prior_row or load(prior_row[0])["source_fingerprint"] != fingerprint
    # Separate an observation (including its source and time) from an economic change.
    edition = stamp_id(c)
    db.execute("INSERT OR IGNORE INTO datasets VALUES(?,?,?)", (edition, dump(c), utc()))
    put(db, "company", edition)
    put(db, "financial_checked", c["retrieved_at"])
    put(db, "financial_warnings", c.get("warnings", []))
    if changed:
        row = c["years"][-1]
        change(
            db,
            "已核验 Apple 年度申报",
            f"最新财年 FY{row['year']}，记录 {len(c['years'])} 个年度及逐项来源。",
            row["source_id"],
        )
    return changed


def company(db, dataset=None, custom=True):
    row = db.execute("SELECT data FROM datasets WHERE id=?", (dataset or meta(db, "company"),)).fetchone()
    c = load(row[0])
    c["dataset_id"] = dataset or meta(db, "company")
    if custom:
        c["retrieved_at"] = meta(db, "financial_checked", c["retrieved_at"])
        c["warnings"] = meta(db, "financial_warnings", c.get("warnings", []))
        for line in db.execute("SELECT data FROM hypotheses ORDER BY rowid"):
            h = load(line[0])
            c["hypotheses"].append(h)
            if h.get("user_source"):
                c["sources"][h["id"]] = h["user_source"]
    return c


def change(db, title, detail, source_id=None):
    db.execute("INSERT INTO changes VALUES(?,?,?,?,?)", (uid(), title, detail, utc(), source_id))


def import_market(db, data):
    for sym in market.SYMBOLS:
        db.executemany(
            "INSERT INTO bars VALUES(?,?,?,?,?) ON CONFLICT(symbol,date) DO UPDATE SET price=excluded.price,adjusted=excluded.adjusted,split=excluded.split",
            ((sym, *r) for r in data["series"][sym]),
        )
    put(db, "market_checked", data["retrieved_at"])


def schema_version(db):
    if os.environ.get("INV_MYSQL_CONFIG"):
        row = db.execute("SELECT version FROM investment_schema WHERE id=1").fetchone()
        return row[0] if row else 0
    return db.execute("PRAGMA user_version").fetchone()[0]


def initialize():
    import strategy

    if os.environ.get("INV_MYSQL_CONFIG"):
        with session() as db:
            if schema_version(db) != 1 or not meta(db, "company"):
                raise RuntimeError("Investment 的 MySQL 数据迁移尚未通过验证。")
        return
    if os.environ.get("INV_NODE_ID"):
        raise RuntimeError("A deployed Investment node requires MySQL configuration")
    filepath = path()
    filepath.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    db = sqlite3.connect(filepath, timeout=15)
    try:
        db.execute("PRAGMA journal_mode=WAL")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > 1:
            raise RuntimeError("数据库版本高于发行版，请使用匹配的版本。")
        if version < 1:
            db.executescript(SCHEMA)
    finally:
        db.close()
    with session(True) as db:
        if not meta(db, "company"):
            store_company(db, load_apple())
            put(db, "inception", utc())
            put(db, "settings", DEFAULTS)
        if not meta(db, "market_checked") and (ROOT / "data/market.json").is_file():
            import_market(db, load((ROOT / "data/market.json").read_text()))
        strategy.initialize(db)


def normalize_query(q):
    return " ".join(q.casefold().split())


def assign_job(db, ident, automatic):
    # Initial affinity for legacy workers. Dynamic workers replace this in
    # the same guarded transaction that grants their lease.
    if not automatic and node_id() in (1, 4):
        put(db, ident, node_id())


def enqueue(db, query, kind=None, auto=False):
    query = text_field(query, "研究问题或代码", 240)
    if kind == "strategy":
        import strategy

        return strategy.enqueue(db, auto)
    norm = normalize_query(query)
    if kind not in ("research", "market", "discovery", None):
        raise Invalid("任务类型无效")
    if kind != "market":
        import re

        is_apple = "苹果" in norm or re.search(r"\b(apple|aapl)\b", norm) is not None
        kind = "research" if is_apple else "discovery"
    key = kind + ":" + (norm if kind != "market" else "AAPL+SPY")
    row = db.execute("SELECT id FROM jobs WHERE dkey=? AND status IN ('queued','running')", (key,)).fetchone()
    if row:
        return row[0]
    if db.execute("SELECT count(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0] >= 24:
        raise Invalid("任务队列已满，请先处理已有任务")
    ident, date = uid(), utc()
    db.execute(
        "INSERT INTO jobs(id,kind,query,dkey,status,stage,attempts,message,created_at,updated_at,available,automatic) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (ident, kind, query, key, "queued", 0, 0, "等待后台领取", date, date, 0, int(auto)),
    )
    assign_job(db, ident, auto)
    return ident


def stages(kind):
    if kind == "strategy":
        from strategy import STAGES

        return STAGES
    return {"research": RESEARCH_STAGES, "discovery": DISCOVERY_STAGES, "market": MARKET_STAGES}[kind]


def job_dict(row):
    j = dict(row)
    labels = stages(j["kind"])
    j["steps"] = [
        {
            "label": label,
            "status": "done"
            if i < j["stage"]
            else "running"
            if i == j["stage"] and j["status"] == "running"
            else "pending",
        }
        for i, label in enumerate(labels)
    ]
    j.update(load(j.pop("output")))
    for k in ("dkey", "lease", "lease_until", "available"):
        j.pop(k, None)
    return j


def snapshot_list(db):
    rows = db.execute(
        "SELECT id,title,reason,judgment,created_at,price,inputs,dataset_id FROM snapshots ORDER BY rowid DESC"
    )
    return [{**dict(r), "inputs": load(r["inputs"]), "company_ticker": "AAPL"} for r in rows]


def snapshot(db, payload, c, v):
    title = text_field(payload.get("title"), "快照标题", 140)
    reason = text_field(payload.get("reason") or "保存当前研究口径", "版本原因", 1500)
    opinion = text_field(payload.get("judgment") or "暂不形成投资结论", "判断", 3000)
    notes = [
        dict(r)
        for r in db.execute("SELECT * FROM notes ORDER BY rowid")
        if "苹果" in r["query"] or "aapl" in r["query"].lower() or "apple" in r["query"].lower()
    ]
    content = {
        "model_version": "fcff-1",
        "company": c,
        "valuation": v,
        "notes": notes,
        "judgment": opinion,
        "reason": reason,
    }
    ref = payload.get("_reference")
    content["reference"] = ref
    signature = stamp_id([c["dataset_id"], c["hypotheses"], notes, title, reason, opinion, v["inputs"], ref])
    found = db.execute("SELECT id FROM snapshots WHERE signature=?", (signature,)).fetchone()
    if found:
        return found[0]
    ident = uid()
    db.execute(
        "INSERT INTO snapshots VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            ident,
            title,
            reason,
            opinion,
            utc(),
            c["dataset_id"],
            v["base"]["price"] if v["base"] else None,
            dump(v["inputs"]),
            dump(content),
            signature,
        ),
    )
    change(db, "已保存研究快照", title, c["years"][-1]["source_id"])
    return ident
