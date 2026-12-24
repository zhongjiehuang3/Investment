#!/bin/bash
# Root integration check. Use disposable logs and never reload the live server.
set -euo pipefail
cd "$(dirname "$0")"
[[ $(id -u) == 0 ]]
umask 077
test_root=$(mktemp -d /run/zh-rotation-test.XXXXXXXX)
trap 'rm -rf -- "$test_root"' EXIT
logs=$test_root/logs
box=$test_root/box
mkdir "$box"
sed "s|/var/log/nginx/zh-timing|$logs|g" zh-timing.tmpfiles >"$test_root/test.conf"
systemd-tmpfiles --create "$test_root/test.conf"
# Keep production rotation settings. Drop all service hooks.
sed -e '/^ *postrotate/,/^ *endscript/d' -e "s|/var/log/nginx/zh-timing|$logs|g" zh-timing.logrotate >"$test_root/rotate"
if grep -qE '/var/log/|systemctl|endscript|postrotate|prerotate|action' "$test_root/rotate"; then exit 1; fi
a=$logs/zh-investment-timing.log
b=$logs/zh-ternvane-timing.log
cat >"$box/nginx.conf" <<CONF
pid $box/test.pid;
error_log stderr;
events {}
http {
    access_log $a;
    access_log $b;
    client_body_temp_path $box/body;
    proxy_temp_path $box/proxy;
    fastcgi_temp_path $box/fast;
    scgi_temp_path $box/scgi;
    uwsgi_temp_path $box/uwsgi;
}
CONF
for mode in file directory; do
    grant="$a $b"
    if [[ $mode == directory ]]; then grant=$logs; fi
    echo sample >>"$a"
    echo sample >>"$b"
    systemd-run --wait --pipe --collect --quiet -p ProtectSystem=strict \
        -p "ReadWritePaths=$box $grant" -p NoNewPrivileges=yes -p RuntimeMaxSec=20 \
        /bin/bash -eu -c '
            box=$1
            check() { /usr/sbin/nginx -p "$box/" -c "$box/nginx.conf" -t; }
            check >"$box/before" 2>&1 || { cat "$box/before"; exit 1; }
            touch "$box/ready-$2"
            while [[ ! -f "$box/rotated-$2" ]]; do sleep .1; done
            if check >"$box/after" 2>&1; then
                [[ $2 == directory ]]
            else
                grep -F "timing.log" "$box/after" | grep -F "Read-only file system"
                [[ $2 == file ]]
            fi
        ' _ "$box" "$mode" &
    observer=$!
    for ((i=0; i<100; i++)); do
        [[ -e "$box/ready-$mode" ]] && break
        kill -0 "$observer" || break
        sleep .1
    done
    [[ -e "$box/ready-$mode" ]]
    /usr/sbin/logrotate --force --state "$test_root/state" "$test_root/rotate"
    for f in "$a" "$b"; do
        [[ "$f" -ef "$f.1" ]] && exit 1
        [[ -s "$f.1" && ! -s "$f" && $(stat -c %a:%U:%G "$f") == 640:root:adm ]]
    done
    touch "$box/rotated-$mode"
    wait "$observer"
    echo "$mode policy verified across log rotation"
done
