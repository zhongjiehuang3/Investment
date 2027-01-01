# Investment

[English](README.md) · [简体中文](README.zh-CN.md)

[打开 Investment](https://investment.zhongjiehuang.com/) · [运维手册](OPERATIONS.zh-CN.md) · [集成核验](verification/INTEGRATION.zh-CN.md) · [历史留出档案](archives/holdout_2025/README.zh-CN.md)

Investment 是私人企业研究、现金流估值和模拟投资决策工作区。可核查原始披露、记录假设，并将预测与后续实际结果比较。交易为模拟交易，提交委托前需要审批。

## 语言和记录

默认显示英文。选择「中文」或使用 `?lang=zh` 切换到中文，选择「English」或使用 `?lang=en` 切回英文。只允许必要 Cookie 时，语言选择通过网址传递。允许保存偏好时，浏览器可以记住设置。切换语言会保留证据、个人笔记、数据库标识和历史观测值。

## 开发

[`server.py`](server.py) 处理请求。[`worker.py`](worker.py) 从队列领取任务，写入进度或结果前核对租约。[`workbench.py`](workbench.py) 为[浏览器界面](static/)准备记录。各项结果的输入和适用时点见[估值参数和单位](OPERATIONS.zh-CN.md#估值参数和单位)与[回放窗口和排除规则](verification/INTEGRATION.zh-CN.md#回放窗口和排除规则)。

### 在本机安装和运行

使用独立的虚拟环境和开发数据库。使用本地 SQLite 时请保持 `INV_MYSQL_CONFIG` 未设置。在未加载生产配置的终端中，进入仓库根目录执行以下命令。

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install --require-hashes -r requirements.txt
export INV_DB="$PWD/.local/investment-dev.sqlite"
export INV_DEV=1
python3 manage.py init
python3 manage.py passwd
python3 server.py
```

打开[本地工作区](http://127.0.0.1:19473/)。服务器监听 `127.0.0.1`，默认端口为 `19473`，可用 `INV_PORT` 指定其他端口。后台工作进程独立运行。`INV_DEV=1` 仅用于本机 HTTP 开发。

### 离线检查

在仓库根目录激活虚拟环境，保持 `INV_MYSQL_CONFIG` 未设置。Python 测试使用隔离数据库。Node.js 运行语言测试并检查前端模块语法。

```sh
python3 -B -m unittest discover -s tests -q
python3 -B -m unittest discover -s ops/cluster
node --test tests/language.test.mjs
node --check static/app.js
node --check static/language.js
node --check static/research-text.js
node --check static/research.js
node --check static/workbench.js
```

先核对[原始回放](archives/replay_v2/README.zh-CN.md)，再核对[登记的留出样本](archives/holdout_2025/protocol.json)并独立复算。两次回放均使用 `archives/holdout_2025/policy.zip` 中的冻结策略。如有文件缺失或校验值不符，请报告差异并保留原档案。

```sh
python3 -B -m strategy_replay --verify
python3 -B archives/holdout_2025/run.py --verify
python3 -B archives/holdout_2025/check.py
```

## 运维

Python 请求处理程序和后台工作进程共享数据库。生产环境使用两台 Tomcat 网关，共用服务器 2 的一个 MySQL 库。私密配置和机主自行管理的恢复副本均在部署包外保存。滚动发布、健康检查和恢复步骤见[运维手册](OPERATIONS.zh-CN.md)。

[实时监控面板](https://www.zhongjiehuang.com/zh/observability/)记录入口、Tomcat、WSGI 和 MySQL 耗时。先部署兼容旧协议的 [`bridge.py` 读取端](ops/tomcat/bridge.py)，再部署 Servlet。仅在内部对端字段附加经过验证的网关标识，读取端在调用 WSGI 前将其移除。计时数据不含 SQL 及参数。

## 发布与恢复

每次发布记录 Git 提交、UTC 时间和包摘要。撤回程序不会撤回持仓或决策记录。数据库单独在服务器外按时间加密备份，并隔离试恢复。
