"""Use a scoped, temporary copy of the registered policy to rebuild this or the prior study."""

import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def registered():
    reg = json.loads((HERE / "registration.json").read_bytes())
    raw = (HERE / "protocol.json").read_bytes()
    if sha(raw) != reg["protocol_sha256"]:
        raise ValueError("Holdout protocol SHA-256 differs")
    p = json.loads(raw)
    for rel, expected in p["prior_artifacts"].items():
        if sha((ROOT / rel).read_bytes()) != expected:
            raise ValueError("Prior frozen archive changed: " + rel)
    if (
        sha((HERE / "policy.zip").read_bytes()) != p["kernel_sha256"]
        or sha((HERE / "sessions.json").read_bytes()) != p["calendar_sha256"]
    ):
        raise ValueError("Registered policy or trading calendar differs")
    return p


def verify_release():
    path = HERE / "release.json"
    if path.is_file():
        for name, expected in json.loads(path.read_bytes())["sha256"].items():
            if sha((ROOT / name).read_bytes()) != expected:
                raise ValueError("Published holdout dependency or output changed: " + name)


@contextlib.contextmanager
def sealed():
    p = registered()
    with tempfile.TemporaryDirectory(prefix="investment-registered-policy-") as tmp:
        base = Path(tmp)
        with zipfile.ZipFile(HERE / "policy.zip") as z:
            if set(z.namelist()) != set(p["kernel_files"]):
                raise ValueError("Unexpected frozen file")
            for rel, expected in p["kernel_files"].items():
                data = z.read(rel)
                if sha(data) != expected:
                    raise ValueError("Frozen source mismatch: " + rel)
                if "/" not in rel:
                    (base / rel).write_bytes(data)
        (base / "archives").mkdir()
        (base / "archives/replay_v2").symlink_to(ROOT / "archives/replay_v2", target_is_directory=True)
        (base / "data").mkdir()
        (base / "data/strategy_replay_v2.json").symlink_to(ROOT / "data/strategy_replay_v2.json")
        yield base


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--verify-old", action="store_true")
    g.add_argument("--verify", action="store_true")
    g.add_argument("--build", action="store_true")
    args = ap.parse_args()
    if not args.verify_old:
        verify_release()
    with sealed() as tmp:
        if args.verify_old:
            command = ["-m", "strategy_replay", "--verify"]
        else:
            command = [str(HERE / "study.py"), "--build" if args.build else "--verify"]
        env = dict(os.environ, PYTHONPATH=str(tmp), PYTHONDONTWRITEBYTECODE="1")
        subprocess.run([sys.executable, "-B", *command], cwd=tmp, env=env, check=True)


if __name__ == "__main__":
    main()
