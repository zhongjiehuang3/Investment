"""Exercise both proxy paths in an isolated, loopback-only Nginx process."""

import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import routes


def loopback():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    return s, s.getsockname()[1]


def run(node, down, folder):
    base = Path(folder)
    slot, port = loopback()
    dead, closed = loopback()  # reserved, never listening
    peer = routes.HOSTS[3 - node]
    listeners = []
    for app in ("investment", "ternvane"):
        generated = routes.build(app, node)
        server = generated["server"].replace(routes.TIMING_DIR + "/", str(base) + "/")
        server = server.replace("include /opt/ternvane-index/current/*.inc;", "")
        if down:
            server = server.replace("https://" + peer + ";", f"https://127.0.0.1:{closed};")
        choose = generated["choose"].replace("/run/zh-app-balance/", str(base) + "/")
        for bucket in range(1, 5):
            (base / f"{app}-{bucket}").touch()
            (base / f"overview-{bucket}").touch()
        listeners.append(
            generated["http"]
            + f"""
server {{
    listen 127.0.0.1:{port};
    server_name {app}.zhongjiehuang.com;
    {server}
    location / {{
        {choose}
        return 204;
    }}
}}
"""
        )
    config = (
        """
daemon off;
master_process off;
pid nginx.pid;
error_log errors warn;
events { worker_connections 96; }
http {
    access_log off;
    client_body_temp_path body;
    proxy_temp_path tmp;
    fastcgi_temp_path fast;
    scgi_temp_path scgi;
    uwsgi_temp_path uwsgi;
"""
        + "".join(listeners)
        + "}\n"
    )
    (base / "nginx.conf").write_text(config)
    slot.close()
    p = subprocess.Popen(["/usr/sbin/nginx", "-p", str(base) + "/", "-c", "nginx.conf"], cwd=base)
    try:
        for _ in range(60):
            if p.poll() is not None:
                raise RuntimeError("Test Nginx could not start")
            if (base / "nginx.pid").exists():
                break
            time.sleep(0.04)
        results = []
        for j in range(2 if down else 4):
            for app, path in (("investment", "/api/session"), ("ternvane", "/api/overview")):

                def request(method, headers):
                    c = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
                    try:
                        c.request(method, path, headers={"Host": app + ".zhongjiehuang.com", **headers})
                        response = c.getresponse()
                        return response.status, response.getheader("X-Investment-App-Node"), response.read()
                    finally:
                        c.close()

                status, served, raw = request("GET", {})
                results.append((app[0], status, served))
                if status == 200:
                    data = json.loads(raw)
                    if app == "investment":
                        assert data["authenticated"] is False and served == str(node if down else 3 - node)
                    else:
                        assert "available" in data
                if j == 0:
                    assert request("GET", {"X-ZH-Hop": "1"})[0] == 204
                    assert request("POST", {})[0] == 204
        print("simulated outage" if down else "two live upstreams", results, flush=True)
        assert all(r[1] == 200 for r in results)
    finally:
        if p.poll() is None:
            p.terminate()
            p.wait(4)
        dead.close()
        if (base / "errors").exists() and not down:
            for line in (base / "errors").read_text().splitlines()[:4]:
                print(line.split(", client:")[0])


if __name__ == "__main__":
    if os.geteuid() == 0:
        raise SystemExit("Run as an unprivileged user")
    failed = False
    for down in (False, True):
        with tempfile.TemporaryDirectory() as folder:
            try:
                run(int(sys.argv[1]), down, folder)
            except AssertionError:
                failed = True
    if failed:
        raise SystemExit(1)
