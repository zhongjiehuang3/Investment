"""Verify the two explicitly configured Investment hosts using existing SSH sessions."""

import argparse
import json
from pathlib import Path
import subprocess
import time

parser = argparse.ArgumentParser()
parser.add_argument("--primary", required=True)
parser.add_argument("--edge", required=True)
parser.add_argument("--primary-socket", required=True)
parser.add_argument("--edge-socket", required=True)
parser.add_argument("--restart", action="store_true")
arg = parser.parse_args()
dest = (arg.primary, arg.primary_socket)
edge = (arg.edge, arg.edge_socket)


def ssh(target, command, stdin=None):
    return subprocess.run(
        [
            "ssh",
            "-S",
            target[1],
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=yes",
            target[0],
            command,
        ],
        input=stdin,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


snapshot = """import json,sqlite3
from pathlib import Path
db=sqlite3.connect('file:/var/lib/investment/investment.sqlite?mode=ro',uri=True)
counts={t:db.execute('SELECT COUNT(*) FROM '+t).fetchone()[0] for t in ('strategy_editions','strategy_decisions','strategy_orders','strategy_reviews','adaptive_forecasts','adaptive_outcomes','operating_hypotheses','operating_checks','snapshots','method_cases','method_views','method_actual','method_trials','method_events','world_observations','world_hypotheses','world_checks')}
m={k:json.loads(v) for k,v in db.execute("SELECT key,value FROM meta WHERE key IN ('strategy_cash','strategy_latest','deployed_paper_policy')")}
print(json.dumps(dict(release=Path('/opt/investment/current').resolve().name,counts=counts,meta=m,jobs=[list(r) for r in db.execute('SELECT id,status,attempts FROM strategy_jobs ORDER BY id')])))
"""
before = json.loads(ssh(dest, "sudo /usr/bin/python3 -", snapshot))
if arg.restart:
    assert not any(row[1] in ("running", "queued") for row in before["jobs"])
    ssh(dest, "sudo systemctl restart investment-wsgi investment-worker")
for _ in range(16):
    try:
        ssh(
            dest,
            "systemctl is-active --quiet investment-wsgi && systemctl is-active --quiet investment-worker && sudo systemctl start investment-health.service",
        )
        break
    except subprocess.CalledProcessError:
        time.sleep(1)
else:
    raise RuntimeError("Project health check timed out")
after = json.loads(ssh(dest, "sudo /usr/bin/python3 -", snapshot))
assert before == after
ssh(dest, "sudo systemctl start investment-backup.service")
drill_raw = ssh(
    dest,
    "sudo env PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 /opt/investment/current/verification/operations/restore_drill.py",
)
drill = json.loads(drill_raw.splitlines()[-1])
assert drill["restore_equal"] and drill["old_approval_blocked"]
primary_hash = ssh(dest, "sudo sha256sum /var/backups/investment/latest.sqlite").split()[0]
ssh(edge, "systemctl start investment-replica.service")
replica_hash = ssh(edge, "sha256sum /var/backups/investment-replica/latest.sqlite").split()[0]
assert primary_hash == replica_hash
status = dict(
    primary=after,
    restart_exercised=arg.restart,
    restart_preserved=True,
    backup_sha256=primary_hash,
    replica_matches=True,
    restore=drill,
    web_and_worker_healthy=True,
    primary_timers=ssh(
        dest, "systemctl is-active investment-health.timer investment-backup.timer"
    ).splitlines(),
    edge_services=ssh(edge, "systemctl is-active nginx investment-replica.timer").splitlines(),
)
print(json.dumps(status, ensure_ascii=False, indent=2))
