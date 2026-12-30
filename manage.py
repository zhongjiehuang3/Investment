"""Private operator commands. All state operations target INV_DB."""

import argparse
import datetime as dt
import getpass
import os
from pathlib import Path
import sqlite3
import sys
import tempfile

import storage as st


def verify(p):
    db = sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        if (
            db.execute("PRAGMA quick_check").fetchone() != ("ok",)
            or db.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise RuntimeError("备份完整性检查失败")
        if db.execute("PRAGMA user_version").fetchone()[0] != 1:
            raise RuntimeError("备份版本不兼容")
        counts = {
            t: db.execute("SELECT count(*) FROM " + t).fetchone()[0]
            for t in ("datasets", "snapshots", "jobs", "bars", "trades", "reviews")
        }
        if db.execute(
            "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='strategy_decisions'"
        ).fetchone():
            for table in (
                "strategy_editions",
                "strategy_decisions",
                "strategy_reviews",
                "strategy_jobs",
                "strategy_orders",
                "strategy_marks",
                "strategy_forecasts",
                "strategy_outcomes",
            ):
                counts[table] = db.execute("SELECT count(*) FROM " + table).fetchone()[0]
        if db.execute(
            "SELECT 1 FROM meta WHERE key='decision_policy_schema' AND value='2'"
        ).fetchone():
            for table in (
                "adaptive_decisions",
                "adaptive_forecasts",
                "adaptive_publications",
                "adaptive_endpoints",
                "adaptive_attempts",
                "adaptive_outcomes",
                "adaptive_guesses",
                "adaptive_prices",
                "adaptive_cohorts",
                "adaptive_models",
                "adaptive_events",
                "operating_hypotheses",
                "operating_checks",
                "v2_forward_marks",
                "strategy_execution_opens",
            ):
                counts[table] = db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
        for (name,) in db.execute("""SELECT name FROM sqlite_schema WHERE type='table'
                                  AND (name GLOB 'world_*' OR name GLOB 'method_*' OR name GLOB 'shadow_*')"""):
            quoted = name.replace('"', '""')
            counts[name] = db.execute(f'SELECT COUNT(*) FROM "{quoted}"').fetchone()[0]
        if not counts["datasets"]:
            raise RuntimeError("备份缺少研究资料")
        return counts
    finally:
        db.close()


def copydb(source, target):
    original = sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True, timeout=15)
    dest = sqlite3.connect(target)
    try:
        original.backup(dest, pages=256, sleep=0.05)
        dest.execute("PRAGMA journal_mode=DELETE")
    finally:
        original.close()
        dest.close()


def backup(directory):
    directory.mkdir(parents=True, exist_ok=True, mode=0o750)
    name = dt.datetime.now(dt.timezone.utc).strftime("investment-%Y%m%dT%H%M%S%fZ.sqlite")
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".backup-")
    os.close(fd)
    p = Path(tmp)
    try:
        if config := os.environ.get("INV_MYSQL_CONFIG"):
            from mysql_store import project_backup

            template = Path(os.environ.get("INV_SQLITE_TEMPLATE", str(st.path())))
            project_backup(config, template, p)
        else:
            copydb(st.path(), p)
        with sqlite3.connect(p) as copied:
            st.put(copied, "backup_created_utc", st.utc())
        copied.close()
        counts = verify(p)
        dest = directory / name
        os.chmod(p, 0o640)
        os.replace(p, dest)
        alias = directory / (".latest-" + st.uid())
        alias.symlink_to(name)
        os.replace(alias, directory / "latest.sqlite")
        print(name, counts)
    finally:
        p.unlink(missing_ok=True)


def restore(source, target):
    if target.exists() or any(Path(str(target) + s).exists() for s in ("-wal", "-shm")):
        raise SystemExit("恢复目标须为新路径。先停止服务并保留现有数据库及 WAL。")
    expected = verify(source)
    target.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        recovered = Path(tmp) / "verified.sqlite"
        copydb(source, recovered)
        if verify(recovered) != expected:
            raise RuntimeError("恢复后的记录计数不匹配")
        os.chmod(recovered, 0o600)
        # Atomic and exclusive, even if another process creates target during restore.
        os.link(recovered, target)
    print("Restored", expected)


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("init")
    sub.add_parser("hold-legacy-approvals")
    pw = sub.add_parser("passwd")
    pw.add_argument("--stdin", action="store_true")
    pw.add_argument("--username", help="更新或初始化私人工作区的登录名")
    b = sub.add_parser("backup")
    b.add_argument("directory", type=Path)
    r = sub.add_parser("restore")
    r.add_argument("source", type=Path)
    r.add_argument("target", type=Path)
    v = sub.add_parser("verify")
    v.add_argument("source", type=Path)
    args = p.parse_args()
    if args.action == "init":
        st.initialize()
        print("Database and paper decision schema ready")
    elif args.action == "hold-legacy-approvals":
        with st.session(True) as db:
            rows = db.execute(
                "SELECT DISTINCT decision_id FROM strategy_orders WHERE status='pending'"
            ).fetchall()
            for row in rows:
                p = st.load(
                    db.execute("SELECT payload FROM strategy_decisions WHERE id=?", row).fetchone()[
                        0
                    ]
                )
                if p.get("policy", {}).get("period_sessions") == 63:
                    db.execute(
                        "UPDATE strategy_orders SET status='cancelled',reason='发行版回滚，需按原政策恢复后重新审批' WHERE decision_id=? AND status='pending'",
                        row,
                    )
            if not os.environ.get("INV_MYSQL_CONFIG"):
                db.execute("""CREATE TRIGGER IF NOT EXISTS rollback_release_paper_hold BEFORE INSERT ON strategy_reviews
                   WHEN NEW.status='approved' BEGIN SELECT RAISE(ABORT,'paper approvals held during release rollback'); END""")
            from strategy import APPROVAL_GATE

            st.put(db, "paper_approval_hold_until", APPROVAL_GATE)
        print("Paper account held for release rollback")
    elif args.action == "passwd":
        import server

        secret = (
            sys.stdin.readline().rstrip("\r\n")
            if args.stdin
            else getpass.getpass("新的网站密码（至少 10 个字符）: ")
        )
        if not args.stdin and secret != getpass.getpass("再次输入: "):
            raise SystemExit("输入不一致")
        with st.session(True) as db:
            server.password(db, secret, args.username)
        print("Private website credentials updated; previous sessions expired")
    elif args.action == "backup":
        backup(args.directory)
    elif args.action == "verify":
        print("Verified", verify(args.source))
    else:
        restore(args.source, args.target)


if __name__ == "__main__":
    main()
