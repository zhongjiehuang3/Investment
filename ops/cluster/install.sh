#!/bin/bash
set -euo pipefail
umask 022
node=$1
case "$node" in 1|2) ;; *) exit 1;; esac
base=/opt/zh-app-balance
stage=$(realpath "$(dirname "$0")")
[[ "$stage" == "$base"/releases/* && "$(id -u)" == 0 ]]
unit=zh-app-balance@$node.service
exec 8>/run/lock/zh-app-balance.lock
flock -n 8
cd "$stage"
test ! -e investment.before
# Never switch to a route whose logs the running admission unit cannot open.
cmp zh-timing.tmpfiles /etc/tmpfiles.d/zh-timing.conf
cmp zh-timing.logrotate /etc/logrotate.d/zh-timing
cmp zh-read-timing.conf /etc/systemd/system/application-admission.service.d/zh-read-timing.conf
admission_pid=$(systemctl show application-admission.service -p MainPID --value)
[[ "$admission_pid" =~ ^[1-9][0-9]*$ ]]
timing=/var/log/nginx/zh-timing
test -d "$timing" && test ! -L "$timing" || exit 1
test -w "/proc/$admission_pid/root$timing" || {
 echo "Apply the timing directory policy to application-admission.service first" >&2
 exit 1
}
python3 -B -m unittest -q test_balance
runuser -u www-data -- /usr/bin/python3 -B probe_nginx.py "$node"
python3 -I -B routes.py "$node" "$stage"
old=$(readlink -e "$base/current" || true)
printf "%s\n" "$old" >previous
was_active=$(systemctl is-active "$unit" || true)
was_enabled=$(systemctl is-enabled "$unit" 2>/dev/null || true)
unit_path=/etc/systemd/system/zh-app-balance@.service
if test -e "$unit_path"; then cp -p "$unit_path" unit.before; fi
inv=/etc/nginx/investment/site.conf
tern=/etc/portfolio-apex/ternvane-domain-https.conf
publish() {
 install -o root -g root -m 0644 "$1" "$2.zb-tmp"
 mv -fT "$2.zb-tmp" "$2"
}
revert() {
 set +e
 trap - ERR
 systemctl stop "$unit"
 if [ "$was_enabled" != enabled ]; then systemctl disable "$unit"; fi
 publish investment.before "$inv"
 publish ternvane.before "$tern"
 if test -f unit.before; then publish unit.before "$unit_path"; else rm -f "$unit_path"; fi
 if [ -n "$old" ]; then ln -sfn "$old" "$base/current"; else unlink "$base/current"; fi
 systemctl daemon-reload
 nginx -t && systemctl reload nginx
 if [ "$was_active" = active ]; then systemctl start "$unit"; fi
 echo "Reverted routing edits" >&2
 exit 1
}
cmp "$inv" investment.before
cmp "$tern" ternvane.before
ln -sfn "$stage" "$base/.next"
mv -Tf "$base/.next" "$base/current"
trap revert ERR
publish investment.after "$inv"
publish ternvane.after "$tern"
publish zh-app-balance@.service "$unit_path"
nginx -t
systemctl daemon-reload
systemctl reload nginx
systemctl enable "$unit"
systemctl restart "$unit"
sleep 3
systemctl is-active "$unit" nginx
for name in investment ternvane; do
 curl -fsS --max-time 8 --noproxy '*' --resolve "$name.zhongjiehuang.com:443:127.0.0.1" -o /dev/null -w "$name %{http_code}\n" "https://$name.zhongjiehuang.com/"
done
curl -fsS --max-time 7 --resolve ternvane.zhongjiehuang.com:443:127.0.0.1 https://ternvane.zhongjiehuang.com/api/health
echo
curl -fsS --max-time 7 --resolve investment.zhongjiehuang.com:443:127.0.0.1 https://investment.zhongjiehuang.com/api/session | python3 -c 'import json,sys; assert json.load(sys.stdin)["authenticated"] is False'
trap - ERR
echo "Installed $stage"
