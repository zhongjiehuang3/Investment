import datetime as dt
import io
import json
import os
from pathlib import Path
import secrets
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import finance
import manage
import portfolio
import server
import storage as st
import worker


class AppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(
            os.environ, {"INV_DB": str(Path(self.tmp.name) / "main.sqlite"), "INV_DEV": "1"}
        )
        self.env.start()
        st.initialize()
        self.password = secrets.token_urlsafe(28)
        with st.session(True) as db:
            server.password(db, self.password)
        self.cookie = ""
        self.csrf = ""

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def call(self, path, payload=None, auth=True, origin=None):
        if payload is not None:
            body = json.dumps(payload).encode()
        else:
            body = b""
        env = dict(
            PATH_INFO=path,
            REQUEST_METHOD="POST" if payload is not None else "GET",
            CONTENT_TYPE="application/json",
            CONTENT_LENGTH=str(len(body)),
            HTTP_HOST="localhost",
            REMOTE_ADDR="local",
        )
        env["wsgi.input"] = io.BytesIO(body)
        if auth:
            env.update(HTTP_COOKIE=self.cookie, HTTP_X_CSRF_TOKEN=self.csrf)
        if origin:
            env["HTTP_ORIGIN"] = origin
        response = []
        raw = b"".join(server.application(env, lambda s, h: response.extend((int(s[:3]), dict(h)))))
        return response[0], json.loads(raw), response[1]

    def login(self):
        status, session, headers = self.call(
            "/api/login", {"username": "owner", "password": self.password}
        )
        self.assertEqual(status, 200)
        self.cookie = headers["Set-Cookie"].split(";")[0]
        self.csrf = session["csrf"]

    def test_health_discloses_task_failure_separately_from_web_status(self):
        with st.session(True) as db:
            job = worker.strategy.enqueue(db, auto=True)
            db.execute("UPDATE strategy_jobs SET status='failed', attempts=3 WHERE id=?", (job,))
        code, body, _ = self.call("/healthz", auth=False)
        self.assertEqual(code, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["last_auto"]["status"], "failed")
        self.assertEqual(body["last_auto"]["attempts"], 3)
        self.assertNotIn("query", body["last_auto"])
        self.assertNotIn("output", body["last_auto"])
        self.assertNotIn("id", body["last_auto"])

    def save(self):
        n, v, _ = self.call(
            "/api/snapshots",
            {"title": "资料基线", "reason": "核验财年", "judgment": "待验证", "inputs": {}},
        )
        self.assertEqual(n, 200)
        return v["id"]

    def test_session_expiry_is_persisted_and_not_extended_by_polling(self):
        _, anonymous, _ = self.call("/api/session")
        self.assertIsNone(anonymous["expires_at"])
        self.assertIsNotNone(anonymous["server_time"])
        _, login, headers = self.call(
            "/api/login", {"username": "owner", "password": self.password}
        )
        self.cookie = headers["Set-Cookie"].split(";")[0]
        stamp = lambda text: dt.datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
        self.assertAlmostEqual(
            stamp(login["expires_at"]) - stamp(login["server_time"]), server.SESSION_TTL, delta=3
        )
        self.assertEqual(self.call("/api/session")[1]["expires_at"], login["expires_at"])
        with st.session(True) as db:
            db.execute("UPDATE sessions SET expires=0")
        self.assertFalse(self.call("/api/session")[1]["authenticated"])
        self.assertIsNone(self.call("/api/session")[1]["expires_at"])
        self.assertEqual(self.call("/api/state")[0], 401)

    def test_workers_claim_and_recover_only_their_own_jobs(self):
        with patch.object(st, "node_id", return_value=1):
            with st.session(True) as db:
                host_one = st.enqueue(db, "AAPL")
                strategy_one = st.enqueue(db, "更新策略", "strategy")
        with st.session(True) as db:
            self.assertEqual(st.enqueue(db, "AAPL"), host_one)
            host_two = st.enqueue(db, "Market index", auto=True)
        self.assertEqual(worker.claim()["id"], host_two)
        self.assertIsNone(worker.claim())

        with patch.object(st, "node_id", return_value=1):
            job_ids = {worker.claim()["id"], worker.claim()["id"]}
            self.assertEqual(job_ids, {host_one, strategy_one})
            worker.recover_owned_jobs()
        with st.session() as db:
            self.assertGreater(
                db.execute("SELECT lease_until FROM jobs WHERE id=?", (host_two,)).fetchone()[0], 0
            )
            self.assertEqual(
                db.execute("SELECT lease_until FROM jobs WHERE id=?", (host_one,)).fetchone()[0], 0
            )
            self.assertEqual(
                db.execute(
                    "SELECT lease_until FROM strategy_jobs WHERE id=?", (strategy_one,)
                ).fetchone()[0],
                0,
            )

    def test_permissions_csrf_rate_and_session_reset(self):
        self.assertEqual(self.call("/api/state")[0], 401)
        self.login()
        self.assertEqual(
            self.call(
                "/api/notes", {"query": "A", "text": "B"}, origin="https://different.example"
            )[0],
            403,
        )
        self.csrf = "bad"
        self.assertEqual(self.call("/api/notes", {"query": "A", "text": "B"})[0], 403)
        with st.session(True) as db:
            server.password(db, secrets.token_urlsafe(25))
        self.assertEqual(self.call("/api/state")[0], 401)
        for i in range(10):
            self.assertEqual(
                self.call("/api/login", {"username": "owner", "password": "incorrect"})[0], 401
            )
        self.assertEqual(
            self.call("/api/login", {"username": "owner", "password": "incorrect"})[0], 429
        )

    def test_private_decision_review_and_single_account_rename(self):
        self.assertEqual(self.call("/api/decisions")[0], 401)
        self.login()
        code, proposal, _ = self.call("/api/decisions")
        self.assertEqual(code, 200)
        ident = proposal["latest"]["id"]
        self.assertEqual(self.call("/api/decisions/" + ident, auth=False)[0], 401)
        self.assertIsNone(proposal["latest"]["candidates"][0]["dates"]["trade_date"])
        self.csrf = "invalid"
        self.assertEqual(self.call("/api/decisions/" + ident + "/approve", {})[0], 403)
        import string

        new_secret = "".join(secrets.choice(string.ascii_letters) for _ in range(10))
        account = "investor@example.invalid"
        with st.session(True) as db:
            server.password(db, new_secret, account)
            self.assertEqual([r[0] for r in db.execute("SELECT username FROM users")], [account])
        self.assertFalse(self.call("/api/session")[1]["authenticated"])
        self.assertEqual(
            self.call("/api/login", {"username": "owner", "password": self.password})[0], 401
        )
        self.assertEqual(
            self.call("/api/login", {"username": account, "password": new_secret})[0], 200
        )
        with st.session(True) as db:
            server.password(db, self.password)
            self.assertEqual(db.execute("SELECT username FROM users").fetchone()[0], account)

    def test_integrated_workspace_protects_frozen_records_and_uses_one_account(self):
        for path in ("/api/workspace", "/api/validation/curve/all"):
            self.assertEqual(self.call(path)[0], 401)
        self.login()
        status, view, _ = self.call("/api/workspace")
        self.assertEqual(status, 200)
        self.assertEqual(view["book"]["cash"], view["book"]["equity"])
        self.assertEqual(view["book"]["order_count"], 0)
        self.assertNotIn("policy_version", view["world"])
        self.assertNotIn("paper-us-v", json.dumps(view))
        self.assertNotIn("protocol_id", self.call("/api/decisions")[1]["replay"])
        self.assertIsInstance(view["latest"]["policy"], dict)
        self.assertEqual(view["methods"]["counts"]["matured"], 0)
        self.assertIsNone(view["forward"]["portfolio"]["sharpe"])
        self.assertEqual(self.call("/api/trades", {})[0], 410)
        self.assertEqual(
            self.call("/api/decisions/model/rollback", {"expected": "obsolete", "reason": "test"})[
                0
            ],
            409,
        )
        st.initialize()
        after = self.call("/api/workspace")[1]
        for field in ("latest", "book"):
            self.assertEqual(after[field], view[field])
        self.assertEqual(after["methods"]["counts"], view["methods"]["counts"])

    def test_curve_preserves_missing_exit_prices_and_separates_forward(self):
        self.login()
        status, historical, _ = self.call("/api/validation/curve/all")
        self.assertEqual(status, 200)
        at_end = historical["rows"][-1]
        self.assertIsNone(at_end["full"])
        self.assertGreater(at_end["spy_100"], 100000)
        complete = self.call("/api/validation/curve/nov_2024")[1]["rows"]
        self.assertEqual(complete[-1]["full"], 100000)
        self.assertEqual(complete[-1]["date"], at_end["date"])
        self.assertEqual(self.call("/api/validation/curve/forward")[1]["rows"], [])
        self.assertEqual(self.call("/api/validation/curve/unregistered")[0], 404)

    def test_reverse_cases_and_timestamp_boundaries(self):
        self.login()
        challenge = self.call("/api/state")[1]["valuation"]["challenge"]
        self.assertEqual(challenge["period_end"], "2026-09-26")
        self.assertEqual(challenge["filing_accepted_at"], "2026-11-03T13:05:15Z")
        self.assertAlmostEqual(challenge["history_cagr"], 0.049740, places=5)
        valuation = self.call("/api/valuation", {"inputs": {"reference_price": 351.19}})[1]
        self.assertAlmostEqual(valuation["base"]["price"], 128.2312240814, places=7)
        self.assertAlmostEqual(
            valuation["challenge"]["implied_by_discount"][0]["growth"], 0.274878, places=5
        )
        self.assertAlmostEqual(
            valuation["challenge"]["implied_discount_at_growth"], 0.048528, places=5
        )
        self.assertEqual(len(valuation["challenge"]["implied_by_margin"]), 3)
        custom = self.call("/api/valuation", {"inputs": {"reference_price": 70}})[1]
        self.assertIsNone(custom["challenge"]["reference_date"])

    def test_dcf_cash_debt_and_reverse_identity(self):
        with st.session() as db:
            company = st.company(db)
        valuation = finance.valuation(company)
        basis, base = valuation["basis"], valuation["base"]
        self.assertAlmostEqual(
            base["price"] * basis["shares"],
            base["pv_explicit"]
            + base["pv_terminal"]
            + basis["cash"]
            + basis["marketable_securities"]
            - basis["debt"],
        )
        self.assertAlmostEqual(base["pv_explicit"], sum(flow["pv"] for flow in base["flows"]))
        self.assertAlmostEqual(valuation["heatmap"]["values"][2][2], base["price"])
        reverse_valuation = finance.valuation(
            company, dict(valuation["inputs"], reference_price=base["price"])
        )
        self.assertAlmostEqual(
            reverse_valuation["reverse"]["growth"], valuation["inputs"]["growth"], places=10
        )
        self.assertGreater(
            valuation["scenarios"][2]["result"]["price"],
            valuation["scenarios"][0]["result"]["price"],
        )
        with self.assertRaises(finance.Invalid):
            finance.valuation(company, {"wacc": 0.03, "terminal": 0.03})
        company["years"][-1]["values"]["debt"] = None
        self.assertIsNone(finance.valuation(company)["base"])

    def test_snapshot_evidence_and_manual_review_are_immutable(self):
        self.login()
        sid = self.save()
        data = {
            "title": "项目占比",
            "claim": "可观察的经营主张",
            "evidence": "已披露",
            "counterevidence": "收入可能下降",
            "indicator": "收入",
            "deadline": "2027-01-31",
            "invalidation": "连续下降",
            "source_url": "https://investor.apple.com/",
        }
        self.assertEqual(self.call("/api/hypotheses", data)[0], 200)
        n, s, _ = self.call("/api/snapshots/" + sid)
        self.assertEqual(n, 200)
        self.assertNotIn(data["title"], [h["title"] for h in s["company"]["hypotheses"]])
        h = s["company"]["hypotheses"][0]
        review = {
            "snapshot_id": sid,
            "hypothesis_id": h["id"],
            "actual": "尚无后续财报",
            "outcome": "inconclusive",
            "source_url": "",
        }
        self.assertEqual(self.call("/api/reviews", review)[0], 200)
        self.assertEqual(self.call("/api/reviews", {**review, "hypothesis_id": "other"})[0], 422)
        with self.assertRaises(sqlite3.IntegrityError), st.session(True) as db:
            db.execute("UPDATE snapshots SET title='bad' WHERE id=?", (sid,))
        self.assertEqual(self.call("/api/snapshots/" + sid)[1], s)

    def test_persistent_jobs_cancel_recover_and_budget(self):
        with st.session(True) as db:
            job_id = st.enqueue(db, "AAPL")
            self.assertEqual(st.enqueue(db, "aapl"), job_id)
        original_claim = worker.claim()
        with st.session(True) as db:
            db.execute("UPDATE jobs SET lease_until=0 WHERE id=?", (job_id,))
        self.assertEqual(worker.claim()["attempts"], 2)
        with st.session() as db, self.assertRaises(worker.LostLease):
            worker.check(db, original_claim)
        self.login()
        self.assertEqual(self.call("/api/jobs/" + job_id + "/cancel", {})[0], 200)
        self.assertIsNone(worker.claim())
        with st.session(True) as db:
            st.put(db, "settings", {**st.DEFAULTS, "enabled": True, "daily_limit": 0})
            worker.schedule(db, dt.datetime.now(dt.timezone.utc).timestamp())
            self.assertEqual(db.execute("SELECT count(*) FROM jobs").fetchone()[0], 1)

    def test_retired_manual_book_preserves_prior_orders_and_price_basis(self):
        self.login()
        sid = self.save()
        self.assertEqual(self.call("/api/trades", {"side": "buy"})[0], 410)
        with st.session(True) as db:
            st.put(db, "inception", "2025-12-01T00:00:00Z")
            quote = portfolio.quotes(db)["AAPL"]
            # Reconstruct a pending record written before the manual book became read-only.
            statement = "INSERT INTO trades VALUES(?,?,?,?,?,?,'pending',?,NULL,NULL,?,?)"
            ident = st.uid()
            values = (
                ident,
                "buy",
                3,
                1,
                sid,
                quote["id"],
                "2025-12-02T15:00:00Z",
                "归档前已提交",
                ident,
            )
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute(statement, values)
            db.execute("DROP TRIGGER archive_manual_orders")
            db.execute(statement, values)
            import strategy

            strategy.initialize(db)
            portfolio.settle(db)
            fill = db.execute("SELECT * FROM trades WHERE id=?", (ident,)).fetchone()
            self.assertEqual(fill["executed_at"][:10], "2025-12-03")
            portfolio.settle(db)
            account = portfolio.portfolio(db)
            self.assertAlmostEqual(account["cash"], st.CAPITAL - fill["price"] * 3 - 1)
            self.assertEqual(account["positions"][0]["quantity"], 3)
            backtest = portfolio.backtest(
                db, dict(start="2026-01-05", end="2026-06-10", capital=10000)
            )
            self.assertEqual(backtest["history"][0]["return_pct"], 0)
            self.assertLessEqual(backtest["max_drawdown"], 0)
            self.assertAlmostEqual(
                backtest["history"][-1]["equity"], 10000 * (1 + backtest["return_pct"])
            )

    def test_backup_restore_separate_file_survives_reinit(self):
        self.login()
        sid = self.save()
        directory = Path(self.tmp.name) / "backups"
        manage.backup(directory)
        target = Path(self.tmp.name) / "restored.sqlite"
        manage.restore(directory / "latest.sqlite", target)
        with patch.dict(os.environ, {"INV_DB": str(target)}):
            st.initialize()
            with st.session() as db:
                self.assertEqual(st.snapshot_list(db)[0]["id"], sid)

    def test_forecast_uses_frozen_rule_and_post_snapshot_disclosure(self):
        import copy

        self.login()
        sid = self.save()
        n, view, _ = self.call("/api/snapshots/" + sid + "/observations")
        self.assertEqual(n, 200)
        self.assertTrue(
            any(r["status"] == "pending" and r["target_value"] is None for r in view["rows"])
        )
        archive = self.call("/api/snapshots/" + sid)[1]
        current = copy.deepcopy(archive["company"])
        row = copy.deepcopy(current["years"][-1])
        row["year"] = 2027
        row["source_id"] = "future-test-report"
        row["values"]["services_gross_profit"] = 123456
        current["sources"][row["source_id"]] = {
            "url": "https://example.org/test",
            "filed_at": "2027-11-20",
        }
        current["years"].append(row)
        out = portfolio.observations(archive, current, "2026-12-02T10:00:00Z")
        self.assertEqual(out[0]["status"], "observed")
        self.assertEqual(out[0]["target_value"], 123456)
        self.assertEqual(out[0]["base_value"], 93943)
        self.assertEqual(
            portfolio.observations(archive, current, "2027-12-02T10:00:00Z")[0]["status"], "known"
        )

    def test_changed_sources_rejected_before_snapshot(self):
        self.login()
        base = {"title": "核对旧值", "expected_dataset": "unavailable", "inputs": {}}
        self.assertEqual(self.call("/api/snapshots", base)[0], 409)
        with st.session() as db:
            c = st.company(db)
        self.assertEqual(
            self.call("/api/valuation", {"expected_dataset": c["dataset_id"], "inputs": {}})[0], 200
        )
        self.assertEqual(
            self.call(
                "/api/snapshots",
                {**base, "expected_dataset": c["dataset_id"], "expected_hypotheses": []},
            )[0],
            409,
        )
        self.assertEqual(
            self.call(
                "/api/snapshots",
                {**base, "expected_dataset": c["dataset_id"], "expected_quote_id": "old"},
            )[0],
            409,
        )

    def test_non_finite_and_invalid_limit(self):
        self.login()
        self.assertEqual(self.call("/api/valuation", {"inputs": {"growth": float("nan")}})[0], 400)
        self.assertEqual(self.call("/api/settings", {**st.DEFAULTS, "scope": ",,"})[0], 422)
