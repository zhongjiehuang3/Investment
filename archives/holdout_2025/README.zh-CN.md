# 2025–2026 历史留出验证

[English](README.md) · [简体中文](README.zh-CN.md)

本轮在 2026 年 12 月 2 日 13:11:10 UTC 记录队列、方法、原摘要和策略源码指纹，13:12:19 UTC 开始抓取新的财务与行情档案。截止日为 2026 年 11 月 30 日。登记发生在本次取数之前，属于回顾性设计。原系统此前可能已展示其中部分证券或近期价格。

## 样本与时间

保留 2020 年公告中的 6 家，另取 2024 年两份标普道琼斯公告中全部 6 家 DJIA 新增和剔除公司。主结果始终包含 12 家。按三份公告划分的固定批次分别报告，剔除证券、退市证券和资料缺失记录均保留。[2020 年公告](https://press.spglobal.com/2020-08-24-Salesforce-com-Amgen-and-Honeywell-International-Set-to-Join-Dow-Jones-Industrial-Average) · [2024 年二月公告](https://press.spglobal.com/2024-02-20-Amazon-com-Set-to-Join-Dow-Jones-Industrial-Average-Uber-to-Join-Dow-Jones-Transportation-Average) · [2024 年十一月公告](https://press.spglobal.com/2024-11-01-NVIDIA-and-Sherwin-Williams-Set-to-Join-Dow-Jones-Industrial-Average-Vistra-to-Join-Dow-Jones-Utility-Average)

2021–2024 年以原六家按月重建校准历史。66 个分数中有 62 个标签在 2024 年末可观察，4 个跨越边界，排除在训练之外。其后四个评估队列从同一已冻结校准状态独立开始，只有新公开的经营证据可以按既有规则修订经营判断。月末纽约时间 16:40 冻结输入，下月首个共同开盘执行。标签截至含入场日在内的第 63 个共同交易日收盘，精确比较股票与 SPY 的价格回报差是否超过 13 个基点。

每组初始资金 100,000 美元。现金零息，股票和 SPY 均排除股息，每笔含 0.50 美元固定费、1 个基点佣金、单向 5 个基点滑点，整股执行。两个 SPY 对照按前一收盘冻结美元调仓预算。年度明细沿用前一年的持仓和现金，以前一收盘为基点；年度分段的峰值回撤从该年开始计算。

## 结果

| 预登记队列 | 收益可计量 | 完整策略 | 关闭经营证据 | 关闭学习 | 全额 SPY | 70% SPY / 30% 现金 |
| --- | --- | --- | --- | --- | --- | --- |
| 全 12 家 | 缺 WBA 日线和最终或有对价 | 缺失 | 缺失 | 缺失 | +24.20% | +16.78% |
| 2020 年 6 家 | 是 | 0.00% | 0.00% | 0.00% | +24.20% | +16.78% |
| 2024 年二月 2 家 | 缺 WBA 日线和最终或有对价 | 缺失 | 缺失 | 缺失 | +24.20% | +16.78% |
| 2024 年十一月 4 家 | 是 | 0.00% | 0.00% | 0.00% | +24.20% | +16.78% |

23 次月度观察跨越 479 个交易日。主队列的 276 条公司月记录中，可以计算 231 个到期价格标签，22 个仍未到期，8 个缺报价或退出价值，15 个在预定入场前已退市。具备数值输入分数的只有 27 条，其中 NVDA 23 条、AMGN 及 CRM 各 2 条。25 条具有期内已到期标签，最多选出 7 个时间不重叠的窗口。各队列均无通过校准的概率，Brier 分数和对数损失留空。可完整计量的两个批次均没有策略成交和可识别的消融收益差异。全额 SPY 最大回撤为 −18.94%，70% SPY 为 −13.50%。

研究系统在 2024 年 12 月 31 日针对 AMGN 的超额输入分数为 −3.70%，随后 63 日相对 SPY 为 +27.12%。同日 NVDA 的分数为 −19.35%，随后相对 SPY 为 −16.21%。两者均未发布交易概率。独立核对器直接比对了各自当时同一份申报的收入和经营利润，以及翌期开盘到到期收盘的数据。[AMGN 10-Q](https://www.sec.gov/Archives/edgar/data/318154/000031815424000044/amgn-20240930.htm) · [NVDA 10-Q](https://www.sec.gov/Archives/edgar/data/1045810/000104581024000316/nvda-20241027.htm)

## 资料缺口与公司行动

- WBA 于 2025 年 8 月 28 日开盘前停止交易。固定行情来源在此次取数中对原代码返回 404。收购时每股有 11.45 美元现金，另有一份最高 3 美元的不可转让权益。收购方在 2026 年 11 月 30 日仍表示分派金额和时间取决于多项因素。整个批次保留该证券和缺口，曲线仅给出共同起点，后续策略净值空缺。[收购完成公告](https://www.sycamorepartners.com/news-article/sycamore-partners-completes-acquisition-of-walgreens-boots-alliance) · [或有权益最新说明](https://www.sycamorepartners.com/news-article/villagemd-enters-into-definitive-agreements-to-sell-substantially-all-its-operations)
- HON 的两次分派在供应商中被合成为 1.061 和 0.9535 的价格调整因子。回放用供应商因子恢复原交易时股价，母股数量按交易所原件处理。2025 年 10 月 30 日分派 Solstice 后原母股数量不变，2026 年 6 月 29 日分派 Aerospace 后每两股合为一股。分派子公司股份的价值按登记的价格口径排除。[2025 年交易所公告](https://www.nasdaqtrader.com/TraderNews.aspx?id=ECA2025-559) · [2026 年交易所公告](https://www.nasdaqtrader.com/TraderNews.aspx?id=ECA2026-399)
- XOM 的 2026 年重组由原 CIK 34088 一股换取新 CIK 2115436 一股，保留原交易代码。仅在 2026 年 7 月 1 日 16:36:49 UTC 新发行人登记公开后切换财报来源。旧身份的报表不作为新主体此前已经核验的原件。[发行人提供的 8-K12B](https://investor.exxonmobil.com/sec-filings/all-sec-filings/content/0001193125-26-291990/d71068d8k12b.htm)

市场价格在研究期结束后统一下载，供应商后续修订和当日数据版本缺失仍可能影响重建。SEC 事实按 accession、期间、单位和接受时间核验，公司通过其他渠道先于 SEC 发布的信息可能未计入。样本只代表三份具体公告，各批次共享市场时段和训练先验。窗口没有重叠也不能单凭这一点认定样本在统计上独立。

## 复算与产物

在项目根目录运行以下命令。首项对原 2021–2024 档案使用当时冻结的策略代码。第二项用同一冻结版本复算新的四个队列。第三项仅靠标准库、原始归档和独立计算复核所有 276 条价格标签、两条基准的 479 日日度净值、费用、回撤、夏普、公司行动及正反例。

```shell
python3 -B -m strategy_replay --verify
python3 -B archives/holdout_2025/run.py --verify
python3 -B archives/holdout_2025/check.py
python3 -B -m unittest discover -s tests -p test_holdout.py
```

`registration.json` 固定协议指纹，`protocol.json` 含原结果和源码 SHA-256，`policy.zip` 是当时完整执行所需的项目源码。`sources/manifest.json` 记录原始公告、申报切片和行情档案；各切片均保存上游响应的地址、下载时间及 SHA-256。`corporate/manifest.json` 和 `corporate/exhibits.json` 记录企业行动与发行人正文。`observations.json.gz` 保存时点决策、观察和模拟账本，`independent.json` 保存独立核对结果。`data/holdout.json` 给验证页提供摘要、各期指标、例证及来源，`data/holdout_curves.json` 给出共同起点及逐日六组净值。若要取得另一个下载版本，向空目录运行 `fetch.py --output`，原报告不会自动改用新资料。
