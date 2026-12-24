"""Generate optional native Nginx routing for the two existing HTTPS vhosts."""

import pathlib
import sys

HOSTS = {1: "8.211.120.109", 2: "13.42.147.134"}
BASE = "/opt/zh-app-balance/current"
TIMING_DIR = "/var/log/nginx/zh-timing"
APPS = {
    "investment": "/etc/nginx/investment/site.conf",
    "ternvane": "/etc/portfolio-apex/ternvane-domain-https.conf",
}
ALLOWED = {
    "investment": "session|state|workspace|opportunities|decisions",
    "ternvane": "dates|timeline|reports|locations|geography|industry|financial|growth|salary|ranking|risks|replay|quality|options|sponsorship",
}


def build(app, node):
    peer = HOSTS[3 - node]
    domain = app + ".zhongjiehuang.com"
    port = str(880 + node)
    extra = (
        "proxy_set_header Cookie inv_session=$cookie_inv_session;"
        if app == "investment"
        else """
        proxy_hide_header X-Content-Type-Options;
        proxy_hide_header Referrer-Policy;
        proxy_hide_header X-Frame-Options;"""
    )
    prefix = "" if app == "investment" else "rewrite ^/(.*)$ /ternvane/$1 break;"
    cookie = "" if app == "investment" else 'proxy_set_header Cookie "";'
    static = "static" if app == "investment" else "assets"
    p = "zb_" + app
    cached = f"~^GET::/api/overview$ overview-${p}_bin;" if app == "ternvane" else ""
    cfg = f"""
split_clients "$request_id" ${p}_bin {{
    25% 1;
    25% 2;
    25% 3;
    *   4;
}}
map "$request_method:$http_x_zh_hop:$uri" ${p}_flag {{
    default disabled;
    {cached}
    ~^GET::/api/({ALLOWED[app]})$ {app}-${p}_bin;
    ~^GET::/({static}/[A-Za-z0-9_./-]+)?$ {app}-static-${p}_bin;
}}
map "$remote_addr:$http_x_zh_hop" ${p}_caller {{
    default origin;
    "127.0.0.1:probe" probe;
    "{peer}:probe" probe;
    "{peer}:1" peer;
}}
map ${p}_caller ${p}_count {{
    default 1;
    probe 0;
}}
map $upstream_addr ${p}_route {{
    default local;
    "{peer}:443" relay;
    "~:443 .*127[.]0[.]0[.]1" fallback;
}}
map $uri ${p}_class {{
    default other;
    ~^/(ternvane/)?api/ api;
    ~^/({static}/|$) public;
}}
log_format {p} '$msec $status $request_time ${p}_caller ${p}_route ${p}_class';
"""
    block = f"""
    access_log {TIMING_DIR}/zh-{app}-timing.log {p} if=${p}_count;
    location @{p}_send {{
        internal;
        recursive_error_pages on;
        proxy_intercept_errors on;
        error_page 500 502 503 504 = @{p}_fallback;
        proxy_pass https://{peer};
        # Same peer IP, two separate vhost certificates. Avoid reusing the
        # other app's TLS session on this Nginx version.
        proxy_ssl_session_reuse off;
        proxy_ssl_server_name on;
        proxy_ssl_name {domain};
        proxy_ssl_verify on;
        proxy_ssl_trusted_certificate /etc/ssl/certs/ca-certificates.crt;
        proxy_ssl_verify_depth 5;
        proxy_pass_request_headers off;
        proxy_pass_request_body off;
        proxy_http_version 1.1;
        proxy_set_header Host {domain};
        proxy_set_header X-ZH-Hop 1;
        proxy_set_header Content-Length "";
        proxy_set_header Connection "";
        proxy_hide_header Strict-Transport-Security;
        proxy_hide_header X-Investment-Entry;
        proxy_hide_header Set-Cookie;
        {extra}
        proxy_connect_timeout 2s;
        proxy_read_timeout 15s;
        proxy_next_upstream off;
        gzip on;
        gzip_types application/json text/css application/javascript;
    }}
    location @{p}_fallback {{
        internal;
        {prefix}
        proxy_pass http://127.0.0.1:{port};
        proxy_http_version 1.1;
        proxy_set_header Host {domain};
        proxy_set_header Connection "";
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $remote_addr;
        {cookie}
        proxy_next_upstream off;
        proxy_read_timeout 30s;
    }}
"""
    # 418 is internal to this location. No intercept on application writes.
    if app == "ternvane" and node == 1:
        block += "    include /opt/ternvane-index/current/*.inc;\n"
    decision = f"""
        open_file_cache off;
        recursive_error_pages on;
        error_page 418 = @{p}_send;
        if (-f /run/zh-app-balance/${p}_flag) {{ return 418; }}
"""
    return {"http": cfg, "server": block, "choose": decision}


def decorate(raw, app):
    if BASE in raw:
        return raw
    head, sep, part = raw.partition("listen 443 ssl;")
    if not sep or part.count("access_log off;") != 1 or part.count("location / {") != 1:
        raise RuntimeError("Unexpected HTTPS template: " + app)

    def include(name):
        return f"include {BASE}/{app}-{name}.inc;"

    part = part.replace("access_log off;", include("server"), 1)
    part = part.replace("location / {", "location / {\n        " + include("choose"), 1)
    return include("http") + "\n" + head + sep + part


if __name__ == "__main__":
    target = pathlib.Path(sys.argv[2])
    node = int(sys.argv[1])
    for app, filename in APPS.items():
        for place, content in build(app, node).items():
            (target / (app + "-" + place + ".inc")).write_text(content)
        origin = pathlib.Path(filename).read_text()
        (target / (app + ".before")).write_text(origin)
        (target / (app + ".after")).write_text(decorate(origin, app))
