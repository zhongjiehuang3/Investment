# 固定研究范围的历史策略回放

[English](README.md) · [简体中文](README.zh-CN.md)

这项回顾性实验于 2026 年 12 月 2 日登记后取数。样本是 2020 年 8 月 24 日标普道琼斯指数公告同时列出的三家新增和三家剔除公司。研究期间始终保留这六家，XOM 使用当时 Exxon Mobil Corporation 的 CIK 34088。范围只代表这一次公告涉及的证券。原始公告、2021 年交易日历和 2022–24 年交易日历均可核对。[成分变更公告](https://press.spglobal.com/2020-08-24-Salesforce-com-Amgen-and-Honeywell-International-Set-to-Join-Dow-Jones-Industrial-Average) · [2021 年交易日历](https://ir.theice.com/press/news-details/2020/NYSE-Group-Announces-2021-2022-and-2023-Holiday-and-Early-Closings-Calendar/default.aspx) · [2022–24 年交易日历](https://s2.q4cdn.com/154085107/files/doc_news/NYSE-Group-Announces-2022-2023-and-2024-Holiday-and-Early-Closings-Calendar-2021.pdf)

## 资料与时间

`protocol.json` 冻结范围、日期、成本、对照及统计口径。`manifest.json` 校验每份压缩源文件展开后的 SHA-256。每个档案还记录原始响应的 URL、获取时间、字节数及 SHA-256。`sec-*.json.gz` 保留原始 accession 与公开时间、同一备案的美元及股数事实。`statement_bindings.json` 列出 9 份逐份复核的资产负债表行，回放会逐项匹配原始 XBRL 数值。其余缺项维持未知。[SEC 数据接口](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)

`notices-manifest.json` 和 `notices-*.json.gz` 封存六个历史 CIK 各自的 SEC 8-K、8-K/A 索引。合并 main submissions 和与研究时间相交的历史分片后保留 510 条备案，含两端日期缓冲。截至 2024 年 12 月 31 日，154 条已受理备案列有 Item 2.02。每个决策只核对该时刻已经公开的索引和财报。已公布业绩而同口径数字尚未核对时暂停旧假设；事项日期和财务期末分别记录。公开索引和行情均为事后下载，无法确认新闻稿是否比提交 SEC 更早。重取单独的新版本可运行 `python3 -B archives/replay_v2/fetch_results_notices.py --output /tmp/investment-notices-new-vintage`。[SEC 申报数据](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)

`market-*.json.gz` 保留七个证券各 1,510 个历史交易日的美元开收盘、成交量及拆股。下载发生在研究期之后，供应商日后更正价格的影响无法彻底排除。使用后续拆股记录恢复历史名义股本单位，再按各决策日已经生效的拆股计算可比收益。每月末按该日收盘形成决策。次月首个共同开盘执行，观察至包括入场日在内的第 63 个共同交易日收盘。用交易所日历检查全队列的报价连续性。若缺失行情、停牌或退市残值影响完整性，该期策略绩效标为不可识别，同时保留证券及资料缺口。[SPY 历史行情](https://finance.yahoo.com/quote/SPY/history/)

2021–22 年为训练期，2023 年为验证期，2024 年为封存测试期。每段独立从 100,000 美元开始。训练及验证只冻结能在本段内到期的标签。验证与测试使用首个决策时已经可得的概率校准，之后公开的经营资料仍会按事先确定的规则验证或暂停经营假设。跨期、来源冲突、数量不足或预测弃答均有明确状态。观察窗重叠的多条预测不会增加独立训练期数。事后重建的接收时刻表示在原申报已公开的条件下模拟研究员可见，不能用作当年实际抓取日志。

## 结果与复算

2024 封存期有 252 个交易日，12 次月度决策，23 个可计算的超额输入分数。19 个标签在本段结束前可核验，4 个越界。6 家公司合计 72 次月度观察中，31 次有已公布业绩待同口径核验，41 次已核对。校准没有产生可发布概率，Brier 分数和对数损失留空。完整策略与两个消融组均持现金。全额 SPY 的含成本价格回报为 23.98%，最大回撤为 −8.38%。70% SPY 与 30% 现金为 16.48%，最大回撤为 −5.95%。两项对照在上一收盘确定美元调仓额，到下一开盘按成本和可用现金换算为整数股。现金的价格回报和回撤均为 0%，零波动使夏普比率无定义。经营证据改变了 7 个封存期输入分数，这期数据还不能区分其交易收益增量。

发布前完成全部策略判断、费用结算和标签判定，再将输出浮点数字按其原单位保留 12 位小数，取最接近值、恰好居中时取偶数。13 基点标签使用原始开收盘的十进制精确不等式。原始文件、数值缺项、日期、真假标签和决策状态沿原值逐字节核验。摘要和明细分别计算 SHA-256，可在不同 Python 运行时核对。

在项目根目录依次运行下列命令。第一项重建并比对全部历史结果，第二项只靠原始申报、行情和标准库重算正反例。第三项覆盖未来数据隔离、63 日口径、缺报价阻断、费用和空值。

```shell
python3 -B -m strategy_replay --verify
python3 -B archives/replay_v2/check_examples.py
python3 -B -m unittest discover -s tests -p test_strategy_replay.py
```

`results.json.gz` 保存每份月度输入可用时间、经营来源、概率或弃答、事后标签，以及六组逐日净值和模拟成交记录。`examples.json` 给出最早可复算的正、反经营预测及指标向上、向下的两次市场观察。两类例子分别用后续原始报表和开收盘核验。网页只读取 `data/strategy_replay_v2.json`。若需要另存新一版原始响应，可执行 `python3 -B archives/replay_v2/fetch.py --output /tmp/investment-replay-new-vintage`，指定目录须为空。

独立复核还追踪了 RTX 在 2021 年 1 月 26 日提交的业绩公告。1 月 29 日决策时保留待核对，2 月 8 日 10-K 受理，2 月 26 日决策已经能见到该年报；期间未发现另一份 Item 2.02。两次申报均逐项比对接受时间、accession 和原始正文链接。[业绩公告](https://www.sec.gov/Archives/edgar/data/101829/000010182921000004/rtx-20210126.htm) · [2020 财年 10-K](https://www.sec.gov/Archives/edgar/data/101829/000010182921000008/rtx-20201231.htm)
