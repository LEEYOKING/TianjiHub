# 天机枢 · A 股每日复盘看板

面向短线交易者的盘后复盘工具：把「今天市场发生了什么」压缩成几屏可扫读的图与表。
线上地址 https://tj.xhoper.com ，静态站点托管在 Cloudflare Pages，数据由 GitHub Actions 每日盘后生成。

## 页面

| 路由 | 名称 | 内容 |
|---|---|---|
| `/overview` | 大盘总览 | 指数行情、成交量/涨跌家数/涨跌停三张历史曲线、涨跌分布、行业热力图 |
| `/sector` | 板块涨跌 | 申万行业、概念、地域三类板块的涨跌与资金流 |
| `/ladder` | 涨跌停梯队 | 连板天梯 / 跌停梯队 / 封成比评分（三段切换） |
| `/anomaly` | 异动雷达 | 放量突破 / 突破前高 / 低位放量三类信号 |
| `/dragon-tiger` | 龙虎榜 | 席位动向与个股解读 |
| `/rotation` | 轮动档案 | 板块轮动统计、事件热力网格、轮动关系与行为画像 |
| `/calendar` | 大盘日历 | 按月回看每日板块榜与个股榜，支持两日对比 |
| `/prescan` | 盘前扫描 | 海外资产联动比价（不在侧栏，从总览入口进入） |

旧路径 `/limit-up`、`/limit-down`、`/surgery` 均指向 `/ladder` 对应分段；`/breakout`、`/high-break`、`/low-position` 指向 `/anomaly` 对应信号。

## 技术栈

React 19 · TypeScript · Vite · Ant Design · ECharts（按需注册，见 `src/components/EChart.tsx`）· Cloudflare Pages

## 本地开发

```bash
npm install
npm run dev        # 开发服务器
npm run build      # 类型检查 + 打包（tsc -b && vite build）
npm run preview    # 预览构建产物
npm test           # 单元测试（vitest，覆盖轮动统计算法）
npm run lint       # oxlint
```

## 目录

```
src/
  pages/            页面组件（每个路由一个）
  components/       跨页面组件（Layout、表格样式、图表封装等）
  data/             数据加载与实时层
    loader.ts       data.json 加载与缓存
    live.ts         浏览器直连东财/腾讯/新浪的实时数据
    rotationData.ts 轮动规则与数据加载
  hooks/
    useLiveData.ts  实时数据轮询与静态数据合并
  utils/
    format.ts       颜色与格式化（红涨绿跌的唯一来源）
    rotation/       轮动统计算法（含 __tests__）
  types/            全局数据结构定义
scripts/            盘后数据生成脚本（Python）
public/             静态数据与资源（data.json、rotation.json、calendar/ 等）
docs/               架构与数据管线说明
```

## 数据从哪来

```
GitHub Actions（定时）
  └─ scripts/*.py 抓取行情/板块/龙虎榜/日历/融资余额
       └─ 写入 public/*.json 并提交到仓库
            └─ Cloudflare Pages 自动构建部署
                 └─ 前端读取 JSON；交易时段另由浏览器直连行情接口补充实时值
```

- 浏览器端实时层（`src/data/live.ts`）只做展示覆盖，**绝不写回 `data.json`**。
- 详细链路、时点保护与故障排查见 [docs/DATA-PIPELINE.md](docs/DATA-PIPELINE.md)。
- 前端分层、实时与静态数据如何合并、易踩的坑见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## 几个不能破的约定

- **红涨绿跌**：颜色只从 `src/utils/format.ts` 取，不要在组件里另写色值。
- **统一东八区**：所有"今天/现在"的判断用 `Date.now() + 8h` 再取 UTC 字段，避免海外访问错位。
- **盘中不写数据**：交易日 09:00–15:05 之间所有生成脚本都拒绝运行，防止把盘中快照当收盘数据。
- **非交易日不插点**：曲线图只画真实交易日，节假日不在时间轴上补假数据。
- **提交约定**：本地 commit 后由维护者在 GitHub Desktop 手动 push，不走命令行 push。

## 文档索引

- [架构与前端分层](docs/ARCHITECTURE.md)
- [数据管线与自动化](docs/DATA-PIPELINE.md)
- [Cloudflare 部署](docs/CLOUDFLARE-DEPLOY.md)
- `docs/ROTATION-V2-*.md`：板块轮动模块的历史交付报告，仅作归档，不代表当前实现
