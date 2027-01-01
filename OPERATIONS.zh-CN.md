# Investment 运维与研究口径

[English](OPERATIONS.md) · [简体中文](OPERATIONS.zh-CN.md)

生产域名为 [investment.zhongjiehuang.com](https://investment.zhongjiehuang.com)。登录账号为机主指定的邮箱，网站密码保存在机主 Mac 的登录钥匙串，对应服务名与域名一致、账户名与网站邮箱一致。网页关闭注册，账户重置从 AWS 的 SSH 管理通道完成。

```sh
sudo investment-admin passwd
```

命令保留当前账户名，隐藏密码输入并要求确认。若同时变更单一账户的名称，使用 `sudo investment-admin passwd --username 新邮箱`。重置成功会注销现有网页会话，再由机主更新自己的密码管理器。

## 生产拓扑

| 主机 | 职责 | 状态和端口 |
| --- | --- | --- |
| 服务器 2 · AWS | 本地 Nginx、Tomcat、研究工作进程、自动调度、MySQL 业务库 | 共享 Tomcat 的 HTTP 入口在 127.0.0.1:882。 |
| 服务器 1 · 阿里云 | 本地 Nginx、Tomcat 和研究工作进程 | 共享 Tomcat 的 HTTP 入口在 127.0.0.1:881。业务库通过 SSH 隧道连接 AWS MySQL。 |

两个 A 记录的 TTL 为 600 秒。检查时没有 AAAA 或 CNAME。两台服务器分别持有本域名证书。HTTP 跳转到 HTTPS，ACME 挑战可以在任一入口完成。浏览器 Cookie 绑定同一域名，认证、写入与任务共用 AWS 的主库。AWS 主机中断时，两个入口的应用都需要等待主机恢复或人工恢复备份。

每台只运行一个 `tomcat.service`。Nginx 在本机转发和跨机回退时都保留 `Host: investment.zhongjiehuang.com`，同一连接器按域名选择应用。Investment 的虚拟主机加载 `/opt/investment/current/tomcat/ROOT.war`，默认虚拟主机继续提供个人网站、Ternvane 等应用。新增节点时把 `ops/tomcat/host.xml` 中的 Host 放到现有 Catalina Engine 内一次，保留默认 Host、集群配置和连接器。

Servlet 通过 `/run/investment-wsgi.sock` 将单次请求交给 `investment-wsgi.service`。systemd 管理本机套接字，只有 root 和 tomcat 组可连接。单个 Python 进程使用两个线程，各自只复用已成功提交的空闲数据库连接。数据库配置由 Investment 账户读取。Servlet 最多等待 25 秒，失败不自动重放，写入超时需先核对已提交记录。两台共用服务器 2 上的 `investment_app`。

### 按负载分配任务

`investment-worker.service` 通过 `INV_DYNAMIC_TASKS=1` 启用分配。空闲时约每 8 秒发布本机 CPU、1 分钟负载、内存与压力合成的分数。分数越低越空闲。[`dispatch_load.py`](dispatch_load.py) 接受采样时间比当前时间最多早 25 秒或晚 3 秒的记录，允许节点间存在时钟偏差。分数和任务归属保存在既有 `meta` 表。

自动调度、行情结算和最终策略事务只由节点 2 执行。分派器也支持节点 1 和 4 采集资料。采集节点将资料和交回节点 2 的任务状态在同一事务内提交。[`worker.py`](worker.py) 只复用任务编号一致、距提交时间 0 到 900 秒（含两端）的结果，成功后清除传递数据。更新进度、安排重试和写入最终结果时都要核对运行中任务的租约标识。丢失租约的进程不得提交。检查 `journalctl -u investment-worker` 中的 `claim` 记录及最终任务状态。

滚动更新前先确认两个队列无排队或执行中的任务。先更新服务器 2 再更新服务器 1，每次都检查健康和任务记录。回退前等交接完成，再逐台部署兼容版本。紧急停用动态分配时，在两台工作进程的 systemd 覆盖配置中设置 `INV_DYNAMIC_TASKS=0`，按同样顺序重新加载和重启 worker。

### 两个入口的只读请求

两台的 `zh-app-balance@节点号.service` 每 10 秒左右核验两个应用的实际访问状态和主机指标。Nginx 只对清单内的 GET 分流，一次跨机失败可回到本机。登录、审批等写请求不转发或重放。两台分别查看 `/run/zh-app-balance/state.json` 和 `/var/log/nginx/zh-timing/zh-investment-timing.log`。分流值 0 到 4 各对应约四分之一的增量。停用控制服务会移除临时标记，入口改回本地处理。任务调度开关与入口相互独立。

控制服务与路由脚本在开发项目的 `ops/cluster`，单独发布到 `/opt/zh-app-balance/releases` 下的新目录。确认两台现有 HTTPS 模板与两个后端均可用，再逐台运行该目录的 `bash install.sh 节点号`。安装器以非特权账户在回环地址测试两个域名交替转发和目标断连，再检查配置并重载。不要同时重新生成两台的入口。

### 计时日志与应用准入

Investment 和 Ternvane 的计时日志放在 `/var/log/nginx/zh-timing/`。轮转时保留目录，只替换文件。启用 `ProtectSystem=strict` 后，单文件可写挂载会跟随旧文件。轮转后，准入服务校验配置时无法打开新日志，随后清空健康结果并返回 HTTP 503。

首次安装前，将 `ops/cluster` 下的文件以 root 身份、0644 权限部署到以下位置。准入服务只需要这个计时日志子目录的写权限。

| 源文件 | 目标路径 |
| --- | --- |
| `zh-timing.tmpfiles` | `/etc/tmpfiles.d/zh-timing.conf` |
| `zh-timing.logrotate` | `/etc/logrotate.d/zh-timing` |
| `zh-read-timing.conf` | `/etc/systemd/system/application-admission.service.d/zh-read-timing.conf` |

执行 `systemd-tmpfiles --create /etc/tmpfiles.d/zh-timing.conf` 和 `systemctl daemon-reload`。升级现有节点时，同步更新两份生效的 server 配置片段中的日志路径，保留现网追踪请求头。在准入服务的文件系统限制下校验候选配置，逐台重启准入服务与依赖它的 Nginx。旧日志继续按原有规则轮转。

用 root 执行 `bash test_timing_rotation.sh`，通过临时日志和临时 systemd 单元对比两种规则。检查连续两次探测成功、准入结果新鲜、本机四个应用全部通过、HTTPS 可用且新日志有写入，再操作下一台。仅在普通 root 终端校验会漏掉挂载限制。

## 源码、更新与迁移

本机项目根目录包含后端模块、`static/`、`data/`、`tests/` 与 `ops/`。生产目录为 `/opt/investment/releases/<内容摘要>`，`current` 指向运行版本。每台服务器通过 `/etc/investment/mysql.env` 指定节点编号和私有客户端配置。服务器 2 直接使用 MySQL 的 Unix 套接字。服务器 1 通过 `investment-db-link.socket` 使用专用 SSH 通道，校验 MySQL 的 CA 和服务器身份。服务器 2 的通道公钥限定为连接 MySQL Unix 套接字的命令。网页静态资源使用本域名，私有页面和 API 禁止缓存。

服务器 1 的 SSH 通道单元使用 `/etc/investment-ssh/destination.env` 和 `ssh.conf`。保持主机指纹固定、私钥仅通道账号可读、客户端套接字仅 Investment 服务可读写。发行包部署后，在切 HTTPS 入口前分别核对本机健康检查和两端看到的 MySQL 实例标识。

两台服务器的 `investment-db-link-cleanup.timer` 每分钟检查一次运行目录。旧版 systemd 累积到 1,000 个数据库连接目录时，清理已结束、超过 10 分钟的空目录，防止 `/run` 的文件条目耗尽。

在隔离环境中，从项目根目录执行本地检查。

```sh
python3 -m unittest discover -s tests -q
node --check static/app.js
node --check static/research.js
node --check static/workbench.js
```

生产发布时，SSH 必须通过本机已核对的主机密钥校验。先核验服务器 2 的更新结果，再更新服务器 1。

```sh
python3 ops/deploy.py "$INV_SERVER_2" --identity "$INV_SSH_IDENTITY"
python3 ops/deploy.py "$INV_SERVER_1" --socket "$INV_SSH_SOCKET"
```

发行包按白名单构建，不包含本机凭据、浏览器状态、截图、临时数据库或虚拟环境。安装器验证依赖散列和数据库版本，然后原子切换目录并重启 Python 请求处理和研究进程。WAR 改变时逐台重启共享 Tomcat，复核同机其他应用后再操作下一台。只使用包含共享 Tomcat 配置的版本回滚。它会检验回环健康接口，健康检查失败且有上一版时切回。发布和版本回滚沿用在用数据库。生产库结构版本记录在 `investment_schema`。未来若更改表结构，发布版本须增加迁移，并提前验证旧代码的读写兼容性。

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

## 恢复与保留策略

机主在本机通过 OneDrive 自行管理恢复副本。生产服务器不保留数据库转储、异机副本、历史配置和上一个应用版本。运行时使用的空库结构模板须保留。

发布期间若健康检查失败，安装器自动切回尚未退役的原版本。新版本通过检查后，安装器删除本次替换的旧版本。日后如需回退，请从源码重新部署兼容版本。跨策略版本回退前冻结待复核审批，恢复后重新核对。

在隔离环境恢复数据，检查库结构版本、记录数、外键、研究快照、任务、模拟持仓和登录。切换前停止写入。旧数据可能包含历史会话，必要时重置密码使其失效。

## 工作区和投资口径

登录后的五个入口共用 AWS 的研究资料与模拟策略账本。总览显示现金、风险、决策、基准、资料时间和任务心跳。认知页将当前经营披露、年度存货周转、研发费用率及相对价格变化连接到假设、反证与下一次核验。证据详情区分原件期间、首次公开时间和实际取得时间，年度资料旁列出较新的已核验披露。决策页支持核对候选、冻结假设和审批，另可展开 Apple 研究、情景估值及快照。学习页记录到期误差、反例、撤回和隔离方法竞争。验证页可切换历史留出与生产前瞻账本，逐日读数和缺口随队列更新。

### 估值参数和单位

[`finance.py`](finance.py) 中的 Apple 估值以所选资料版本的最近一期年报为基础。默认经营利润率为经营利润除以收入。其余默认假设为收入年增长率 6%、税率 20%、再投资率 22%、加权平均资本成本（`wacc`）9% 和永续增长率（`terminal`）2.5%。用户可以在 `BOUNDS` 规定的范围内调整假设。各项比率按小数保存。

1. 逐年预测未来五年的收入。每年的企业自由现金流（FCFF）等于税后经营利润减去再投资额。
2. 终值按 `FCFF₅ × (1 + terminal) / (wacc − terminal)` 计算。折现率必须高于永续增长率。将逐年现金流和终值折现至报告财年末。
3. 企业价值加上现金和有价证券，减去债务，再除以期末股数。金额以百万美元计，股数以百万股计，结果为美元每股。缺少债务或股数时，基准估值留空。

策略使用 [`strategy_engine.py`](strategy_engine.py) 和 `POLICY` 中的假设，结合历史收入与永续增长率先验估计增速，采用近三年经营利润率的中位数，并用经营现金流减资本开支交叉核对 FCFF 估值。策略将折现后的现金流价值滚算至报价日，再在经营估值中加回净现金。[63 个交易日的策略](strategy_v2.py) 将估值分数与校准后的概率分开记录。

### 模拟委托与成交

只有人工批准的有效系统方案才能提交模拟委托。旧手动账户、历史委托、快照与结算可追溯。策略总仓位上限 70%，单名 20%，两位 SIC 行业 35%，无杠杆。组合现金零息、美元计价，证券与 SPY 均用拆股可比的价格回报，排除股息、税和换汇。

策略模拟成交按下一共同交易日的开盘资料逐项核验，每单固定费用 0.50 美元、金额的 1 个基点及单向滑点 5 个基点。缺价或触及风险限制可能暂停执行。旧手动账户停止接收新单，[`portfolio.py`](portfolio.py) 仍按收盘价结算已有委托。历史回放使用隔离账户及预定执行规则。

### 预测与验证

估值情景用于长期现金流。交易概率衡量未来 63 个共同交易日内，个股价格回报与 SPY 同期回报之差严格大于 13 个基点的可能性。增长、利润、估值分数、概率和目标仓位分别保存。到期经营结果按原指标验证。校准训练、随后验证和上线后的持续监控分别使用截至当时可见的资料，覆盖不足、漂移或资料过期可撤回。

候选方法在独立于资金账本的影子环境内比较。系统从最近八个完整期间的已到期误差学习方向和幅度。至少六期同向，达到 25 基点时，可提出一条有界的估值偏差修正式，最大调整为正负五个百分点。同时锁定参照方法、SPY 持平基线及训练时表现最好的可比固定方法。未来八期逐期比较，漂移后可撤回。训练和对照未达门槛时保留弃答。

自动研究按工作日美东 16:40 后的计划和 UTC 每日预算运行。来源失败时查任务的部分完成原因，可读已冻结资料。行情为已完成的交易日，未订阅交易所实时报价。

可选语言模型只整理研究草稿。在 AWS 通过受限编辑器设置仅 `root` 可读的 `/etc/investment/model.env`（`INV_MODEL_KEY`、`INV_MODEL_NAME`），重启本项目的 Web 服务和工作进程，并在工作区配置每日调用限额。上游资料只从指定 HTTPS 来源读取。右上角显示数据库中的会话到期时间与实际 HTTPS 入口编号。

## 独立复核与清理

在项目根目录用下列命令复算原有留出、新增留出、正反例和完整的独立基准账本。登记时间、样本成员、历史公司行动和数据缺口见 [历史留出档案](archives/holdout_2025/README.zh-CN.md)。旧财务资料、审计及决策文本保留当时的内部规则标识。

```sh
python3 -B -m unittest discover -s tests -q
python3 -B -m strategy_replay --verify
python3 -B archives/holdout_2025/run.py --verify
python3 -B archives/holdout_2025/check.py
```

以下脚本还会用隔离测试输入运行受控实验，结果仅适用于对应的测试场景。

```sh
python3 -B verification/operations/independent.py
python3 -B verification/operations/method_experiment.py
```

回滚会冻结待复核的策略审批，恢复与其兼容的发行包时重新核对。恢复演练在独立的备份副本上检查旧版、新版以及审批保护。逐入口网页核验使用 [真实浏览器检查](verification/browser_workbench.py)，凭据通过隐藏输入读取。原始经营证据、预测、研究快照、审批、委托与学习记录保存在数据库和必要备份中。

### 清理非活动版本

先预览待退役的应用目录。确认无误后执行第二条命令，删除已核验的非活动版本。保留运行目录和业务库，不生成归档。

```sh
sudo /opt/investment/current/ops/prune-releases
sudo /opt/investment/current/ops/prune-releases --apply
```
