"""Independently score three controlled forward experiments from raw opens/closes and frozen opinions."""

import argparse
from collections import defaultdict
from contextlib import closing
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
from statistics import mean, median
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tests.test_method_lab import MethodLab


def fraction(value):
    return Decimal(str(value))


def experiment(future_move, previous):
    case = MethodLab()
    case.setUp()
    try:
        for i in range(16):
            case.window(i, actual=0.1837 if i < 8 else future_move)
        db = case.db
        method, reference, fit, expression = db.execute(
            "SELECT method,reference,fit,grammar FROM method_trials ORDER BY created LIMIT 1"
        ).fetchone()
        control = json.loads(fit)["synthesis"]["fixed_control"]
        cost = Decimal("0.0013")
        residuals = defaultdict(list)
        by_period = defaultdict(list)
        for group, key, raw, opening, close, spy_open, spy_close in db.execute(
            """SELECT c.cohort,c.id,c.features,a.stock_open,a.stock_close,a.spy_open,a.spy_close
            FROM method_cases c JOIN method_actual a ON c.id=a.case_id ORDER BY c.cohort,c.symbol"""
        ):
            actual = (
                fraction(close) / fraction(opening)
                - fraction(spy_close) / fraction(spy_open)
                - cost
            )
            baseline = fraction(json.loads(raw)["evidence"]) - cost
            views = dict(
                db.execute(
                    "SELECT method,gross FROM method_views WHERE case_id=?", (key,)
                )
            )
            if group <= 8:
                assert method not in views
                residuals[group].append(actual - baseline)
            else:
                by_period[group].append((actual, baseline, views))
        bp = round(10000 * median(median(values) for values in residuals.values()))
        assert bp == 237 and json.loads(expression) == ["offset", "evidence", bp]
        controls = {
            "incumbent": reference,
            "SPY_parity": "parity",
            "locked_fixed": control,
        }
        wins = {name: 0 for name in controls}
        errors = []
        for entries in by_period.values():
            predicted = [fraction(v[method]) - cost for _, _, v in entries]
            assert all(
                abs(p - (baseline + fraction(bp) / 10000)) < Decimal("1e-12")
                for p, (_, baseline, _) in zip(predicted, entries)
            )
            loss = mean(
                abs(p - actual) for p, (actual, _, _) in zip(predicted, entries)
            )
            for name, identifier in controls.items():
                other = mean(
                    abs(fraction(v[identifier]) - cost - actual)
                    for actual, _, v in entries
                )
                wins[name] += int(loss < other)
            errors.append(loss)
        kind, payload = db.execute(
            "SELECT kind,detail FROM method_events ORDER BY id DESC LIMIT 1"
        ).fetchone()
        report = json.loads(payload)
        assert (
            report["wins"],
            report["parity_wins"],
            report["fixed_control"]["wins"],
        ) == tuple(wins.values())
        assert abs(fraction(report["mae"]) - mean(errors)) < Decimal("1e-12")
        previous_verified = None
        if previous:
            with tempfile.TemporaryDirectory(
                prefix="investment-shadow-read-"
            ) as folder:
                saved = Path(folder) / "isolated.sqlite"
                with closing(sqlite3.connect(saved)) as target:
                    db.backup(target)
                stamp = db.execute("SELECT max(known) FROM method_actual").fetchone()[0]
                code = """import datetime,json,sqlite3,sys
from contextlib import closing
from pathlib import Path
import method_lab
with closing(sqlite3.connect(Path(sys.argv[1]).as_uri()+'?mode=ro',uri=True)) as db:
    report=method_lab.report(db,datetime.datetime.fromisoformat(sys.argv[2].replace('Z','+00:00')))
    print(json.dumps([report['audit'][-1]['kind'],report['competition']['applies_to_orders'],report['competition']['validation']['fixed_control']['wins']]))
"""
                previous_values = json.loads(
                    subprocess.check_output(
                        [sys.executable, "-B", "-c", code, str(saved), stamp],
                        cwd=previous,
                        text=True,
                    )
                )
                assert previous_values == [kind, False, wins["locked_fixed"]]
                previous_verified = True
        return {
            "offset_bp": bp,
            "earlier_training_periods": len(residuals),
            "subsequent_periods": len(by_period),
            "frozen_comparisons": wins,
            "mean_absolute_error": float(mean(errors)),
            "outcome": kind,
            "also_readable_with_rollback_release": previous_verified,
        }
    finally:
        case.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    cases = {
        label: experiment(move, args.previous)
        for label, move in (
            ("bias_persists", 0.1812),
            ("bias_disappears", 0.16),
            ("fixed_method_wins", 0.199),
        )
    }
    assert [row["outcome"] for row in cases.values()] == ["won", "rejected", "rejected"]
    print(
        json.dumps(
            {
                "source": "controlled synthetic experiment; isolated database, no production performance",
                "cases": cases,
            },
            indent=2,
        )
    )
