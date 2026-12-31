# Investment

[English](README.md) · [简体中文](README.zh-CN.md)

[实时监控面板](https://www.zhongjiehuang.com/zh/observability/)记录入口、Tomcat、WSGI 和 MySQL 耗时。先部署兼容旧协议的 bridge.py 读取端，再部署 Servlet。仅在内部对端字段附加经过验证的网关标识，读取端在调用 WSGI 前将其移除。计时数据不含 SQL 及参数。

[打开 Investment](https://investment.zhongjiehuang.com/) · [运维手册](OPERATIONS.zh-CN.md) · [集成核验](verification/INTEGRATION.zh-CN.md) · [历史留出档案](archives/holdout_2025/README.zh-CN.md)

Investment 是私人企业研究、现金流估值和模拟投资决策工作区。可核查原始披露、记录假设，并将预测与后续实际结果比较。交易为模拟交易，提交委托前需要审批。

## 语言和记录

默认显示英文。选择「中文」或使用 `?lang=zh` 切换到中文，选择「English」或使用 `?lang=en` 切回英文。只允许必要 Cookie 时，语言选择通过网址传递。允许保存偏好时，浏览器可以记住设置。切换语言会保留证据、个人笔记、数据库标识和历史观测值。

## 开发

使用虚拟环境和 `requirements.txt` 中锁定的依赖。在项目根目录使用隔离测试库进行核验。

```sh
python3 -B -m unittest discover -s tests -q
python3 -B -m strategy_replay --verify
node --check static/app.js
node --check static/research.js
node --check static/workbench.js
```

Python 请求处理程序和后台工作进程共享数据库。生产环境使用两台 Tomcat 网关，共用服务器 2 的一个 MySQL 库。私密配置和机主自行管理的恢复副本均在部署包外保存。滚动发布、健康检查和恢复步骤见运维手册。

## 发布与恢复

每次发布记录 Git 提交、UTC 时间和包摘要。撤回程序不会撤回持仓或决策记录。数据库单独在服务器外按时间加密备份，并隔离试恢复。
