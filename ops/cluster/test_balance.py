import pathlib
import tempfile
import unittest
import balance, routes


class Routing(unittest.TestCase):
    def test_fallback_uses_the_same_connector_with_the_correct_host(self):
        for node in (1, 2):
            for app in ("investment", "ternvane"):
                block = routes.build(app, node)["server"].split("_fallback {")[-1]
                self.assertIn(f"proxy_pass http://127.0.0.1:88{node};", block)
                self.assertIn(f"proxy_set_header Host {app}.zhongjiehuang.com;", block)
                self.assertNotIn("19473", block)

    def test_timing_logs_share_only_the_dedicated_directory(self):
        here = pathlib.Path(__file__).resolve().parent
        directory = "/var/log/nginx/zh-timing"
        self.assertEqual(routes.TIMING_DIR, directory)
        grant = (here / "zh-read-timing.conf").read_text().splitlines()
        self.assertEqual([s for s in grant if s.startswith("ReadWritePaths=")], ["ReadWritePaths=" + directory])
        tmpfiles = (here / "zh-timing.tmpfiles").read_text().splitlines()
        self.assertIn(f"d {directory} 0750 root adm -", tmpfiles)
        rule = (here / "zh-timing.logrotate").read_text()
        files = set(rule.split("{", 1)[0].split())
        self.assertIn("create 0640 root adm", rule)
        self.assertIn("systemctl reload nginx.service", rule)
        for app in routes.APPS:
            path = f"{directory}/zh-{app}-timing.log"
            self.assertIn(f"f {path} 0640 root adm -", tmpfiles)
            files.remove(path)
            for node in (1, 2):
                server = routes.build(app, node)["server"]
                self.assertIn(f"access_log {path} zb_{app} if=$zb_{app}_count;", server)
                self.assertNotIn("/var/log/nginx/zh-", server.replace(directory + "/", ""))
        self.assertFalse(files)

    def test_overview_prefers_its_hot_cache(self):
        self.assertEqual(balance.buckets("overview", 1, 36, 33, True, True), 0)
        self.assertGreater(balance.buckets("overview", 1, 79, 38, True, True), 0)
        self.assertEqual(balance.buckets("overview", 2, 30, 32, False, True), 4)
        self.assertIn("overview-$zb_ternvane_bin", routes.build("ternvane", 2)["http"])

    def test_shedding_and_recovery(self):
        for app in balance.APPS:
            for n in (1, 2):
                self.assertGreater(balance.buckets(app, n, 78, 20, True, True), 0)
                self.assertEqual(balance.buckets(app, n, 20, 78, True, True), 0)
                self.assertEqual(balance.buckets(app, n, 90, 20, True, False), 0)
                self.assertEqual(balance.buckets(app, n, 99, 95, True, True), 0)
                self.assertEqual(balance.buckets(app, n, 33, None, True, True), 0)
                self.assertEqual(balance.buckets(app, n, 20, 60, False, True), 4)
                for i in range(10, 90, 5):
                    for j in range(10, 90, 5):
                        self.assertFalse(
                            balance.buckets(app, 1, i, j, True, True) and balance.buckets(app, 2, j, i, True, True)
                        )

    def test_marker_changes(self):
        with tempfile.TemporaryDirectory() as name:
            path = pathlib.Path(name)
            for n in (0, 1, 4, 2, 0):
                balance.update({"investment": n}, path)
                self.assertEqual(len(list(path.iterdir())), n)

    def test_untrusted_actions_are_never_selected(self):
        for key in balance.APPS:
            for node in (1, 2):
                cfg = routes.build(key, node)
                self.assertIn("~^GET::/api/", cfg["http"])
                self.assertNotIn("POST", cfg["http"])
                self.assertNotIn("admin", cfg["http"])
                self.assertIn("proxy_ssl_verify on", cfg["server"])
                self.assertIn("proxy_ssl_session_reuse off", cfg["server"])
                self.assertIn("recursive_error_pages on", cfg["choose"])
                self.assertIn("proxy_next_upstream off", cfg["server"])
                self.assertIn("proxy_set_header X-ZH-Hop 1", cfg["server"])
                self.assertNotIn("$request_uri", cfg["http"])
                self.assertNotIn("$http_cookie", cfg["http"])
                self.assertNotIn("$remote_addr", cfg["http"].split("log_format")[1])
                raw = "server { listen 443 ssl; access_log off; location / { } }"
                rendered = routes.decorate(raw, key)
                self.assertEqual(routes.decorate(rendered, key), rendered)
