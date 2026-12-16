# Investment 运维与研究口径

生产域名为 [investment.zhongjiehuang.com](https://investment.zhongjiehuang.com)。登录账号为机主指定的邮箱，网站密码保存在机主 Mac 的登录钥匙串，对应服务名与域名一致、账户名与网站邮箱一致。网页关闭注册，账户重置从 AWS 的 SSH 管理通道完成。

```sh
sudo investment-admin passwd
```

命令保留当前账户名，隐藏密码输入并要求确认。若同时变更单一账户的名称，使用 `sudo investment-admin passwd --username 新邮箱`。重置成功会注销现有网页会话，再由机主更新自己的密码管理器。

## 生产拓扑

| 主机 | 职责 | 状态和端口 |
|---|---|---|
| 服务器 2 · AWS | 本地 Nginx、Tomcat、研究工作进程、自动调度、MySQL 业务库和备份 | 共享 Tomcat 的 HTTP 入口在 127.0.0.1:882。 |
| 服务器 1 · 阿里云 | 本地 Nginx、Tomcat 和研究工作进程 | 共享 Tomcat 的 HTTP 入口在 127.0.0.1:881。业务库通过 SSH 隧道连接 AWS MySQL。 |

两个 A 记录的 TTL 为 600 秒。检查时没有 AAAA 或 CNAME。两台服务器分别持有本域名证书。HTTP 跳转到 HTTPS，ACME 挑战可以在任一入口完成。浏览器 Cookie 绑定同一域名，认证、写入与任务共用 AWS 的主库。AWS 主机中断时，两个入口的应用都需要等待主机恢复或人工恢复备份。

每台只运行一个 `tomcat.service`。Nginx 在本机转发和跨机回退时都保留 `Host: investment.zhongjiehuang.com`，同一连接器按域名选择应用。Investment 的虚拟主机加载 `/opt/investment/current/tomcat/ROOT.war`，默认虚拟主机继续提供个人网站、Ternvane 等应用。新增节点时把 `ops/tomcat/host.xml` 中的 Host 放到现有 Catalina Engine 内一次，保留默认 Host、集群配置和连接器。

Servlet 通过 `/run/investment-wsgi.sock` 将单次请求交给 `investment-wsgi.service`。systemd 管理本机套接字，只有 root 和 tomcat 组可连接。单个 Python 进程使用两个线程，各自只复用已成功提交的空闲数据库连接。数据库配置由 Investment 账户读取。Servlet 最多等待 25 秒，失败不自动重放，写入超时需先核对已提交记录。两台共用服务器 2 上的 `investment_app`。

### 按负载分配任务

两台 `investment-worker.service` 通过 `INV_DYNAMIC_TASKS=1` 启用分配。空闲时约每 8 秒发布本机 CPU、1 分钟负载、内存与压力合成的分数。分数越低越空闲，25 秒未续报的节点不再优先接单。控制消息保存在既有 meta 表，不另建库。进入写事务后再核对队列和租约，未过期的任务不迁移。运行中的进程继续续租，丢失租约的进程不得提交。

自动调度、行情结算和最终策略事务只由服务器 2 执行。研究和发现可以在空闲节点运行。策略资料若由服务器 1 采集，将资料和返回节点 2 的任务状态在同一事务内提交。节点 2 只接受同任务、15 分钟内的结果，成功后清除传递数据。若两端压力均过高，普通采集排队。检查 `journalctl -u investment-worker` 中的 claim 记录及最终任务状态，不能只看心跳。

滚动更新前先确认两个队列无排队或执行中的任务。先更新服务器 2 再更新服务器 1，每次都检查健康和任务记录。回退前等交接完成，再逐台切回上一版本。紧急停用动态分配时，在两台工作进程的 systemd 覆盖配置中设置 `INV_DYNAMIC_TASKS=0`，按同样顺序重新加载和重启 worker。

### 两个入口的只读请求

两台的 `zh-app-balance@节点号.service` 每 10 秒左右核验两个应用的实际访问状态和主机指标。Nginx 只对清单内的 GET 分流，一次跨机失败可回到本机。登录、审批等写请求不转发或重放。两台分别查看 `/run/zh-app-balance/state.json` 和 `/var/log/nginx/zh-investment-timing.log`。分流值 0 到 4 各对应约四分之一的增量。停用控制服务会移除临时标记，入口改回本地处理。任务调度开关与入口相互独立。

控制服务与路由脚本在开发项目的 `ops/cluster`，单独发布到 `/opt/zh-app-balance/releases` 下的新目录。确认两台现有 HTTPS 模板与两个后端均可用，再逐台运行该目录的 `bash install.sh 节点号`。安装器以非特权账户在回环地址测试两个域名交替转发和目标断连，再检查配置并重载。不要同时重新生成两台的入口。

## 源码、更新与迁移

本机项目根目录包含后端模块、`static/`、`data/`、`tests/` 与 `ops/`。生产目录为 `/opt/investment/releases/<内容摘要>`，`current` 指向运行版本，`previous` 指向上个版本。每台服务器通过 `/etc/investment/mysql.env` 指定节点编号和私有客户端配置。服务器 2 直接使用 MySQL 的 Unix 套接字。服务器 1 通过 `investment-db-link.socket` 使用专用 SSH 通道，校验 MySQL 的 CA 和服务器身份。服务器 2 的通道公钥限定为连接 MySQL Unix 套接字的命令。网页静态资源使用本域名，私有页面和 API 禁止缓存。

服务器 1 的 SSH 通道单元使用 `/etc/investment-ssh/destination.env` 和 `ssh.conf`。保持主机指纹固定、私钥仅通道账号可读、客户端套接字仅 Investment 服务可读写。发行包部署后，在切 HTTPS 入口前分别核对本机健康检查和两端看到的 MySQL 实例标识。

两台服务器的 `investment-db-link-cleanup.timer` 每分钟检查一次运行目录。旧版 systemd 累积到 1,000 个数据库连接目录时，清理已结束、超过 10 分钟的空目录，防止 `/run` 的文件条目耗尽。

从项目根目录执行测试后发布，SSH 必须通过本机已核对的主机密钥校验。

```sh
python3 -m unittest discover -s tests -q
node --check static/app.js
node --check static/research.js
node --check static/workbench.js
python3 ops/deploy.py "$INV_SERVER_2" --identity "$INV_SSH_IDENTITY"
python3 ops/deploy.py "$INV_SERVER_1" --socket "$INV_SSH_SOCKET"
```

发行包按白名单构建，不包含本机凭据、浏览器状态、截图、临时数据库或虚拟环境。安装器验证依赖散列和数据库版本，然后原子切换目录并重启 Python 请求处理和研究进程。WAR 改变时逐台重启共享 Tomcat，复核同机其他应用后再操作下一台。只使用包含共享 Tomcat 配置的版本回滚。它会检验回环健康接口，健康检查失败且有上一版时切回。发布和版本回滚沿用在用数据库。数据库备份通过独立命令按需执行。生产库结构版本记录在 `investment_schema`。未来若更改表结构，发布版本须增加迁移，并提前验证旧代码的读写兼容性。

## 健康检查与证书

分别在两台主机检查本机应用、后台工作进程及定时器。健康探针每五分钟核验数据库版本及工作进程心跳，外网无法读取管理探针。检查 `last_auto` 中的状态、进度、尝试次数和最近可用结果时间。任务失败写入错误日志，存在资料缺口的部分结果写入警告日志，均保留网页访问。证券目录直连不可用时会保留资料缺口标记。备用目录的来源时间见 `data/decision_universe.json`，不要用下载当天替代来源的更新日期。

```sh
# 服务器 1 用 881，服务器 2 用 882
curl --fail -H 'Host: investment.zhongjiehuang.com' "http://127.0.0.1:${PORT:?选择本机端口}/healthz"
sudo systemctl start investment-health.service
systemctl is-active tomcat investment-wsgi.socket investment-wsgi investment-worker
systemctl list-timers 'investment-*'
sudo journalctl -u investment-wsgi -u investment-worker -u investment-health --since today
```

两端使用各自已有的 Certbot 账户和定时器。仅在修改本域名代理配置时，用 `ops/nginx.py primary --https` 或 `ops/nginx.py edge --https` 在对应主机以 root 运行。两个 HTTPS 虚拟主机均连接本机 Tomcat。业务配置位于 `/etc/nginx/investment/site.conf`，部署使用 `nginx -t` 和 graceful reload。项目初始化时在共享主配置的 http 块中增加了一条 Investment include，修改前的主配置保存在本机 root 专用目录 `/var/backups/investment-nginx/`。

```sh
sudo certbot renew --cert-name investment.zhongjiehuang.com --dry-run --no-random-sleep-on-renew
```

从外部用各自 IP 固定解析检查两个入口，TLS 验证保持开启。匿名访问 `/` 返回登录界面，访问 `/api/state` 返回 401。

```sh
for ip in 8.211.120.109 13.42.147.134; do
  curl --resolve "investment.zhongjiehuang.com:443:$ip" -s -o /dev/null -w '%{http_code}\n' https://investment.zhongjiehuang.com/api/state
done
```

## 备份、恢复与回滚

备份和异机副本按需运行。AWS 从 MySQL 一致性快照导出 SQLite 格式副本，核验完整性、外键和记录计数后更新 `/var/backups/investment/latest.sqlite`。备份使用仅含表结构的模板 `/var/lib/investment/backup-schema.sqlite`。

在 AWS 手动备份并核验。需要异机副本时，在阿里云手动拉取。

```sh
# AWS
sudo systemctl start investment-backup.service
sudo python3 /opt/investment/current/manage.py verify /var/backups/investment/latest.sqlite

# 阿里云
sudo systemctl start investment-replica.service
sudo sha256sum /var/backups/investment-replica/latest.sqlite
```

恢复演练使用新文件，工具会拒绝覆盖存在的目标。在取得备份的 AWS 主机或相同版本的恢复环境中运行，下面以本机最近一次备份为例。异机副本可作为同一条 restore 命令的第一个参数。

```sh
sudo -i
drill_dir=$(mktemp -d /var/tmp/investment-restore-XXXXXXXX)
python3 /opt/investment/current/manage.py restore /var/backups/investment/latest.sqlite "$drill_dir/restored.sqlite"
python3 /opt/investment/current/manage.py verify "$drill_dir/restored.sqlite"
```

恢复生产时，将验证过的备份导入同一 MySQL 实例中的新数据库，核对数据、外键和结构版本。暂停网页与后台服务，保留切换前的备份及客户端配置，再更新两个服务共用的数据库配置并重新启动。用回环健康探针和两个 HTTPS 入口验证恢复结果。

恢复成功后检查私人登录、研究快照、任务和组合。旧备份包含当时的账户状态。如需撤销备份时的会话或重新初始化账户，使用 `investment-admin passwd`。运行中的任务会由新工作进程领取，已执行的持久化结果按事务提交。未完成委托重新检查下一可用交易日和资金。

只回滚应用版本时，在 AWS 执行以下命令。回滚使用当前安装器验证目标版本与在用数据库的兼容性。若将来数据库格式发生不兼容的变更，应先完成数据迁移。

```sh
sudo /bin/bash /opt/investment/current/ops/rollback
readlink -f /opt/investment/current
# 服务器 1 用 881，服务器 2 用 882
curl --fail -H 'Host: investment.zhongjiehuang.com' "http://127.0.0.1:${PORT:?选择本机端口}/healthz"
```

## 工作区和投资口径

登录后的五个入口共用 AWS 的研究资料与模拟策略账本。总览显示现金、风险、决策、基准、资料时间和任务心跳。认知页将当前经营披露、年度存货周转、研发费用率及相对价格变化连接到假设、反证与下一次核验。证据详情区分原件期间、首次公开时间和实际取得时间，年度资料旁列出较新的已核验披露。决策页支持核对候选、冻结假设和审批，另可展开 Apple 研究、情景估值及快照。学习页记录到期误差、反例、撤回和隔离方法竞争。验证页可切换历史留出与生产前瞻账本，逐日读数和缺口随队列更新。

只有人工批准的有效系统方案才能提交模拟委托。旧手动账户、历史委托、快照与结算可追溯。策略总仓位上限 70%，单名 20%，两位 SIC 行业 35%，无杠杆。组合现金零息、美元计价，证券与 SPY 均用拆股可比的价格回报，排除股息、税和换汇。模拟执行按下一共同交易日的开盘资料逐项核验，每单固定费用 0.50 美元、金额的 1 个基点及单向滑点 5 个基点。严格缺价或风险条件触发暂停。历史回放使用隔离账户及预定执行规则，生产成交另需人工审批。

估值情景用于长期现金流。交易概率的对象是未来 63 个共同交易日相对 SPY 的价格超额超过 13 个基点。增长、利润、估值分数、概率和策划仓位分别保存。到期经营结果按原指标验证。校准训练、随后验证和上线后的持续监控分别使用截至当时可见的资料，覆盖不足、漂移或资料过期可撤回。候选方法在独立于资金账本的影子环境内比较。系统从最近八个完整期间的已到期误差学习方向和幅度。至少六期同向，达到 25 基点时，可提出一条有界的估值偏差修正式，最大调整为正负五个百分点。同时锁定参照方法、SPY 持平基线及训练时表现最好的可比固定方法。未来八期逐期比较，漂移后可撤回。训练和对照未达门槛时保留弃答。自动研究按工作日美东 16:40 后的计划和 UTC 每日预算运行。来源失败时查任务的部分完成原因，可读已冻结资料。行情为已完成的交易日，未订阅交易所实时报价。

可选语言模型只整理研究草稿。在 AWS 通过受限编辑器设置仅 root 可读的 /etc/investment/model.env（INV_MODEL_KEY、INV_MODEL_NAME），重启本项目 web、worker 并在工作区配置每日调用限额。上游资料只从指定 HTTPS 来源读取。右上角显示数据库中的会话到期时间与实际 HTTPS 入口编号。

## 独立复核与清理

在项目根目录用下列命令复算原有留出、新增留出、正反例和完整的独立基准账本。登记时间、样本成员、历史公司行动和数据缺口见 [历史留出档案](archives/holdout_2025/README.md)。旧财务资料、审计及决策文本保留当时的内部规则标识。

```sh
python3 -B -m unittest discover -s tests -q
python3 -B -m strategy_replay --verify
python3 -B archives/holdout_2025/run.py --verify
python3 -B archives/holdout_2025/check.py
python3 -B verification/operations/independent.py
python3 -B verification/operations/method_experiment.py
```

回滚会冻结待复核的策略审批，恢复与其兼容的发行包时重新核对。恢复演练在独立的备份副本上检查旧版、新版以及审批保护。逐入口网页核验使用 [真实浏览器检查](verification/browser_workbench.py)，凭据通过隐藏输入读取。原始经营证据、预测、研究快照、审批、委托与学习记录保存在数据库和必要备份中。

完成恢复演练后，在 AWS 上先执行下列首项预览待退役的本项目源代码目录，第二项将其归档至 /var/backups/investment-retired，逐文件验证并移除旧部署目录。current、previous 和数据库继续保留。

```sh
sudo /opt/investment/current/ops/prune-releases
sudo /opt/investment/current/ops/prune-releases --apply
```
