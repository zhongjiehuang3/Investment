"""Install the Investment vhost; run as root on one of the two existing hosts."""

import argparse
import datetime
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess

p = argparse.ArgumentParser()
p.add_argument("role", choices=["primary", "edge"])
p.add_argument("--https", action="store_true")
args = p.parse_args()
domain = "investment.zhongjiehuang.com"
primary = "13.42.147.134"
edge = "8.211.120.109"
peer = edge if args.role == "primary" else primary
root = Path("/var/lib/investment-acme")
(root / ".well-known/acme-challenge").mkdir(parents=True, exist_ok=True)
sites = Path("/etc/nginx/investment")
sites.mkdir(mode=0o755, exist_ok=True)
vhost = sites / "site.conf"
# Each certbot writes only its local webroot. The peer can read challenges via
# this private host header without looping back to the public virtual host.
config = f"""
server {{
    listen 80;
    server_name investment-acme-peer.internal;
    access_log off;
    root {root};
    allow {peer};
    deny all;
    location ^~ /.well-known/acme-challenge/ {{ try_files $uri =404; }}
    location / {{ return 404; }}
}}
server {{
    listen 80;
    server_name {domain};
    access_log off;
    root {root};
    location ^~ /.well-known/acme-challenge/ {{ try_files $uri @investment_peer; }}
    location @investment_peer {{
        proxy_pass http://{peer};
        proxy_set_header Host investment-acme-peer.internal;
        proxy_pass_request_body off;
        proxy_set_header Content-Length "";
        proxy_set_header Authorization "";
        proxy_set_header Cookie "";
        proxy_connect_timeout 3s;
    }}
    location / {{ return 308 https://{domain}$request_uri; }}
}}
"""
if args.https:
    entry_number = 1 if args.role == "edge" else 2
    config += f"""
server {{
    listen 443 ssl;
    error_log stderr warn;
    server_name {domain};
    ssl_certificate /etc/letsencrypt/live/{domain}/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/{domain}/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    access_log off;
    client_max_body_size 80k;
    proxy_hide_header X-Investment-Entry;
    proxy_hide_header Strict-Transport-Security;
    add_header X-Investment-Entry {entry_number} always;
    add_header Strict-Transport-Security "max-age=15552000" always;
    location = /healthz {{ return 404; }}
    location / {{
        proxy_pass http://127.0.0.1:{880 + entry_number};
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host {domain};
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_connect_timeout 4s;
        proxy_read_timeout 30s;
    }}
}}
"""


router = Path("/opt/zh-app-balance/current/routes.py")
if args.https and router.is_file():
    config = runpy.run_path(str(router))["decorate"](config, "investment")


def atomic(path, data):
    tmp = path.with_name(path.name + ".investment-new")
    tmp.write_bytes(data)
    if path.exists():
        shutil.copymode(path, tmp)
    else:
        tmp.chmod(0o644)
    os.replace(tmp, path)


main = Path("/etc/nginx/nginx.conf")
original = main.read_bytes()
include = b"include /etc/nginx/investment/*.conf;"
previous = vhost.read_bytes() if vhost.exists() else None
if include not in original:
    updated, n = re.subn(rb"(?m)^([ \t]*http\s*\{)", rb"\1\n    " + include, original, count=1)
    if n != 1:
        raise SystemExit("Cannot locate http block")
    # Keep a local root-only copy. Never overwrite changes made between reads.
    backup = Path("/var/backups/investment-nginx")
    backup.mkdir(mode=0o700, exist_ok=True)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    shutil.copy2(main, backup / ("nginx-" + stamp + ".conf"))
    if main.read_bytes() != original:
        raise SystemExit("nginx.conf changed concurrently")
    atomic(main, updated)
try:
    atomic(vhost, config.encode())
    subprocess.run(["nginx", "-t"], check=True)
    subprocess.run(["systemctl", "reload", "nginx"], check=True)
except Exception:
    if include not in original and main.read_bytes() == updated:
        atomic(main, original)
    if previous is None:
        vhost.unlink(missing_ok=True)
    else:
        atomic(vhost, previous)
    raise
print("Investment nginx configuration active:", args.role, "HTTPS" if args.https else "ACME")
