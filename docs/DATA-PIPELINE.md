# 数据管线与自动化

## 生成链路

```
Cloudflare Worker（每 5 分钟轮询，命中时点才触发）
  └─ GitHub Actions `daily-refresh.yml`
       ├─ scripts/check_freshness.py --plan    判断这轮该做什么
       ├─ scripts/fetch_real_data.py           行情主体 → public/data.json
       ├─ scripts/fetch_surgery_data.py        封成比 / 北向 → public/surgery.json
       ├─ scripts/fetch_rotation_ths.py        板块日线 → public/rotation.json
       ├─ scripts/fetch_calendar.py            日历归档 → public/calendar/
       ├─ scripts/fetch_monthly_stocks.py      个股月榜 → public/monthly/
       ├─ scripts/margin_history.py            融资融券历史
       └─ scripts/check_freshness.py --gate    新鲜度校验（不达标整档变红）
```

产物提交回仓库后，Cloudflare Pages 自动构建部署。

## 脚本职责

| 脚本 | 产出 | 说明 |
|---|---|---|
| `fetch_real_data.py` | `data.json` | 行情主体。指数、涨跌家数、涨跌停、成交额、历史曲线、全市场快照 |
| `fetch_surgery_data.py` | `surgery.json` | 涨停封成比评级、北向资金 |
| `fetch_rotation_ths.py` | `rotation.json` | 同花顺板块日线，滚动 120 个交易日，增量优先 |
| `fetch_rotation.py` | 无 | 已停用（旧东财数据源），保留文件但无调用方，不要接回 |
| `fetch_calendar.py` | `calendar/` | 按日分片归档，只新增不改写历史文件 |
| `fetch_monthly_stocks.py` | `monthly/` | 个股月榜，当月满 5 个交易日后生成，跨月定格 |
| `margin_history.py` | `data.json` 内字段 | 融资余额与流向，双源互备（金十镜像 + 交易所） |
| `backfill_margin.py` / `backfill_market_day.py` | 覆盖已有字段 | 历史回补工具，手工执行，不在自动链路里 |
| `check_freshness.py` | 退出码 + Job Summary | 判断该跑哪档、校验数据是否新鲜 |
| `market_temperature.py` | — | 温度算法参考实现，实际由前端 `market_temperature.ts` 同口径计算 |
| `dragon_tiger_interpreter.py` | 龙虎榜解读 | 由 `fetch_real_data.py` 调用 |

## 时点与保护

所有生成入口都有一层盘中保护：**交易日 09:00–15:05 拒绝运行**。

原因：盘前接口会把快照重置为「现价 = 昨收、涨跌幅 0、成交额 0」，盘中则是未收盘数据；两者被写进 `data.json` 后，前端会把它当成收盘真值展示一整天。2026-10-23 与 11-17 各出过一次。

另外三条：

- **15:05 之前**：`tradeDate` 取「上一个已收盘的交易日」，不是日历今天。跨零点或凌晨补跑时尤其重要，否则会把昨天的数据标成今天。
- **周末与节假日**：脚本直接退出，不写文件。
- **板块日线**：同花顺行业/概念日线常在收盘次日才发布，脚本会检查当日覆盖率，低于 90% 拒绝写入，保留上一份完整归档。

## 自动化时点

GitHub Actions 由 Cloudflare Worker 触发，Worker 每 5 分钟被 cron 唤起一次，只有落在下面时点才真正调用 Actions：

| 时点（东八区） | 用途 |
|---|---|
| 15:10 / 15:40 / 16:10 | 收盘数据（多档冗余，前一档失败后一档补） |
| 18:05 | 龙虎榜 |
| 21:30 | 融资数据 |
| 22:10 | 兜底重跑 |

免费账户的 cron 触发器只有 5 条名额，所以采用「单条高频轮询 + 内部判时点」，不要为此新增 cron 表达式。

## 常见故障与排查

**页面数据停在昨天**
1. 看 GitHub Actions 最近一次运行是否成功（定时任务延迟很常见，可能拖到深夜甚至次日）；
2. 看 `data.json` 的 `generatedAt` 是否早于上一交易日 15:05 —— 早于就是盘中误跑，需要在 15:05 后重跑 `fetch_real_data.py`；
3. 跑 `python3 scripts/check_freshness.py --gate` 看具体哪类数据落后。

**板块轮动页空白或数据残缺**
`rotation.json` 被「成功率不足」的残缺归档覆盖过。脚本有最低成功率门槛，但历史上出现过整份被覆盖的情况，此时用 `--days 120` 全量重建。

**融资流向长期不动**
第三方镜像可能停更。脚本已做双源互备，仍不动时检查 `check_freshness.py` 里融资流向的落后天数告警（落后 ≥2 个交易日直接判失败）。

**涨跌家数与同花顺对不上**
统计口径只算 A 股个股，剔除 ETF/LOF/债券/货币基金；北交所计入。差异通常来自数据源口径而非代码。

**ETF 数量异常**
历史上出现过东方财富接口失败后回退新浪节点（938 只，成分不同）导致数量骤降。现在用并集合并 + 腾讯重算，并加了 <1400 只即判失败的保护。

## 手工重跑

```bash
# 必须 15:05 之后
python3 scripts/fetch_real_data.py
python3 scripts/fetch_surgery_data.py
python3 scripts/fetch_rotation_ths.py --days 120
python3 scripts/fetch_calendar.py
python3 scripts/check_freshness.py --gate
```

`refresh_data.sh` 把上述步骤串成一条（同步远端 → 跑脚本 → 提交），本地跑完记得核对 `git diff` 里 `data.json` 的 `tradeDate` 与 `generatedAt` 是否为当日盘后。
