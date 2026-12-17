"""From the project checkout, stage explicitly selected release files over SSH."""

import argparse
import hashlib
import io
from pathlib import Path
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument("destination", help="Verified SSH destination for either application server")
p.add_argument("--socket", help="Existing SSH control socket or path pattern")
p.add_argument("--identity", help="Path to an SSH identity file")
p.add_argument("--known-hosts", help="Path to pinned SSH host keys")
p.add_argument("--stage-only", action="store_true", help="Upload the release without activating it")
args = p.parse_args()
files = [
    ROOT / f
    for f in [
        "server.py",
        "workbench.py",
        "world_signals.py",
        "method_lab.py",
        "storage.py",
        "mysql_store.py",
        "decision_sources.py",
        "strategy.py",
        "strategy_book.py",
        "strategy_engine.py",
        "strategy_learning.py",
        "strategy_v2.py",
        "adaptive_learning.py",
        "evidence_policy.py",
        "opportunity_sources.py",
        "strategy_replay.py",
        "research_sources.py",
        "discovery.py",
        "market.py",
        "portfolio.py",
        "finance.py",
        "worker.py",
        "dispatch_load.py",
        "manage.py",
        "requirements.txt",
        "OPERATIONS.md",
        "OPERATIONS.zh-CN.md",
        "README.md",
        "README.zh-CN.md",
        "verification/operations/independent.py",
        "verification/operations/method_experiment.py",
        "verification/operations/restore_drill.py",
    ]
]
# Package only application assets. Operator keys, databases, captures and local
# environment files may live beside the repository and never enter a release.
files.extend(
    ROOT / "data" / f
    for f in (
        "apple.json",
        "apple_research.json",
        "market.json",
        "decision_seed.json",
        "decision_seed_v1.json",
        "decision_universe.json",
        "strategy_replay_v2.json",
        "world_seed.json",
        "holdout.json",
        "holdout_curves.json",
    )
)
holdout = ROOT / "archives/holdout_2025"
files.extend(path for path in sorted(holdout.rglob("*")) if path.is_file() and not path.is_symlink()
             and "__pycache__" not in path.parts and path.suffix in {".py", ".json", ".gz", ".zip", ".md"})
archive_root = ROOT / "archives/replay_v2"
files.extend(
    archive_root / f
    for f in (
        "manifest.json",
        "protocol.json",
        "sessions.json",
        "statement_bindings.json",
        "results.json.gz",
        "fetch.py",
        "check_examples.py",
        "examples.json",
        "notices-manifest.json",
        "fetch_results_notices.py",
        "README.md",
    )
)
for sym in ("AMGN", "CRM", "HON", "PFE", "RTX", "XOM", "SPY"):
    files.append(archive_root / f"market-{sym}.json.gz")
    if sym != "SPY":
        files.append(archive_root / f"sec-{sym}.json.gz")
        files.append(archive_root / f"notices-{sym}.json.gz")
files.extend(
    f for f in sorted((ROOT / "static").iterdir()) if f.suffix in {".html", ".js", ".css", ".svg", ".woff2"}
)
files.extend(
    ROOT / "ops" / f
    for f in (
        "install-primary",
        "install-tomcat",
        "investment-admin",
        "nginx.py",
        "health.py",
        "prune-db-link-runtime.py",
        "deploy.py",
        "prune-releases",
    )
)
files.extend(ROOT / "ops/tomcat" / name for name in ("InvestmentServlet.java", "bridge.py", "host.xml", "web.xml"))
files.extend(
    f for f in sorted((ROOT / "ops/systemd").glob("investment-*")) if f.suffix in {".service", ".timer", ".socket"}
    and not f.name.startswith(("investment-backup.", "investment-replica."))
)
files.extend(sorted((ROOT / "tests").glob("test_*.py")))
digest = hashlib.sha256()
archive = io.BytesIO()
with tarfile.open(fileobj=archive, mode="w:gz") as tf:
    for file in files:
        rel = file.relative_to(ROOT).as_posix()
        content = file.read_bytes()
        digest.update(rel.encode() + b"\0" + content + b"\0")
        info = tarfile.TarInfo(rel)
        info.mode = (
            0o755
            if file.name
            in ("install-primary", "install-tomcat", "investment-admin", "prune-releases")
            else 0o644
        )
        info.size = len(content)
        tf.addfile(info, io.BytesIO(content))
release = digest.hexdigest()[:16]
dest = "/opt/investment/releases/" + release
ssh = ["ssh", "-o", "StrictHostKeyChecking=yes", "-o", "BatchMode=yes"]
if args.socket:
    ssh += ["-S", args.socket]
if args.identity:
    ssh += ["-o", "IdentitiesOnly=yes", "-i", args.identity]
if args.known_hosts:
    ssh += ["-o", f"UserKnownHostsFile={args.known_hosts}"]
# An interrupted extraction is invisible to the running release. Reuse only complete immutable releases.
command = f"""set -eu
sudo install -d -m 0755 /opt/investment/releases
stage=$(sudo mktemp -d /opt/investment/releases/.incoming-XXXXXXXXXX)
sudo chmod 0755 "$stage"
sudo tar --no-same-owner -xzf - -C "$stage"
if ! sudo test -d {dest}; then sudo mv -T "$stage" {dest}; else sudo rm -r -- "$stage"; fi"""
if not args.stage_only:
    command += f"\nsudo /bin/bash {dest}/ops/install-primary"
subprocess.run(ssh + [args.destination, command], input=archive.getvalue(), check=True)
print("Release", release)
