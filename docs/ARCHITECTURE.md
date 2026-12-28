# 架构与前端分层

## 分层

```
App.tsx                    路由 + 全局 Context（useLive 的数据源）
 ├─ Layout.tsx             侧栏导航、情绪温度计、页脚
 ├─ pages/*.tsx            页面，只负责取数与呈现
 ├─ hooks/useLiveData.ts   实时轮询 → 与静态数据合并 → 交给页面
 └─ data/
     ├─ loader.ts          data.json（盘后快照）
     ├─ live.ts            行情接口直连（交易时段）
     └─ rotationData.ts    rotation.json（按需加载，不进首屏）
```

页面不直接 `fetch`，一律从 `App` 的 Context 或 `loader` 取；只有轮动档案因为 `rotation.json` 较大（约 650KB）走独立按需加载。

## 实时数据如何与静态数据合并

`useLiveData` 维护一份 `LiveSnapshot`，按三个频率轮询：

| tick | 频率 | 内容 |
|---|---|---|
| indexTick | 10s | 7 个核心指数（腾讯 `qt.gtimg.cn`） |
| marketTick | 60s | 全市场涨跌家数与涨跌停（腾讯/sina） |
| slowTick | 60s | 申万行业、概念、地域板块、ETF/可转债分布（东财） |

合并规则（`mergeLiveData`）：

- **sticky**：某项请求失败时保留上一个成功值，不把页面打回空值。判断"失败"不能只看 `> 0`，否则真实的 0（例如某天 0 跌停）会被当成无数据。
- **快照可信度**：涨跌家数全 0 视为限流，不覆盖静态值；只有涨跌家有数时才信任同批次的涨跌停数。
- **盘后兜底**：15:05 之后若 `data.json` 仍是上一交易日，会补拉一轮当日收盘，只拉一次、成功即停，避免盘中假快照覆盖。
- **非交易时段**：不创建定时器，避免无意义请求。

## 盘后数据是否"今日有效"

必须同时满足两条，缺一不可：

1. `tradeDate` 等于今天；
2. `generatedAt` 不早于当日 15:05（`isPostCloseSnapshot`）。

只看 `tradeDate` 会把「上午 10 点误跑出来的半天快照」当成收盘真值，2026-10-23 出过一次全站显示上午数据的事故。

## 板块轮动的窗口对齐（重要）

`SectorEventSeries` 里的 `days / pctInWindow / events / rankUpOn` 是按「该板块**有数据的**交易日」压缩存储的，长度不等于窗口交易日数。覆盖率 100% 时两者巧合相等，覆盖率低的板块会整体错位。

因此任何「按窗口第几列/第几天」取值的代码，必须先经 `ruleEngine.toWindowView()` 拿对齐视图，禁止直接按下标访问。

同类纪律：

- 净值与回撤只有一套实现：`analytics.buildNavSeries()` + `maxDrawdownOf()`，缺失日沿用前值，不当作 0 收益。
- 相对基准两种口径要显式区分：`simple`（累计差）与 `netValue`（净值比）。
- 事件间隔 `gap` 与空档天数 `empty = gap - 1` 是两个指标，分别命名。

## 图表

`src/components/EChart.tsx` 统一注册 ECharts 模块，只注册实际用到的：`line / bar / treemap` + `grid / tooltip / legend / dataZoom / markPoint / title / axisPointer / graphic`。

- 新增图表类型时必须在这里补注册，否则运行时静默不渲染。
- `echarts-for-react` 的入口必须用 `esm/core`；`lib/core` 是 CommonJS，ESM 下会拿到 `{ default: 组件 }` 导致 React error #130、整站白屏。

## 性能约束

首屏资源在弱网下非常敏感，改动 `vite.config.ts` 或引入大依赖前先看构建产物：

- 首屏 JS 分为 `echarts-vendor` 与 `vendor` 两块，**不要再细分**。弱网下请求数比体积更要紧，每多一个请求就多一次可能失败的机会。
- 新增体积超过 100KB 的依赖前，先确认能否按需引入。

## 状态与存储

| 键 | 位置 | 用途 |
|---|---|---|
| `tjhub-live-snapshot` | localStorage | 当日实时快照，跨刷新复用 |
| 轮动规则 | localStorage | 用户自定义的统计规则（带版本号，改默认值会作废旧存档） |
| 板块观察清单 | localStorage | 只存板块 id 与加入时间，统计值每次重算 |

## 其它约定

- 启动层兜底写在 `index.html`：React 挂载后淡出；资源报错自动重载一次；8 秒提示网络慢、25 秒给重试按钮。
- 侧栏 `MENU` 是导航的唯一来源，新增页面需同时补 `ALIAS`（旧路径保持选中态）。
- 表格样式统一取 `components/DetailTable.tsx` 的 `HEAD_STYLE / CELL_STYLE`。
