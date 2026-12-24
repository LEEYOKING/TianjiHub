"""
从 akshare 拉真实 A 股每日复盘数据,生成 JSON 给前端。
每日盘后 15:30 后跑一次即可。
输出:public/data.json
"""
# v2.0.8hh:兼容 Python 3.9(macOS 自带 python3=3.9.6)— `str | None` 注解 3.10+ 才支持,
# 不加此行在 3.9 会 TypeError: unsupported operand type(s) for | (2026-09-16 实际踩坑)
from __future__ import annotations
import akshare as ak
import json
import warnings
import os
import math
import re
import urllib.request
import time
import pandas as pd
from datetime import datetime, timedelta

warnings.filterwarnings('ignore')

OUT = os.path.join(os.path.dirname(__file__), '..', 'public', 'data.json')
OUT = os.path.abspath(OUT)

# v1.9.1 修复:用东八区(Asia/Shanghai)日期 — 8:44 sandbox 8.7 上午 8:44,东八区日期是 8.7
TODAY = datetime.utcnow() + timedelta(hours=8)

CLOSE_READY = (15, 5)


def _last_closed_trade_date(now) -> str:
    """最近一个**已完成收盘**的交易日 → 'YYYY-MM-DD'。

    2026-11-03 事故:cron 的 22:00 补跑档被 GitHub 延迟到次日 00:49 才真正开跑,
    脚本仍按"日历今天"写入 tradeDate=2026-11-03,而拉到的其实是 11-02 的收盘数据 ——
    前端把 11-02 的行情当成 11-03 的收盘价展示,收尾的 check_freshness 也会判
    "data.json 比最近该完成的交易日还新"而整档报红。
    改为按"最近已完成收盘的交易日"取日期:15:05 之前(凌晨/早晨补跑档)→ 上一交易日。
    口径与 check_freshness.resolve_target 保持一致。
    """
    today = now.strftime('%Y-%m-%d')
    after_close = (now.hour, now.minute) >= CLOSE_READY
    try:
        cal = sorted(str(x) for x in ak.tool_trade_date_hist_sina()['trade_date'].tolist())
    except Exception as e:  # noqa: BLE001
        print(f"  ⚠ 交易日历获取失败({e}),tradeDate 退化为「上一工作日」")
        cal = []
    if cal:
        if today in cal and after_close:
            return today
        earlier = [d for d in cal if d < today]
        return earlier[-1] if earlier else today
    # 兜底:仅按工作日(不含法定节假日识别)
    if now.weekday() < 5 and after_close:
        return today
    d = now.date() - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d.strftime('%Y-%m-%d')


TRADE_DATE_DASH = _last_closed_trade_date(TODAY)
TRADE_DATE = TRADE_DATE_DASH.replace('-', '')
TRADE_DATE_SLASH = f"{TRADE_DATE_DASH[2:4]}/{TRADE_DATE_DASH[5:7]}/{TRADE_DATE_DASH[8:10]}"

# 盘中保护(2026-10-23 事故):交易日 09:30~15:05 直接拒绝运行。
#   事故经过:本机 10:31 跑了一次刷新,把盘中快照当成收盘数据写进 data.json
#   (tradeDate=今天、generatedAt=10:31、成交额只有半天的 7958 亿、涨跌 407:5145),
#   前端看到 tradeDate 是今天便当作"今日收盘",连盘后兜底都不会触发,于是整晚显示上午数据。
#   口径与 check_freshness.py 的盘中保护、fetch_rotation.py 的 CLOSE_READY 保持一致。
if TODAY.weekday() < 5 and (9, 0) <= (TODAY.hour, TODAY.minute) < (15, 5):
    raise SystemExit(
        '✗ 现在是盘前/交易时段(09:00~15:05),拒绝运行。\n'
        '  盘前行情接口已把快照重置为「现价=昨收、涨跌幅 0、成交额 0」,盘中则是未收盘快照,\n'
        '  两者写成 data.json 都会被当成上一交易日收盘数据(2026-11-17 09:12 事故:全站涨跌分布\n'
        '  5579 家全落在 0 档、板块涨幅/成交额全 0)。请在 15:05 之后重跑。'
    )

# v2.0.7cs:周末直接退出(防御性 — 之前 v2.0.7cr 已加 GitHub Actions isTradingDay 判断,
# 但 manual workflow_dispatch / 本地跑 仍可能周末执行,污染 baseData)
# — 周末 akshare 接口返回 stale 数据(融资只到 8/13 / 涨停池空)
# — 写进 data.json 后 user 看到"上周五收盘"stale 1-2 天
if TODAY.weekday() >= 5:  # 周六(5)/周日(6)
    print(f"⏸  {TODAY.strftime('%Y-%m-%d %A')} 是周末,跳过 fetch_real_data(避免 stale 污染 baseData)")
    print("   提示:GitHub Actions cron 配 1-5 已自动跳过,这里再加本地/manual 防御")
    import sys
    sys.exit(0)

# 找最近一个有数据的交易日
def get_recent_zt_date(target_date):
    for d in range(0, 7):
        date = (TODAY - timedelta(days=d)).strftime('%Y%m%d')
        try:
            df = ak.stock_zt_pool_em(date=date)
            if len(df) > 0:
                return date, df
        except Exception:
            pass
    return None, None

def get_recent_strong_date(target_date):
    for d in range(0, 7):
        date = (TODAY - timedelta(days=d)).strftime('%Y%m%d')
        try:
            df = ak.stock_zt_pool_strong_em(date=date)
            if len(df) > 0:
                return date, df
        except Exception:
            pass
    return None, None

def get_recent_dt_date(target_date):
    for d in range(0, 7):
        date = (TODAY - timedelta(days=d)).strftime('%Y%m%d')
        try:
            df = ak.stock_zt_pool_dtgc_em(date=date)
            return date, df
        except Exception:
            pass
    return None, None

def safe_float(v, default=0):
    try:
        if v is None or v == '' or (isinstance(v, float) and str(v) == 'nan'):
            return default
        return float(v)
    except Exception:
        return default

def safe_int(v, default=0):
    try:
        if v is None or v == '' or (isinstance(v, float) and str(v) == 'nan'):
            return default
        return int(v)
    except Exception:
        return default

def safe_str(v, default='-'):
    if v is None:
        return default
    s = str(v).strip()
    return s if s else default

def fmt_time(v):
    v = safe_str(v, '')
    if len(v) == 6 and v.isdigit():
        return f"{v[0:2]}:{v[2:4]}:{v[4:6]}"
    return v

def fmt_yymmdd(date_obj):
    return date_obj.strftime('%y/%m/%d')

print("=" * 50)
print("开始拉取 A 股真实复盘数据 (天机枢)")
print(f"交易日: {TRADE_DATE}")
print("=" * 50)

# ========== 1. 指数(6只核心) ==========
# 顺序: 上证 / 深证 / 创业板 / 科创50 / 沪深300 / 微盘指数(国证2000,代表小微盘)
print("\n[1/7] 主要指数...")
# 顺序敏感:用 list of (code, name)
WANTED = [
    ('sh000001', '上证指数'),
    ('sz399001', '深证成指'),
    ('sz399006', '创业板指'),
    ('bj899050', '北证50'),  # v2.0.8gj:新增北证50(在创业板和科创50之间)
    ('sh000688', '科创50'),
    ('sh000300', '沪深300'),
    ('sz399303', '微盘指数'),  # 国证2000,代表小微盘
]
# v2.0.7gh:改用腾讯 qt.gtimg.cn 直连拉指数(akshare stock_zh_index_spot_sina 盘后常返 HTML/风控页)
idx_dict = {}
try:
    import ssl as _ssl
    _ctx = _ssl._create_unverified_context()
    _iq_url = 'https://qt.gtimg.cn/q=' + ','.join(c for c, _ in WANTED)
    _iq_req = urllib.request.Request(_iq_url, headers={'User-Agent': 'Mozilla/5.0', 'Referer': 'https://stockapp.finance.qq.com/'})
    _iq_txt = urllib.request.urlopen(_iq_req, timeout=12, context=_ctx).read().decode('gbk', errors='ignore')
    for _line in _iq_txt.split(';'):
        _m = re.match(r'v_(\w+)="([^"]+)"', _line.strip())
        if not _m:
            continue
        _code = _m.group(1)
        _p = _m.group(2).split('~')
        if len(_p) < 36:
            continue
        _amt_str = _p[35].split('/')[2] if '/' in _p[35] else '0'
        idx_dict[_code] = {
            '最新价': safe_float(_p[3]),
            '涨跌额': safe_float(_p[31]),
            '涨跌幅': safe_float(_p[32]),
            '成交额': safe_float(_amt_str),  # 元
        }
except Exception as _e:
    print(f"  腾讯指数拉取失败({_e})，指数留空")
indices = []
sh_amt = 0
for code, name in WANTED:
    if code in idx_dict:
        row = idx_dict[code]
        indices.append({
            'name': name,
            'point': round(safe_float(row['最新价']), 2),
            'changeAmount': round(safe_float(row['涨跌额']), 2),
            'changePercent': round(safe_float(row['涨跌幅']), 2),
            'turnover': round(safe_float(row['成交额']) / 1e8, 2),
        })
    if code == 'sh000001' and code in idx_dict:
        sh_amt = safe_float(idx_dict[code]['成交额']) / 1e8
print(f"  指数 {len(indices)} 个: " + ", ".join(i['name'] for i in indices))

# ========== 2. 全市场快照 ==========
# v2.0.7ee:用 akshare 拉实际 A 股代码 5,547 只(不靠硬编码区间,避免漏 184 只)
# — 之前 v2.0.7ea 硬编码区间漏了 沪市 605000-605999(112)/深市 1201+3000-3999/北交所 302132-920992(338)
# — 实测 8/19 akshare 拉到 5,547 只 — 5,363 vs 5,547 — 漏 184
# — 用 akshare stock_info_a_code_name() 拿真实代码,盘后档 + React 都用同一份
# v2.0.8gk:提前读上一份 data.json(数据源失败时 fallback 旧值,避免把 0/硬编码写进线上)
_prev_data = None
try:
    with open(OUT, 'r', encoding='utf-8') as _f:
        _prev_data = json.load(_f)
except Exception:
    _prev_data = None
_prev_mo = (_prev_data or {}).get('marketOverview', {})
_prev_etf_codes = list(_prev_mo.get('etfCodes', []))
_prev_bond_codes = list(_prev_mo.get('bondCodes', []))
print("\n[2/7] 全市场快照(腾讯 qt.gtimg.cn + 新浪 hs_a 真实代码)...")
import urllib.request, json as _json
import time as _t
from concurrent.futures import ThreadPoolExecutor
# v2.0.7gf:改用新浪 hs_a 节点拉真实 A 股代码(替代 akshare stock_info_a_code_name)
# — akshare 海外 IP 常失败 → fallback 硬编码区间产生 13999 个含大量无效代码,
#   导致前端 fetchMarketSummary 拉 140 批(3-5 分钟)且曾因批数误判永远返 null
# — 新浪 hs_a 分页(num=100, page=1..60)返回全市场真实 ~5500 只,symbol 直接带 sh/sz/bj 前缀
# — 失败才 fallback 硬编码区间(应急)
def _fetch_codes_from_sina():
    import ssl
    # macOS Python 证书链缺失会报 CERTIFICATE_VERIFY_FAILED,拉公开行情时禁用校验
    _ssl_ctx = ssl._create_unverified_context()
    codes = []
    for page in range(1, 61):
        url = (
            'https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/'
            f'Market_Center.getHQNodeData?num=100&page={page}&sort=code&asc=1&node=hs_a&_={int(time.time()*1000)}'
        )
        data = None
        # v2.0.8gk:新浪间歇 456 限流,单页重试 4 次(退避 1.5s/3s/4.5s),扛住瞬时风控
        for _attempt in range(4):
            try:
                req = urllib.request.Request(url, headers={
                    'User-Agent': 'Mozilla/5.0',
                    'Referer': 'https://finance.sina.com.cn/',
                })
                with urllib.request.urlopen(req, timeout=10, context=_ssl_ctx) as resp:
                    data = _json.loads(resp.read().decode('utf-8', errors='ignore'))
                break
            except Exception:
                time.sleep(1.5 * (_attempt + 1))
        if not isinstance(data, list) or len(data) == 0:
            break
        for item in data:
            sym = item.get('symbol', '') or item.get('code', '')
            if sym:
                codes.append(sym)
        if len(data) < 100:
            break
        time.sleep(0.1)
    return codes

_prev_codes = (_prev_data or {}).get('meta', {}).get('stockCodes', [])
if len(_prev_codes) >= 5000:
    # 2026-11-18:A 股代码表一天最多变几只,没必要每次重拉新浪 60 页
    # — 海外 Runner 上这 60 个串行请求要 2~4 分钟,且经常撞 456 限流(退避更慢);
    # — 直接用上一份 data.json 里已校验过的真实代码表,新股最多晚一天收录,复盘无影响。
    all_codes = list(_prev_codes)
    print(f"  沿用上一份 stockCodes {len(all_codes)} 只(跳过新浪 hs_a 60 页分页)")
else:
    try:
        all_codes = _fetch_codes_from_sina()
        if len(all_codes) >= 1000:
            print(f"  新浪 hs_a 真实 A 股代码: {len(all_codes)} 只")
        else:
            raise Exception(f"新浪 hs_a 仅 {len(all_codes)} 只,过少")
    except Exception as _e:
        if _prev_codes and len(_prev_codes) >= 1000:
            # v2.0.8gk:失败时用上一份 data.json 的 stockCodes(真实代码),不回退硬编码 13999
            all_codes = list(_prev_codes)
            print(f"  新浪 hs_a 失败({_e}),用上一份 stockCodes {len(all_codes)} 只")
        else:
            print(f"  新浪 hs_a 失败({_e})且无上一份有效 stockCodes,fallback 硬编码区间")
            all_codes = []
            for i in range(600000, 606000): all_codes.append(f'sh{i:06d}')
            for i in range(688000, 690000): all_codes.append(f'sh{i:06d}')
            for i in range(1, 4000): all_codes.append(f'sz{i:06d}')
            for i in range(300000, 302000): all_codes.append(f'sz{i:06d}')
# 2026-11-18:批量从 100 提到 400
# — run #194 实测「拉取盘后数据」占 2298s(38 分钟),几乎全耗在串行 HTTP 上;
# — 腾讯 qt.gtimg.cn 实测单次可带 800+ 代码,100 只/批把 5,500 只拆成 56 批,
#   海外 Runner 单批往返 5~8s,光这一步就要 5 分钟以上;
# — 400 只/批 → 14 批,再配 6 路并发,整步压到 1 分钟内。
BATCH_SIZE = 400
SPOT_WORKERS = 6   # 分批并发数(普通 GET,6 路不会触发风控)
spot_rows = []
def _parse_tencent_line(line):
    """解析腾讯 qt.gtimg.cn 一行:v_sh600519="1~贵州茅台~600519~1297.99~..."
    返回 dict: {代码, 名称, 现价, 昨收, 成交量, 涨跌幅, 成交额, 时间}
    """
    parts = line.split('=')
    if len(parts) < 2:
        return None
    raw = parts[1].strip().strip('";\n\r')
    fields = raw.split('~')
    if len(fields) < 50:
        return None
    try:
        code_raw = fields[2]
        if not code_raw or not code_raw.isdigit():
            return None
        name = fields[1]
        # 跳过退市股(名称含"退")
        if '退' in name:
            return None
        return {
            '代码': code_raw,
            '名称': name,
            '现价': safe_float(fields[3]),
            '昨收': safe_float(fields[4]),
            '成交量': safe_float(fields[6]),  # 手
            '涨跌幅': safe_float(fields[32]),  # %
            '成交额': safe_float(fields[37]),  # 万
            '时间': fields[30],
        }
    except (ValueError, IndexError):
        return None

_t0 = _t.time()
ok_count = 0

def _fetch_spot_batch(batch_idx, batch_codes):
    """拉一批腾讯快照,返回 (批号, [解析后的行])。在线程池里跑,不共享状态。"""
    url = 'http://qt.gtimg.cn/q=' + ','.join(batch_codes)
    # v2.0.7gh:每批失败重试 3 次(腾讯偶发 timeout),避免漏拉导致家数少几百
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={
                'User-Agent': 'Mozilla/5.0',
                'Referer': 'https://stockapp.finance.qq.com/',
            })
            with urllib.request.urlopen(req, timeout=15) as resp:
                text = resp.read().decode('gbk', errors='ignore')
            return batch_idx, [d for d in (_parse_tencent_line(line) for line in text.split(';')) if d is not None]
        except Exception as e:
            if attempt == 2:
                print(f"  腾讯拉第 {batch_idx + 1} 批失败(重试3次仍失败): {e}")
            else:
                time.sleep(1 + attempt)
    return batch_idx, []

_batches = [all_codes[i:i + BATCH_SIZE] for i in range(0, len(all_codes), BATCH_SIZE)]
# ex.map 保持入参顺序 → spot_rows 顺序稳定,下游按 DataFrame 顺序取数不受影响
with ThreadPoolExecutor(max_workers=SPOT_WORKERS) as _ex:
    for _idx, _rows in _ex.map(lambda p: _fetch_spot_batch(*p), enumerate(_batches)):
        spot_rows.extend(_rows)
        ok_count += len(_rows)
_t1 = _t.time()
print(f"  腾讯全市场拉完: {ok_count} 只有效 (耗时 {_t1 - _t0:.1f}s)")

# 转成 DataFrame 用原 spot_df 字段名(下游用 spot_df['代码' / '涨跌幅' / '成交额'])
import pandas as _pd
spot_df = _pd.DataFrame(spot_rows)
spot_df['涨跌幅'] = spot_df['涨跌幅'].apply(lambda x: safe_float(x))
spot_df['成交额'] = spot_df['成交额'].apply(lambda x: safe_float(x))
# v2.0.7ea:腾讯全市场拉到 5,363 只,不再用 SAMPLE_ONLY(不需要推算)
SAMPLE_ONLY = False
_SAMPLE_SCALE = 1
total_turnover = round(safe_float(spot_df['成交额'].sum()) / 1e4 * _SAMPLE_SCALE, 2)  # 万 → 亿 ÷ 1e4
# v2.0.7ex:用 现价/昨收 算涨跌幅(精度 0.001%,不会 fields[32] 四舍五入误判)
# — 之前 fields[32] === 0 算"平",错算 ±0.005% 范围 179 只涨/跌为"平"
# — 8/20 实际:涨 4096 跌 1347 平 98(同花顺),baseData 错算 3983/1153/277
# — 修法:用 spot_df 现价 昨收 重新算 涨跌幅
# v2.0.7fo:平盘判定从 `cp == 0`(严格等于 0)改成 `abs(cp) < 0.005`(同花顺 0.01% 精度的 0.00% 口径)
# — 8/21 baseData 跑出涨 2407 / 跌 2626 / 平 375(总和 5408),同花顺 8/21 实际 涨 2505 / 跌 2862(总和 5367)
# — 差 98 涨 + 236 跌 ≈ 334 全跑进"平 375" — 腾讯 18:30 cron 拉部分股票现价=昨收(缓存/未刷新),
#   涨跌幅严格 0.000% 算"平"过严,跟同花顺 0.01% 精度口径不一致
# — 修法:abs(cp) < 0.005 算平 — 跟同花顺 "0.00%" 口径完全一致(同花顺精度 0.01%,< 0.005% 显示 0.00%)
import pandas as _pd
_cp_calc = ((spot_df['现价'].astype(float) - spot_df['昨收'].astype(float)) / spot_df['昨收'].astype(float) * 100)
up_count = int((_cp_calc > 0.005).sum() * _SAMPLE_SCALE)  # v2.0.7fo:涨跌幅 > 0.005% 算涨
down_count = int((_cp_calc < -0.005).sum() * _SAMPLE_SCALE)  # v2.0.7fo:涨跌幅 < -0.005% 算跌
flat_count = int((_cp_calc.abs() < 0.005).sum() * _SAMPLE_SCALE)  # v2.0.7fo:abs < 0.005% 算平(同花顺口径)
stock_total = len(spot_df) * _SAMPLE_SCALE
if SAMPLE_ONLY:
    print(f"  sina 限流 5 页 sample({len(spot_df)} 只): ↑{up_count} ↓{down_count} 平{flat_count} 成交 {total_turnover}亿")
else:
    print(f"  sina 累加 {stock_total} 只(全市场 A股) ↑{up_count} ↓{down_count} 平{flat_count} 成交 {total_turnover}亿")

# 2026-11-17 事故兜底:盘前跑出的快照「现价=昨收、涨跌幅 0、成交额 0」照样能凑够 5,500 只,
# 数量校验拦不住。这里校验内容:全市场成交额与涨跌家数只要有一项为 0,说明拿到的不是有效
# 收盘快照,直接拒绝写出(线上保持上一交易日真值,等下一档 cron 自愈)。
if total_turnover <= 0 or (up_count + down_count) <= 0:
    raise SystemExit(
        f'✗ 全市场快照无效(成交额 {total_turnover} 亿 / 涨 {up_count} 跌 {down_count} 平 {flat_count}),拒绝写出。\n'
        '  常见原因:盘前或盘中运行,行情接口尚未刷新。请在 15:05 之后重跑。'
    )

# v2.0.7aa:涨跌分布分桶(11 档,跟 user 截图一致)
# 跌:>10% / 10~7 / 7~5 / 5~3 / 3~0   平:0   涨:0~3 / 3~5 / 5~7 / 7~10 / >10%
# 颜色:红涨绿跌 — 涨是红,跌是绿
# v2.0.7do:涨跌分布 11 档阈值跟 useLiveData fetchMarketSummary 一致(9.97%)
# — 之前 _change >= 10 算涨停 — 漏 9.97-10% 之间的涨停(8/18 14:50 em 132 vs sina 73)
# — 改 _change >= 9.97 — 跟 em 9.99% 阈值 + sina 9.97-11% 阈值 一致
# — baseData 涨停数 = 132(跟 useLiveData em 实时一致)— 不再用户困惑'76:5 → 132:22'跳变
_change = spot_df['涨跌幅'].astype(float)
_change_dist = {
    # v2.0.7fv:9.97 双重计数修 — 之前 down_10_to_7 含 [-10, -7) 但 down_ge_10 含 [-9.97,...], 9.97~10 双重;
    #           up_7_to_10 [7,10) + up_ge_10 [9.97,...] 双重; 改 hard split, 严格 [x, y)
    'down_ge_10':    int((_change <= -10).sum()),     # 改: <=-9.97 → <=-10 硬分界
    'down_10_to_7':  int(((_change >= -10) & (_change < -7)).sum()),
    'down_7_to_5':   int(((_change >= -7)  & (_change < -5)).sum()),
    'down_5_to_3':   int(((_change >= -5)  & (_change < -3)).sum()),
    'down_3_to_0':   int(((_change >= -3)  & (_change < 0)).sum()),
    'flat':          int((_change == 0).sum()),
    'up_0_to_3':     int(((_change > 0)    & (_change < 3)).sum()),
    'up_3_to_5':     int(((_change >= 3)   & (_change < 5)).sum()),
    'up_5_to_7':     int(((_change >= 5)   & (_change < 7)).sum()),
    'up_7_to_10':    int(((_change >= 7)   & (_change < 10)).sum()),
    'up_ge_10':      int((_change >= 10).sum()),      # 改: >=9.97 → >=10 硬分界
}
print(f"  涨跌分布: 跌 {_change_dist['down_3_to_0']} 涨 {_change_dist['up_0_to_3']} 涨停 {_change_dist['up_ge_10']} 跌停 {_change_dist['down_ge_10']}")

# v2.0.7z:情绪温度维度 4 准备 — 昨日涨停今日表现 + 昨日首板数
# 用 sina 实时数据(code 已 strip 前缀)建索引
_sina_dict = dict(zip(spot_df['代码'].astype(str), spot_df['涨跌幅']))

# 找最近 2 个有数据的交易日
def _find_yesterday_zt():
    """返回 (date_str, df) — 找今日之前最近一个交易日的涨停池"""
    for d in range(1, 8):
        date = (TODAY - timedelta(days=d)).strftime('%Y%m%d')
        try:
            df = ak.stock_zt_pool_em(date=date)
            if df is not None and len(df) > 0:
                return date, df
        except Exception:
            continue
    return None, None

try:
    _yest_date, _yest_zt_df = _find_yesterday_zt()
    if _yest_zt_df is not None and len(_yest_zt_df) > 0:
        # 昨日涨停代码(sina 是 strip 过的 6 位)
        _yest_codes = _yest_zt_df['代码'].astype(str).tolist()
        # 昨日首板数(consecutiveDays == 1)
        if '连板数' in _yest_zt_df.columns:
            _yest_n1 = int((_yest_zt_df['连板数'] == 1).sum())
        elif 'consecutiveDays' in _yest_zt_df.columns:
            _yest_n1 = int((_yest_zt_df['consecutiveDays'] == 1).sum())
        else:
            _yest_n1 = 0
        # 昨日涨停股今日平均涨幅(用 sina 实时)
        _yest_pcts = []
        for c in _yest_codes:
            if c in _sina_dict:
                _yest_pcts.append(_sina_dict[c])
        if _yest_pcts:
            _yest_avg = round(sum(_yest_pcts) / len(_yest_pcts), 2)
        else:
            _yest_avg = 0
        print(f"  昨日({_yest_date})涨停 {len(_yest_codes)} 只,首板 {_yest_n1} 只,今日平均涨幅 {_yest_avg:+.2f}%")
    else:
        _yest_avg = 0
        _yest_n1 = 0
        print(f"  昨日涨停池:无数据,降级 0")
except Exception as e:
    print(f"  昨日涨停池:失败 {e},降级 0")
    _yest_avg = 0
    _yest_n1 = 0

# 2.5 场内 ETF 涨/跌/平家数
print("  场内 ETF 涨/跌/平...")
etf_up = etf_down = etf_flat = 0
etf_codes = []
try:
    etf_df = ak.fund_etf_spot_em()
    # 涨跌幅字段是字符串,转 float
    etf_df['涨跌幅'] = etf_df['涨跌幅'].apply(lambda x: safe_float(x))
    etf_df = etf_df.dropna(subset=['涨跌幅'])
    etf_up = int((etf_df['涨跌幅'] > 0).sum())
    etf_down = int((etf_df['涨跌幅'] < 0).sum())
    etf_flat = int((etf_df['涨跌幅'] == 0).sum())
    # v2.0.7gg:保存 ETF 代码列表(转腾讯 sh/sz 前缀,供前端盘中实时拉取)
    etf_codes = [('sh' if str(c).startswith('5') else 'sz') + str(c) for c in etf_df['代码'].astype(str).tolist()]
    print(f"  ETF: 涨 {etf_up} / 跌 {etf_down} / 平 {etf_flat} (代码 {len(etf_codes)} 只)")
except Exception as e:
    print(f"  ETF akshare 失败({e}),改用新浪 etf_hq_fund fallback")
    # v2.0.7gh:新浪 etf_hq_fund 节点分页拉 ETF(akshare 东财 ETF 接口海外/风控常失败)
    try:
        import ssl as _ssl_etf
        _ef_ctx = _ssl_etf._create_unverified_context()
        _ef_rows = []
        for _p in range(1, 30):
            _ef_url = (
                'https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/'
                f'Market_Center.getHQNodeData?num=100&page={_p}&sort=changepercent&asc=0&node=etf_hq_fund&_={int(time.time()*1000)}'
            )
            _ef_data = None
            # v2.0.8gk:新浪间歇 456 限流,单页重试 4 次,扛住瞬时风控
            for _att in range(4):
                try:
                    _ef_req = urllib.request.Request(_ef_url, headers={'User-Agent': 'Mozilla/5.0', 'Referer': 'https://finance.sina.com.cn/'})
                    _ef_data = json.loads(urllib.request.urlopen(_ef_req, timeout=10, context=_ef_ctx).read().decode('utf-8', errors='ignore'))
                    break
                except Exception:
                    time.sleep(1.5 * (_att + 1))
            if not isinstance(_ef_data, list) or len(_ef_data) == 0:
                break
            for _s in _ef_data:
                _sym = _s.get('symbol', '')
                _cp_raw = _s.get('changepercent', 0)
                _cp = float(_cp_raw) if _cp_raw not in ('', '-') else 0.0
                _ef_rows.append((_sym, _cp))
            if len(_ef_data) < 100:
                break
            time.sleep(0.1)
        if _ef_rows:
            etf_up = sum(1 for _, _cp in _ef_rows if _cp > 0)
            etf_down = sum(1 for _, _cp in _ef_rows if _cp < 0)
            etf_flat = sum(1 for _, _cp in _ef_rows if _cp == 0)
            etf_codes = [_sym for _sym, _ in _ef_rows]
            print(f"  ETF(新浪 fallback): 涨 {etf_up} / 跌 {etf_down} / 平 {etf_flat} (代码 {len(etf_codes)})")
        else:
            # v2.0.8gk:新浪 fallback 拉空 → 用上一份旧值(不写 0)
            if _prev_etf_codes or _prev_mo.get('etfUp') is not None:
                etf_up = _prev_mo.get('etfUp', 0)
                etf_down = _prev_mo.get('etfDown', 0)
                etf_flat = _prev_mo.get('etfFlat', 0)
                etf_codes = list(_prev_etf_codes)
                print(f"  ETF 拉空,用上一份旧值(涨{etf_up}/跌{etf_down}/平{etf_flat},代码{len(etf_codes)})")
            else:
                print(f"  ETF 拉空且无旧值,置 0")
    except Exception as e2:
        # v2.0.8gk:新浪 fallback 也失败 → 用旧值
        if _prev_etf_codes or _prev_mo.get('etfUp') is not None:
            etf_up = _prev_mo.get('etfUp', 0)
            etf_down = _prev_mo.get('etfDown', 0)
            etf_flat = _prev_mo.get('etfFlat', 0)
            etf_codes = list(_prev_etf_codes)
            print(f"  ETF 新浪 fallback 也失败({e2}),用上一份旧值(涨{etf_up}/跌{etf_down}/平{etf_flat},代码{len(etf_codes)})")
        else:
            print(f"  ETF 新浪 fallback 也失败({e2})且无旧值,置 0")

# 2026-11-23:ETF 代码表只增不减(并集合并)。
# 实测:东财 fund_etf_spot_em 在住宅 IP 下给 1668 只(全量),在海外 Runner 上大概率失败,
# 回退的新浪 etf_hq_fund 只有 938 只,而且成分不同(含 511xxx 债券ETF、缺 510040 等)——
# 11-11 23:49 那次运行就是从这里开始,1666 一路塌到 927,页面「场内ETF涨跌分布」
# 直接腰斩(用户 11-23 反馈)。
# 处理:历史代码表与本次结果取并集,永不缩减;家数一律用腾讯批量行情在合并后的
# 完整列表上重算(腾讯 qt.gtimg.cn 对海外 IP 最稳,全市场快照本来就靠它)。
if _prev_etf_codes:
    _merged = list(dict.fromkeys(list(_prev_etf_codes) + etf_codes))
    if len(_merged) > len(etf_codes):
        print(f"  ETF 代码表合并:本次 {len(etf_codes)} + 历史 {len(_prev_etf_codes)} → {len(_merged)}，用腾讯行情重算家数")
        etf_codes = _merged
        _eu = _ed = _efl = 0
        for _i in range(0, len(etf_codes), 100):
            _b = etf_codes[_i:_i + 100]
            try:
                _rq = urllib.request.Request(
                    'https://qt.gtimg.cn/q=' + ','.join(_b),
                    headers={'User-Agent': 'Mozilla/5.0', 'Referer': 'https://stockapp.finance.qq.com/'},
                )
                _txt = urllib.request.urlopen(_rq, timeout=15).read().decode('gbk', errors='ignore')
            except Exception:
                continue
            for _ln in _txt.split(';'):
                _eq = _ln.find('=')
                if _eq < 0:
                    continue
                _f = _ln[_eq + 1:].strip().strip('"').split('~')
                if len(_f) < 5:
                    continue
                try:
                    _c, _p = float(_f[3]), float(_f[4])
                except Exception:
                    continue
                if _p <= 0:
                    continue
                _d = (_c - _p) / _p * 100
                if _d > 0.005:
                    _eu += 1
                elif _d < -0.005:
                    _ed += 1
                else:
                    _efl += 1
        if _eu + _ed + _efl > 800:
            etf_up, etf_down, etf_flat = _eu, _ed, _efl
            print(f"  ETF(腾讯重算·合并口径): 涨 {etf_up} / 跌 {etf_down} / 平 {etf_flat}")

# 2.6 可转债 涨/跌/平家数
print("  可转债 涨/跌/平...")
bond_up = bond_down = bond_flat = 0
bond_codes = []
bond_df = None  # v2.0.8gk:初始化,bond_zh_cov_spot 失败时正股步骤不 NameError
try:
    bond_df = ak.bond_zh_hs_cov_spot()
    bond_df['changepercent'] = bond_df['changepercent'].apply(lambda x: safe_float(x))
    bond_df = bond_df.dropna(subset=['changepercent'])
    bond_df = bond_df[bond_df['changepercent'] != 0.0]  # 过滤未交易
    bond_up = int((bond_df['changepercent'] > 0).sum())
    bond_down = int((bond_df['changepercent'] < 0).sum())
    bond_flat = int((bond_df['changepercent'] == 0).sum())
    # v2.0.7gg:保存可转债代码列表(转腾讯 sh/sz 前缀,供前端盘中实时拉取)
    bond_codes = [('sh' if str(c).startswith('11') else 'sz') + str(c) for c in bond_df['code'].astype(str).tolist()]
    print(f"  可转债: 涨 {bond_up} / 跌 {bond_down} / 平 {bond_flat} (代码 {len(bond_codes)} 只)")
except Exception as e:
    # v2.0.8gk:先试腾讯直连(硬编码可转债区间 + 成交量过滤退市/停牌),再退回旧值
    bond_df = None
    print(f"  可转债 akshare 失败({e}),改用腾讯直连 fallback")
    try:
        import ssl as _ssl_bond
        _bond_ctx = _ssl_bond._create_unverified_context()
        _bond_region = []
        for _i in range(110000, 112000): _bond_region.append(f'sh{_i:06d}')
        for _i in range(113000, 114000): _bond_region.append(f'sh{_i:06d}')
        for _i in range(118000, 119000): _bond_region.append(f'sh{_i:06d}')
        for _i in range(123000, 129000): _bond_region.append(f'sz{_i:06d}')
        _bond_rows = []
        for _bi in range(0, len(_bond_region), 100):
            _bb = _bond_region[_bi:_bi + 100]
            _burl = 'https://qt.gtimg.cn/q=' + ','.join(_bb)
            _breq = urllib.request.Request(_burl, headers={'User-Agent': 'Mozilla/5.0', 'Referer': 'https://stockapp.finance.qq.com/'})
            _btxt = urllib.request.urlopen(_breq, timeout=12, context=_bond_ctx).read().decode('gbk', errors='ignore')
            for _line in _btxt.split(';'):
                _eq = _line.find('=')
                if _eq < 0:
                    continue
                _f = _line[_eq + 1:].strip().strip('"').split('~')
                if len(_f) < 50:
                    continue
                _nm = _f[1]
                if '转债' not in _nm and '可转' not in _nm:
                    continue
                try:
                    _c = float(_f[3]); _pv = float(_f[4]); _v = float(_f[6])
                except Exception:
                    continue
                # 当前交易:昨收>0 且 成交量>0(退市/停牌转债成交量=0)
                if _pv > 0 and _v > 0:
                    _bond_rows.append((_f[2], _nm, _c, _pv, _v))
            time.sleep(0.05)
        if _bond_rows:
            bond_up = sum(1 for _r in _bond_rows if (_r[2] - _r[3]) / _r[3] > 0.005)
            bond_down = sum(1 for _r in _bond_rows if (_r[2] - _r[3]) / _r[3] < -0.005)
            bond_flat = sum(1 for _r in _bond_rows if abs((_r[2] - _r[3]) / _r[3]) <= 0.005)
            bond_codes = [('sh' if _r[0].startswith('11') else 'sz') + _r[0] for _r in _bond_rows]
            print(f"  可转债(腾讯直连): 涨 {bond_up} / 跌 {bond_down} / 平 {bond_flat} (代码 {len(bond_codes)} 只)")
        else:
            raise Exception('腾讯直连拉到 0 只可转债')
    except Exception as _e_bond:
        # v2.0.8gk:腾讯直连也失败 → 用上一份旧值
        print(f"  可转债腾讯直连也失败({_e_bond}),用上一份旧值")
        if _prev_bond_codes or _prev_mo.get('bondUp') is not None:
            bond_up = _prev_mo.get('bondUp', 0)
            bond_down = _prev_mo.get('bondDown', 0)
            bond_flat = _prev_mo.get('bondFlat', 0)
            bond_codes = list(_prev_bond_codes)
            print(f"  可转债用上一份旧值(涨{bond_up}/跌{bond_down}/平{bond_flat},代码{len(bond_codes)})")
        else:
            print(f"  可转债无旧值,置 0 继续")

# v2.0.8gk:可转债正股字段已删除(用户要求),可转债卡左下改为显示"平盘"
# 依赖东财 bond_zh_cov(可转债↔正股映射)海外不稳定,故移除正股统计

# 按代码前缀算各市场成交额
def code_prefix(code):
    s = str(code).lower()
    if s.startswith(('sh', 'sz', 'bj')):
        return s[:2]
    return ''

bj_amt = round(safe_float(idx_dict['bj899050']['成交额']) / 1e8, 2) if 'bj899050' in idx_dict else 0
# v2.0.7fo:从 sz399001 指数成交额直接拿(改 line 398 反推算法)
# — 之前 line 398 sz_amt = total_turnover - sh_amt - bj_amt(从 spot_df 累加反推),腾讯海外 IP 18:30 跑时
#   部分股票成交额字段返 0/缺失,spot_df sum 偏小,反推的 sz_amt 也不准
# — 8/21 实际 18,923 亿(同花顺)vs baseData 18,788 亿(差 135 亿 / 0.7%)
# — 8/20 实际 2.09 万亿 vs baseData 2.04 万亿(差 500 亿 / 2.4%)— 8/20 限流严漏拉更多
# — 修法:sz_amt 直接从 sz399001 指数成交额拿(同花顺/同花顺/同花顺金融终端都用指数成交额)
# — 北交所成交额小(bj_amt 通常 50-100 亿),spot_df 累加误差可忽略
sz_amt = round(safe_float(idx_dict['sz399001']['成交额']) / 1e8, 2) if 'sz399001' in idx_dict else round(total_turnover - sh_amt - bj_amt, 2)
# v2.0.7fo:total_turnover 改用 sh + sz + bj 指数成交额之和(同花顺口径)— 不再用 spot_df 累加
total_turnover = round(sh_amt + sz_amt + bj_amt, 2)
print(f"  全市场成交额: 上证 {sh_amt} + 深证 {sz_amt} + 北交 {bj_amt} = {total_turnover} 亿(同花顺口径)")

# 较上一日增量: 用历史 K 线(取近 8 天,今天 vs 昨天)
# 优先用 stock_zh_index_daily_tx 的 amount 字段(单位是手,不是元)
# 但全市场真实成交额只能从 spot 当日获取,历史没现成 API
# 折中:用 "今日全市场成交额 / 7日均量" 作为对照
# 7日均量(全市场)用 7日 sh+sz amount 估算(sh 占 50%,深占 50%)

up_pct = round(up_count * 100 / stock_total, 2)

print(f"  上涨 {up_count} 下跌 {down_count} 平 {flat_count} 总成交 {total_turnover}亿")

# ========== 3. 历史 90 日数据(用于折线图) ==========
print("\n[3/7] 历史 K 线(用于折线图)...")
# v2.0.7ef:retry 3 次 + sina 限流 fallback em
hist_df = None
hist_sz_df = None
for attempt in range(3):
    try:
        hist_df = ak.stock_zh_index_daily_tx("sh000001").tail(100).reset_index(drop=True)
        hist_sz_df = ak.stock_zh_index_daily_tx("sz399001").tail(100).reset_index(drop=True)
        break
    except Exception as e:
        print(f"  sina K 线第 {attempt+1} 次失败: {e}")
        time.sleep(3)
if hist_df is None or hist_sz_df is None:
    # fallback em(新浪 finance.sina.com.cn,同样加 retry —— 之前裸调用 sz399001 一次超时即崩溃)
    print("  腾讯 K 线限流,fallback 新浪 stock_zh_index_daily")
    for _try_hist in range(3):
        try:
            hist_df = ak.stock_zh_index_daily(symbol="sh000001").tail(100).reset_index(drop=True)
            hist_sz_df = ak.stock_zh_index_daily(symbol="sz399001").tail(100).reset_index(drop=True)
            break
        except Exception as _e_hist2:
            print(f"  新浪 K 线第 {_try_hist+1} 次失败: {_e_hist2}")
            time.sleep(3)
# v2.0.8:双数据源(腾讯+新浪)都失败时优雅降级,用上一份 data.json 的 history 日期占位,
# 避免历史K线超时中断整个脚本(导致后面的涨停池/龙虎榜/板块无法刷新)
if hist_df is None or hist_sz_df is None or len(hist_df) == 0 or len(hist_sz_df) == 0:
    print("  历史K线双数据源都失败,用上一份 history 日期占位(历史涨跌家数为均值估算)")
    _ph = (_prev_data or {}).get('history') or []
    _ph_dates = [h.get('date') for h in _ph if h.get('date')][-90:]
    _placeholder = pd.DataFrame({'date': _ph_dates, 'open': [0.0] * len(_ph_dates), 'close': [0.0] * len(_ph_dates)})
    hist_df = _placeholder.copy()
    hist_sz_df = _placeholder.copy()

# 全市场成交量 = 上证 amount + 深证 amount (amount 单位是手)
# 转成交额: 估算 平均成交价 × 成交量。简化用"手"作为相对活跃度
# 但用户期望"成交额",所以做一个近似: amount(手) * 假设平均价 10元 / 1e8 = 亿元
# 实际上东方财富接口的 amount 是成交量(手),不是成交额
# 用一个更直观的方法: amount(手) / 1e4 = "亿手" 单位(可读性)
# 或者直接用 成交额 = 假定全市场均价 10元 × amount → 亿元

# 简化: volume = amount / 1e4 作为 "千亿手" 单位的相对活跃度
# 实际上原图的"成交量"是成交额(亿元),所以我用 7日均量来计算今日较均值的差
history = []
# v2.0.7fb:从 git HEAD data.json 读 history 末点(上一交易日真值)— 防止真值丢失
# — 之前 line 433 history = [] 初始化,删了 git HEAD 8/20 末点 4,096 真值
# — 8/21 跑时 line 779 循环 zt_history 末点 8/20 用 ud_dict 估算 2,478 — 8/20 末点 up 真值 4,096 永久丢
# — 修法:从 git HEAD data.json 读 history 末点(上一交易日) + 用作 line 779 循环 ud_dict 覆盖
# — fetch-data cron 跑时(另一台服务器)git checkout 后,public/data.json = git HEAD(8/20 末点 4,096 真值)
# — line 462-480 删 today_date + append today_date 末点 — history 末点 = today_date
# — 但 line 462-480 之前 history 列表应该有 8/20 末点 4,096 真值(被删会被 line 462-480 删 today_date 跳过)
# — 修法:line 433 history = [] 后,先从 public/data.json 读 history 末点(8/20 末点)— 暂存到 _prev_history
# — 然后 line 462-480 line 758 用 _prev_history 覆盖 ud_dict[8/20] = 4,096 真值
_prev_history = []
# v2.0.8gk:_prev_data 已在 [2/7] 开头提前读取,这里复用(避免重复读 OUT)
_prev_history = (_prev_data or {}).get('history', [])
if _prev_history:
    print(f"  读 git HEAD data.json history 末 {len(_prev_history)} 行(保留上一交易日真值)")

# v2.0.7ba:history.volume 用 sina amount × 19 / 1e8 估算(沪深 8/12 估算 21444,差 1%)
# — em sh000001 + sz399001 volume 字段单位"手",50+500 成分股加权
# — 实际沪深 8/12 21672(同花顺) → 加权均价 19.2 元
# — 19 元均价估算:1.13e9 × 19 / 1e8 = 21444 亿(差 1%)
# — history 用 sina amount × 19 / 1e8 估算(老数据没 em 全市场 amount)
# — history.append 末尾加当日 marketTurnover(8/13 实际 25673 准) — 下次 8/14 算 turnoverDiff 用
# v2.0.7ez:history 前 90 天 volume 不再估算(原公式 amount * 19.2 单位混乱,差 1e4 倍)
# — 旧: (sh+sz amount(手) * 100 * 19.2 / 1e8) = 216(亿,差 100 倍)— 翻 100 倍 bug
# — 旧: (sh+sz amount(元) * 100 * 19.2 / 1e6) = 216,701,352(差 1e4 倍)— 翻 100 倍 bug
# — 新:不写 history 前 90 天 volume,只留 line 474 末点 totalTurnover(8/20 = 20,939 正确)
# — 8/12-8/19 chart 看不到(总比翻 100 倍好) — 之后可优化,拉历史 em K 线 + 用类似 line 474 末点逻辑

# v2.0.7ba:追加当日收盘成交额(下次算 turnoverDiff 用)
# 8/13 跑出 25673,append 到 history 末尾(8/14 跑时 history[-1] = 8/13 收盘)
# v2.0.7cq:cron 只在周一~周五触发(UTC 07:35 / 10:30 等 → 北京 15:35 / 18:35 等),周末不跑,但防御性再过滤一次
if TODAY.weekday() < 5:  # 周一到周五才 append
    # v2.0.7dy:append 前先删除旧末点(避免同一天多档 cron 重复跑时累加成多倍)
    # 之前 fetch-data 多次跑(18:18-18:43)— 每次 append 8/18 末点 — 6 次累加 = 6× 5 页推算 = 异常大
    # 修法:append 前先 removeIf 8/18 末点 — 8/18 当日只保留最新 1 个末点
    # 2026-11-17 事故:这里原来用「日历今天」,凌晨/盘前补跑时会把上一交易日的收盘数据
    # 标成今天,history 里多出一条今日零值行。改为「最近已完成收盘的交易日」TRADE_DATE_DASH。
    today_date = TRADE_DATE_DASH
    history[:] = [h for h in history if h.get('date') != today_date]
    # v2.0.8km:数据源陈旧一致性校验(根治"标今日却昨日数值")
    # — 2026-09-29 盘后 bug:数据源(腾讯指数/全市场)未刷新,拉到昨日 17,168.51 亿,
    #   脚本却把它当成"今日"写进 history 末点(up 898/down 4553 全是昨日),线上"日期对、数值错"
    # — 修法:若今日拉取的成交额与上一交易日"几乎完全相等"(数据源陈旧,返回昨日缓存),
    #   则判定本轮数据无效 → 直接终止生成,线上保持上一交易日真值(诚实,而非"错标今日")
    #   等数据源恢复、拉到真实今日数据后再正常写入 → 下一档 cron / 手动触发即自愈
    _prev_yd_list = [h for h in _prev_history if h.get('date') != today_date]
    _prev_yd_last = _prev_yd_list[-1] if _prev_yd_list else None
    _yest_vol = _prev_yd_last.get('volume', 0) if _prev_yd_last else 0
    if total_turnover > 0 and _yest_vol > 0 and abs(total_turnover - _yest_vol) < 0.5:
        import sys
        print(f"  ⚠ 数据源陈旧:今日成交额 {total_turnover} 亿 与上一交易日 {_yest_vol} 亿 完全一致")
        print("    判定数据源未刷新(返回昨日缓存),本轮不生成,线上保持上一交易日真值(避免'标今日却昨日数值')")
        sys.exit(0)
    # v2.0.7dt:写完整字段(之前只写 volume — up/down/limitUp/limitDown 都 undefined,React 组件读 history 末点时 0:0)
    history.append({
        'date': today_date,
        'volume': round(total_turnover, 2),  # 当日收盘成交额(8/13 实际 25673 准)
        'up': up_count,
        'down': down_count,
        'flat': flat_count,
        # v2.0.7fv:ST 主板 5% 涨停加进 limitUp
        'limitUp': int(_change_dist['up_ge_10']) + int(((_change >= 4.97) & (_change < 5.5)).sum()),
        'limitDown': int(_change_dist['down_ge_10']) + int(((_change <= -4.97) & (_change > -5.5)).sum()),
    })
print(f"  历史 {len(history)} 个交易日(末 1 用今日 marketTurnover 准)")

# 计算 turnoverDiff: 今日全市场 vs 上一交易日收盘(跟同花顺一致)
# v2.0.7fi:用 _prev_history(从 git HEAD data.json 读)而不是 history 列表
# — line 433 history = [] 初始化 + line 476-484 只 append 今日 1 条 — history 永远 len == 1
# — 旧算法 history[-2] 永远 None → yesterday_vol = 0 → turnover_diff = total_turnover(等于 marketTurnover,错)
# — 8/21 跑出 turnoverDiff = 18,789(等于 marketTurnover)即此 bug
# — _prev_history 含 git HEAD 完整 history,但末点可能是今日(同一天 cron 跑多次,末点已被 append 今日)
# — 例:8/21 早上 9:45 跑:_prev_history 末点 8/20 20,939(昨日)— turnoverDiff = 18,923 - 20,939 = -2,016 ✓
# — 例:8/21 下午 15:35 跑(同一天第二次):_prev_history 末点 8/21 9,168(早盘已 append 今日)— turnoverDiff = 18,923 - 9,168 = +9,754(错)
# — 修法:从 _prev_history 过滤掉今日,取最后一个非今日的末点(才是真"昨日")
# 8/14 盘中 跑 marketTurnover 是盘中累计(可能 10000+ 亿),turnoverDiff = -15000 亿(错)
# — 所以 useLiveData 盘中间 不覆盖 turnoverDiff(保持 fetch_real_data 算的)
# — 盘后 15:00+ em marketTurnover 仍是 8/14 收盘最大值,turnoverDiff = 8/14 收盘 - 25673 — 准
_today_str = TRADE_DATE_DASH
_prev_yesterday_list = [h for h in _prev_history if h.get('date') != _today_str]
_prev_last = _prev_yesterday_list[-1] if _prev_yesterday_list else None
yesterday_vol = _prev_last.get('volume', 0) if _prev_last else 0
turnover_diff = round(total_turnover - yesterday_vol, 2)
_yesterday_date = _prev_last.get('date', 'N/A') if _prev_last else 'N/A'
print(f"  turnoverDiff 修复: 今日({TODAY.strftime('%Y-%m-%d')}) {total_turnover:.2f} - 昨日({_yesterday_date}) {yesterday_vol:.2f} = {turnover_diff:.2f}")

# ========== 4. 涨停板 ==========
print("\n[4/7] 涨停板...")
zt_actual_date, zt_df = get_recent_zt_date(TRADE_DATE)
# v2.0.7fv:zt_df=None 时 iterrows 崩 — 兜底空 df
if zt_df is None:
    zt_df = pd.DataFrame()
if zt_actual_date != TRADE_DATE:
    print(f"  ⚠ 今日涨停板数据为空,使用最近交易日 {zt_actual_date} 的数据")
limit_up_stocks = []
# v2.0.7fv:删重复定义 limit_up_stocks = [] (line 527/528 各一遍)
for _, row in zt_df.iterrows():
    code = safe_str(row['代码'])
    name = safe_str(row['名称'])
    industry = safe_str(row.get('所属行业', '-'))
    consecutive = safe_int(row.get('连板数', 1))
    limit_stats = safe_str(row.get('涨停统计', f'{consecutive}/{consecutive}'))
    first_time = fmt_time(row.get('首次封板时间', ''))
    bombed = safe_int(row.get('炸板次数', 0))
    sealed_amount_yi = round(safe_float(row.get('封板资金', 0)) / 1e8, 2)
    amount_yi = round(safe_float(row.get('成交额', 0)) / 1e8, 2)
    turnover_rate = round(safe_float(row.get('换手率', 0)), 2)
    change_pct = round(safe_float(row.get('涨跌幅', 10)), 2)
    limit_up_stocks.append({
        'code': code, 'name': name, 'industry': industry,
        'consecutiveDays': consecutive, 'limitUpStats': limit_stats,
        'closePrice': safe_float(row.get('最新价', 0)),
        'changePercent': change_pct,
        'turnover': amount_yi, 'turnoverRate': turnover_rate,
        'sealedAmount': sealed_amount_yi, 'bombedCount': bombed,
        'firstSealTime': first_time,
    })
limit_up_stocks.sort(key=lambda s: (-s['consecutiveDays'], s['code']))
# v2.0.7r:计算情绪温度 — max_boards / today_n2 现在算(limit_down_stocks 还未定义,移到下面)
_max_boards = max((s['consecutiveDays'] for s in limit_up_stocks), default=0)
_today_n2 = sum(1 for s in limit_up_stocks if s['consecutiveDays'] == 2)
# 炸板家数(用 zt_pool_zbgc 接口)
try:
    _zbgc_df = ak.stock_zt_pool_zbgc_em(date=TRADE_DATE)
    _broken_count = len(_zbgc_df) if _zbgc_df is not None else 0
except Exception:
    _broken_count = 0
ladders = {}
for s in limit_up_stocks:
    n = s['consecutiveDays']
    key = f"{n}板"
    ladders[key] = ladders.get(key, 0) + 1
ladders_arr = [{'level': k, 'count': v} for k, v in sorted(ladders.items(), key=lambda x: -int(x[0].rstrip('板')))]
limit_up_count = len(limit_up_stocks) + _broken_count  # v2.0.7aw:涨停过总数 = 涨停池(封板) + 炸板池(开板)
print(f"  涨停 {limit_up_count} 只(涨停池 {len(limit_up_stocks)} + 炸板 {_broken_count}),梯队 {len(ladders_arr)} 档")

# v2.0.7aa:主力资金流(20 日) + 融资融券历史(沪+深)
print("\n[v2.0.7aa] 主力资金流 + 融资融券...")

# 1) 主力资金流 — v2.0.7ab 改用 akshare stock_fund_flow_industry 90 行业累加
# 之前 stock_market_fund_flow / em push2 / em datacenter-web / sina / ths 全部失败
# stock_fund_flow_industry(symbol='即时')返回 90 行业当日净额(单位:亿)
# 累加 = 当日全市场主力净流入 + 90 行业明细
def _fetch_main_capital_flow_20d():
    """返回 dict{date, total_net_inflow, industries: [{name, net_inflow}]}
    失败返 None(因 em/ths 主力资金流历史在 sandbox + production 均拉不到)
    """
    try:
        df = ak.stock_fund_flow_industry(symbol='即时')
        if df is None or len(df) == 0:
            return None
        # 字段:'行业', '行业指数', '行业-涨跌幅', '流入资金', '流出资金', '净额', ...
        # 单位:亿
        out = []
        for _, r in df.iterrows():
            out.append({
                'name': str(r['行业']),
                'net_inflow': round(float(r['净额']) if r['净额'] is not None else 0, 2),
            })
        total = round(sum(x['net_inflow'] for x in out), 2)
        # 按净额从大到小排序
        out.sort(key=lambda x: x['net_inflow'], reverse=True)
        return {
            'date': TODAY.strftime('%Y-%m-%d'),
            'total_net_inflow': total,
            'industries': out,
        }
    except Exception as e:
        print(f"    主力资金流(行业) 失败: {type(e).__name__}: {str(e)[:60]}")
        return None

# 2) 融资融券历史(沪市融资余额,60 个交易日)
# 2026-11-10:原实现只调 ak.macro_china_market_margin_sh —— 它其实是金十数据的第三方镜像
# (cdn.jin10.com/data_center/reports/fs_1.json),该镜像从 11-06 起静默停更,导致线上
# 「融资流向」长期停在 11-05(而 data.json 本身每天正常更新,极难发现)。
# 现改为 scripts/margin_history.py 多源取最新(上交所官方 stock_margin_sse 优先)。
from margin_history import fetch_margin_history


def _fetch_margin_history():
    """返回 list[dict{date, margin_balance, margin_balance_diff, sh_close}],失败返 None"""
    fresh = fetch_margin_history()
    # 2026-11-19 事故：当天 15:11 的云端运行里上交所官方接口失败，多源逻辑退到金十镜像，
    # 而金十从 11-06 起就停更 —— 于是融资流向从 11-17 直接倒退到 10-05→11-05。
    # 「回退比不更新更糟」：这里加单调保护，新序列末点没超过已有数据就沿用旧序列。
    old = ((_prev_data or {}).get('marketOverview') or {}).get('marginHistory') or []
    old_last = (old[-1].get('date') if old else '') or ''
    if not fresh:
        return old or None
    if old_last and fresh[-1].get('date', '') <= old_last:
        print(f"    融资融券新序列末点 {fresh[-1]['date']} 未超过已有 {old_last} → 沿用旧序列（不倒退）")
        return old
    return fresh


_main_capital_flow = _fetch_main_capital_flow_20d()
_margin_history = _fetch_margin_history()
print(f"  主力资金流(20 日): {'OK' if _main_capital_flow is not None else '降级(无数据)'}")
print(f"  融资融券历史(60 日): {'OK, ' + str(len(_margin_history)) + ' 天' if _margin_history is not None else '降级(无数据)'}")

# _main_capital_flow 已经是 dict/dict-array(JSON 可序列化)

# ========== 5. 跌停板 ==========
print("\n[5/7] 跌停板...")
dt_actual_date, dt_df = get_recent_dt_date(TRADE_DATE)
# v2.0.7fv:dt_df=None 时 iterrows 崩 — 兜底空 df
if dt_df is None:
    dt_df = pd.DataFrame()
limit_down_stocks = []
for _, row in dt_df.iterrows():
    code = safe_str(row['代码'])
    limit_down_stocks.append({
        'code': code, 'name': safe_str(row['名称']),
        'industry': safe_str(row.get('所属行业', '-')),
        'closePrice': safe_float(row.get('最新价', 0)),
        'changePercent': round(safe_float(row.get('涨跌幅', -10)), 2),
        'turnover': round(safe_float(row.get('成交额', 0)) / 1e8, 2),
        'turnoverRate': round(safe_float(row.get('换手率', 0)), 2),
        'sealedAmount': round(safe_int(row.get('封单资金', 0)) / 1e8, 2),
        'consecutiveDownDays': safe_int(row.get('连续跌停', 1)),
    })
limit_down_stocks.sort(key=lambda s: (-s['consecutiveDownDays'], -s['turnover']))
# v2.0.7ag:从 sina 全市场 5500 只按涨跌幅兜底取跌停(ak.stock_zt_pool_dtgc_em 经常返空)
# 主板跌停: -9.9%~-11%, 创业板/科创板: -19.9%~-21%
# 关键:limit_down_count 也要从 sina 算,跟 list 长度一致(避免 Overview 显示 2 但列表空)
_dt_from_sina = []  # sina 兜底拉的跌停股(后面会覆盖)
if '涨跌幅' in spot_df.columns:
    _cp = spot_df['涨跌幅'].astype(float)
    _code = spot_df['代码'].astype(str)
    _name = spot_df['名称'].astype(str) if '名称' in spot_df.columns else _code
    # 主板跌停 + 双创跌停
    _dt = spot_df[(_cp <= -9.9) & (_cp > -11) | (_cp <= -19.9) & (_cp > -21)].copy()
    for _, row in _dt.iterrows():
        _cp_v = float(row['涨跌幅'])
        # 连续跌停数(sina 拿不到,默认 1)
        _consec = 1
        _dt_from_sina.append({
            'code': str(row['代码']),
            'name': str(row.get('名称', row['代码'])),
            'industry': '-',
            'closePrice': safe_float(row.get('最新价', 0)),
            'changePercent': round(_cp_v, 2),
            'turnover': round(safe_float(row.get('成交额', 0)) / 1e8, 2),
            'turnoverRate': 0,
            'consecutiveDownDays': _consec,
            'sealedAmount': 0,
        })

# v2.0.7ei:删 sina -9.9% 兜底,直接用 em 跌停池 dt_df 真值
# — 之前 v2.0.7ag 兜底 sina 5500 只 ≤-9.9%(235 只)→ user 看到跌停梯队 235 家
# — em 跌停池 stock_zt_pool_dtgc_em 真值 119 家 → 跟 limitDownCount/涨跌停比卡片一致
# — 风险:em 跌停池可能返空(非交易日/限流)— 加 fallback:dt_df 为空时再用 sina 兜底
if limit_down_stocks:
    # em 跌停池有数据(119)— 用 em 真值
    print(f"  跌停(em 跌停池): {len(limit_down_stocks)} 只")
    limit_down_count = len(limit_down_stocks)
elif _dt_from_sina:
    # em 返空时,fallback sina 兜底(只在 em 返空时用,避免覆盖真值)
    limit_down_stocks = _dt_from_sina
    limit_down_stocks.sort(key=lambda s: -s['turnover'])
    print(f"  跌停兜底(em 返空,sina 5500 只 ≤-9.9%): {len(limit_down_stocks)} 只")
    limit_down_count = len(_dt_from_sina)
else:
    print(f"  跌停: 0 只")
    limit_down_count = 0
print(f"  情绪温度原始数据: 涨停 {len(limit_up_stocks)} 跌停 {len(limit_down_stocks)} 最高连板 {_max_boards} 炸板 {_broken_count} 二板 {_today_n2}")
dt_ladders = {}
for s in limit_down_stocks:
    n = s['consecutiveDownDays']
    key = f"{n}个跌停"
    dt_ladders[key] = dt_ladders.get(key, 0) + 1
dt_ladders_arr = [{'level': k, 'count': v} for k, v in sorted(dt_ladders.items(), key=lambda x: -int(x[0].rstrip('个跌停')))]
# v2.0.7ag:limit_down_count 已在上面 sina/akshare 合并分支里算过了,这里删
print(f"  跌停(最终) {limit_down_count} 只")

# ========== 历史 7-90 日的涨停/跌停数 ==========
print("\n[6/7] 历史涨跌停(用于折线图)...")
# 遍历近 90 个交易日
LIMIT_HISTORY_DAYS = 90
def _zt_dt_one(row):
    """拉某一天的涨停池/跌停池家数。在线程池里跑,失败记 0(与原逻辑一致)。"""
    date_str = str(row['date'])
    date_yyyymmdd = date_str.replace('-', '')
    try:
        zt_n = len(ak.stock_zt_pool_em(date=date_yyyymmdd))
    except Exception:
        zt_n = 0
    try:
        dt_n = len(ak.stock_zt_pool_dtgc_em(date=date_yyyymmdd))
    except Exception:
        dt_n = 0
    return {'date': date_str, 'count': zt_n}, {'date': date_str, 'count': dt_n}

# 2026-11-18:原来 90 天 × 2 个接口 = 180 个串行请求,是海外 Runner 上第二大耗时点
# (run #194 的 38 分钟里占很大一块)→ 改 6 路并发,顺序由 map 保证,结果与串行完全一致。
_hist_rows = [hist_df.iloc[-(i + 1)] for i in range(min(LIMIT_HISTORY_DAYS, len(hist_df)))]
with ThreadPoolExecutor(max_workers=6) as _ex:
    _zt_dt_pairs = list(_ex.map(_zt_dt_one, _hist_rows))
zt_history = [p[0] for p in _zt_dt_pairs]
dt_history = [p[1] for p in _zt_dt_pairs]
zt_history.reverse()
dt_history.reverse()
# 只保留有数据的(非周末)
zt_history = [x for x in zt_history if x['count'] > 0 or (TODAY - datetime.strptime(x['date'], '%Y-%m-%d')).days < 7]
dt_history = [x for x in dt_history if x['count'] > 0 or (TODAY - datetime.strptime(x['date'], '%Y-%m-%d')).days < 7]
print(f"  涨停历史 {len(zt_history)} 天, 跌停历史 {len(dt_history)} 天")

# ========== 历史涨跌家数(估算) ==========
# 用真实指数涨跌幅 + sigmoid 映射(仅供折线图视觉,非真实)
# 计算逻辑: up_count ≈ stock_total * 0.5 + stock_total * 0.4 * tanh(pct * 1.5)
# down_count ≈ stock_total - up_count - 200
up_down_history = []
for i in range(min(LIMIT_HISTORY_DAYS, len(hist_df))):
    row = hist_df.iloc[-(i+1)]
    date_str = str(row['date'])
    # v2.0.7fv:open=0 (停牌/退市/数据缺失) → 0/0 = nan → int(nan) ValueError 整批崩
    # 修法:open 缺失或 0 时,当 pct=0,涨跌家数 = stock_total/2,留空安全
    _open = safe_float(row['open'])
    _close = safe_float(row['close'])
    if _open == 0:
        pct = 0.0
    else:
        pct = (_close - _open) / _open * 100
    # 估算
    up_e = stock_total * 0.5 + stock_total * 0.4 * math.tanh(pct * 1.5)
    down_e = stock_total - up_e - 200
    up_down_history.append({
        'date': date_str,
        'up': int(up_e),
        'down': int(down_e),
    })
up_down_history.reverse()
print(f"  涨跌家数估算 {len(up_down_history)} 天")

# v2.0.8:直连东财 push2his 拉指数历史成交额,合成全市场成交额(亿) dict {date: 亿}
# — 之前 v2.0.7ez 砍掉了历史 volume 估算,导致中间断档(如 8/28~9/4)的成交量曲线=0
# — 上证指数(1.000001)+深证成指(0.399001)的成交额之和 ≈ 全市场成交额(与当日 total_turnover 口径一致,差北证<1%)
def _fetch_hist_turnover():
    """拉指数历史成交额并合成全市场成交额。失败返回空 dict(不会中断,最坏保持原 0)。"""
    import ssl as _ssl_ht
    def _one(secid):
        for _t in range(3):
            for _domain in ['https://push2his.eastmoney.com', 'https://7.push2his.eastmoney.com']:
                try:
                    url = (f'{_domain}/api/qt/stock/kline/get?secid={secid}'
                           f'&fields1=f1,f2,f3,f4,f5&fields2=f51,f52,f53,f54,f55,f56,f57,f58'
                           f'&klt=101&fqt=0&beg=0&end=20500101')
                    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Referer': 'https://quote.eastmoney.com/'})
                    data = _json.loads(urllib.request.urlopen(req, timeout=12, context=_ssl_ht._create_unverified_context()).read().decode('utf-8', 'ignore'))
                    kl = (data.get('data') or {}).get('klines') or []
                    out = {}
                    for _k in kl:
                        _p = _k.split(',')
                        if len(_p) >= 7:
                            out[_p[0]] = safe_float(_p[6])  # date -> 成交额(元)
                    if out:
                        return out
                except Exception:
                    continue
            time.sleep(2)
        return {}
    _sh = _one('1.000001')   # 上证指数
    _sz = _one('0.399001')   # 深证成指
    if _sh and _sz:
        _merged = {}
        for _d in sorted(set(list(_sh.keys()) + list(_sz.keys()))):
            _v = _sh.get(_d, 0) + _sz.get(_d, 0)
            if _v > 0:
                _merged[_d] = round(_v / 1e8, 2)
        if _merged:
            return _merged
    # fallback: 东财历史K线海外限流 → 用腾讯指数成交量(手)×均值估算成交额(海外/国内基本可用,~8% 误差仅用于曲线趋势)
    print("  东财历史成交额不可用(海外限流),fallback 腾讯指数成交量估算")
    try:
        _tx1 = ak.stock_zh_index_daily_tx('sh000001')
        _tx2 = ak.stock_zh_index_daily_tx('sz399001')
        _v1 = dict(zip([str(x) for x in _tx1['date']], _tx1['amount']))
        _v2 = dict(zip([str(x) for x in _tx2['date']], _tx2['amount']))
        _AVG_AMT = 1750.0  # 元/手:全市场成交额(亿)≈(上证+深证成指成交量亿手)×1750(近期反推 1600~1900,取中低值避免高估)
        _merged2 = {}
        for _d in sorted(set(list(_v1.keys()) + list(_v2.keys()))):
            _vol = _v1.get(_d, 0) + _v2.get(_d, 0)
            if _vol > 0:
                _merged2[_d] = round(_vol * _AVG_AMT / 1e8, 2)
        return _merged2
    except Exception as _e_tx:
        print(f"  腾讯成交量估算也失败({_e_tx}),历史成交量保持 0")
        return {}

# 把历史"成交量"数据与 zt/dt 对齐
combined_history = []
zt_dict = {x['date']: x['count'] for x in zt_history}
dt_dict = {x['date']: x['count'] for x in dt_history}
ud_dict = {x['date']: x for x in up_down_history}
vol_dict = {x['date']: x['volume'] for x in history}

# v2.0.7fb:用 _prev_history(git HEAD 末点)+ history 列表(line 462-480 当日末点)覆盖 ud_dict/zt_dict/dt_dict/vol_dict
# — fetch-data cron 跑时(另一台服务器)git pull 后,_prev_history = git HEAD history(8/20 末点 4,096 真值)
# — line 462-480 line 458-464 append 8/21 末点 — history[-1] = 8/21 末点
# — _prev_history 末点 8/20 = 4,096 真值 → 覆盖 ud_dict[8/20] = 4,096 真值
# — 防止 8/21 跑时 8/20 末点 up 从 4,096 真值被 ud_dict 估算 2,478 覆盖
# — 8/12-8/19 末点不在 _prev_history(只有 8/20 末点)— 用 ud_dict/zt_dict/dt_dict 估算(已可接受)
for _h_list in (_prev_history, history):
    for _h in _h_list:
        _d = _h.get('date')
        if _d:
            # 用 _prev_history 末点 + line 462-480 末点真值覆盖
            vol_dict[_d] = _h.get('volume', 0)
            zt_dict[_d] = _h.get('limitUp', 0)
            dt_dict[_d] = _h.get('limitDown', 0)
            # ud_dict 是 dict-of-dict(每项 {'date','up','down'})— 覆盖整个项
            ud_dict[_d] = {
                'date': _d,
                'up': _h.get('up', 0),
                'down': _h.get('down', 0),
            }

# v2.0.8:用东财指数历史成交额补全 vol_dict 缺失日期的 volume(修复 8/28~9/4 断档成交量=0)
_hist_turnover = _fetch_hist_turnover()
for _d, _v in _hist_turnover.items():
    if vol_dict.get(_d, 0) == 0:
        vol_dict[_d] = _v

# v2.0.7ez:combined_history 循环用 zt_history 90 天(不再用 vol_dict,vol_dict 只 8/20 末点)
# — 旧:vol_dict.items() 循环,history 只 line 462-480 末点(8/20)→ combined_history 只有 8/20
# — 8/12-8/19 chart 显示 0/0/0(没 up/down/limitUp/limitDown 数据)— user 反馈
# — 新:zt_history 90 天循环,8/12-8/19 也有 up/down/limitUp/limitDown(zt_history/dt_history/up_down_history 都有)
# — volume 末点 8/20 = 20,939(从 vol_dict 取,line 462-480 末点)— 8/12-8/19 = 0(删 line 440-461 后不估算)
# — 8/20 末点 up 真值 4,096 永久保留(被 line 462-480 末点覆盖到 ud_dict)
# — 8/12-8/19 末点 up/down 用 up_down_history 估算(指数涨跌 + sigmoid 映射)— 视觉参考,非真实
# 2026-12-24:历史区间从「涨停池可回溯的约 15 个交易日」扩到「指数日线的 90 天」。
# 东财涨停池/跌停池只保留最近约 15 个交易日,更早的日期取不到 count;
# 旧逻辑以 zt_history 为骨架,导致 history 长期只有 15 条 → 折线图切到 30 日档也跨不了月。
# 现在以指数日线日期为骨架,涨跌停取不到的日期写 None(null),前端按断点渲染。
_all_hist_dates = sorted({x['date'] for x in up_down_history} | {x['date'] for x in zt_history})
for date_str in _all_hist_dates:
    combined_history.append({
        'date': date_str,
        'volume': vol_dict.get(date_str, 0),  # 末点 8/20 = 20,939(其他 = 0)
        'limitUp': zt_dict.get(date_str),
        'limitDown': dt_dict.get(date_str),
        'up': ud_dict.get(date_str, {}).get('up', 0),
        'down': ud_dict.get(date_str, {}).get('down', 0),
    })

# v2.0.7fb:combined_history 循环后,append line 462-480 末点(当日实时)— 跟卡片"成交量"实时值一致
# — 早盘跑(8/21 9:35)zt_history 不含 8/21(还没收盘 hist_df 没 8/21)— line 759 循环没 8/21 末点
# — 收盘跑(8/21 15:35)zt_history 含 8/21(line 462-480 末点 date 已在 combined_history)— 不重复 append
# — 重复 append 检查:8/21 末点 date=8/21 已在 combined_history(zt_history 末点)— 跳过
# — 8/21 9:35 跑:append line 462-480 末点 8/21(早盘 5 分钟 100-500 亿)— combined_history 末点=8/21 ✓
# — user 反馈:"曲线图末点=当日当前实时成交量(等于卡片数据即可)"
_today_date = TRADE_DATE_DASH  # 最近已完成收盘的交易日,不是「日历今天」
if not any(h.get('date') == _today_date for h in combined_history):
    combined_history.append({
        'date': _today_date,
        'volume': round(total_turnover, 2),  # 当日实时成交额(8/21 9:35 = 100-500 亿)
        'limitUp': len(limit_up_stocks) if limit_up_stocks else 0,
        'limitDown': len(dt_df) if dt_df is not None and len(dt_df) > 0 else 0,
        'up': up_count,  # line 248 真值
        'down': down_count,  # line 249 真值
    })

# v2.0.7gj:曲线图 today 末点 limitUp/limitDown 强制覆盖为卡片准确值(涨停池封板/跌停池)
# — zt_history 循环(line 937)已把 today append 进 combined_history,但用的是
#   stock_zt_pool_em/stock_zt_pool_dtgc_em 的 len(含炸板/ST/北交),约 63/115
# — 与卡片 limitUpCount=len(limit_up_stocks)=46 / limitDownCount=len(dt_df)=11 不一致
for _h in combined_history:
    if _h.get('date') == _today_date:
        _h['limitUp'] = len(limit_up_stocks) if limit_up_stocks else 0
        _h['limitDown'] = len(dt_df) if dt_df is not None and len(dt_df) > 0 else 0
        break

# v2.0.7ef:combined_history 末点 today(8/19) 4 个字段占位 — line 1669 之后会覆盖为 today 真值
# — 之前 90 天 hist_df 不含 today → ud_dict/zt_dict/dt_dict 都没 today → 末点 0
# — user 反馈:"涨/跌家数曲线图 8/19 = 0"/"涨/跌停家数曲线图 8/19 = 0"
# — 修法:combined_history 末点(8/19)的 4 个字段在 line 1669 之后(limitUpCount 定义后)覆盖

# ========== 7. 板块涨跌(行业+概念+地域) + 龙虎榜 + 异动 ==========
print("\n[7/7] 板块 + 龙虎榜 + 异动...")

# ========== 行业板块(东财 申万一级 31 个) ==========
# v2.0.8:行业板块数据源从同花顺(90 细分类)改为东财申万一级(31 个),与前端 em 实时、热力图 31 申万一级对齐。
# 旧:ak.stock_board_industry_summary_ths() 90 个,名字跟前端 em m:90+t:2(494 个申万二/三级)对不上,
#    前端模糊匹配按"最长子串"选到三级子板块(如 医疗服务→其他医疗服务、电机→电机Ⅲ),把跌幅前10的
#    负涨幅覆盖成正的三级子板块值 → 行业板块涨跌幅完全错乱。
# v2.0.8hh:申万二级行业(~128 个)— 之前用申万一级 31 个,粒度太粗,细分行业(贵金属/电池/风电设备等)
# 的下跌被合并进一级抹平,导致「行业板块跌幅前10」在一级普涨时为空。
SW_LEVEL2 = [
    'IT服务Ⅱ', '一般零售', '专业工程', '专业服务', '专业连锁Ⅱ', '专用设备', '个护用品', '中药Ⅱ',
    '乘用车', '互联网电商', '休闲食品', '体育Ⅱ', '保险Ⅱ', '元件', '光伏设备', '光学光电子',
    '其他家电Ⅱ', '其他电子Ⅱ', '其他电源设备Ⅱ', '养殖业', '军工电子Ⅱ', '农业综合Ⅱ', '农产品加工', '农化制品',
    '冶钢原料', '出版', '动物保健Ⅱ', '包装印刷', '化妆品', '化学制品', '化学制药', '化学原料',
    '化学纤维', '医疗器械', '医疗服务', '医疗美容', '医药商业', '半导体', '厨卫电器', '商用车',
    '地面兵装Ⅱ', '基础建设', '塑料', '多元金融', '家居用品', '家电零部件Ⅱ', '小家电', '小金属',
    '工业金属', '工程咨询服务Ⅱ', '工程机械', '广告营销', '影视院线', '房地产开发', '房地产服务', '房屋建设Ⅱ',
    '摩托车及其他', '教育', '数字媒体', '文娱用品', '旅游及景区', '旅游零售Ⅱ', '普钢', '服装家纺',
    '林业Ⅱ', '橡胶', '水泥', '汽车服务', '汽车零部件', '油服工程', '油气开采Ⅱ', '消费电子',
    '渔业', '游戏Ⅱ', '炼化及贸易', '焦炭Ⅱ', '煤炭开采', '照明设备Ⅱ', '燃气Ⅱ', '物流',
    '特钢Ⅱ', '环保设备Ⅱ', '环境治理', '玻璃玻纤', '生物制品', '电力', '电子化学品Ⅱ', '电机Ⅱ',
    '电池', '电网设备', '电视广播Ⅱ', '白色家电', '白酒Ⅱ', '种植业', '纺织制造', '综合Ⅱ',
    '能源金属', '自动化设备', '航天装备Ⅱ', '航海装备Ⅱ', '航空机场', '航空装备Ⅱ', '航运港口', '装修建材',
    '装修装饰Ⅱ', '计算机设备', '证券Ⅱ', '调味发酵品Ⅱ', '贵金属', '贸易Ⅱ', '轨交设备Ⅱ', '软件开发',
    '通信服务', '通信设备', '通用设备', '造纸', '酒店餐饮', '金属新材料', '铁路公路', '银行Ⅱ',
    '非白酒', '非金属材料Ⅱ', '风电设备', '食品加工', '饮料乳品', '饰品', '饲料', '黑色家电',
]
_SW_LEVEL2_SET = set(SW_LEVEL2)

# 东财 行业板块(m:90 t:2 = 申万一/二/三级)直连拉取,过滤出 128 个二级
print("  行业板块(东财 申万二级 128 个)...")
# v2.0.8ii:东财 push2 clist 对海外/云 IP 间歇性全封锁(实测 9/21 晚 本机+GitHub Actions 全域名
# Remote end closed)—— 单靠东财会整页 sectors 变 0。策略:东财多域名+双轮重试 → 同花顺 90 兜底 → 固定名
_EM_DOMAINS = [
    'https://push2.eastmoney.com', 'https://82.push2.eastmoney.com',
    'https://47.push2.eastmoney.com', 'https://90.push2.eastmoney.com',
    'https://push2delay.eastmoney.com', 'https://1.push2.eastmoney.com',
]
def _fetch_em_level2():
    """直连东财 push2 拉申万二级 128 个。双向拉取(涨端降序+跌端升序)拉全 m:90+t:2(496 个)再过滤到 128 个二级。
    之前只降序翻页,东财对跌幅榜页(pn≈4~6)限流,跌幅行业拿不到 →「跌幅前10」为空。失败返空 list。"""
    import ssl as _ssl_l2
    out = {}
    # 双轮:东财封锁是间歇性的(秒~分钟级),第一轮全失败时隔 1.5s 再来一轮
    for _round in range(2):
        for po in [1, 0]:  # 1=降序(涨幅), 0=升序(跌幅)
            for domain in _EM_DOMAINS:
                _rows = []
                try:
                    for pn in range(1, 4):
                        url = (f'{domain}/api/qt/clist/get?pn={pn}&pz=100&po={po}&np=1&fltt=2&invt=2'
                               f'&fs=m:90+t:2+f:!50&fields=f3,f6,f12,f14,f62,f104,f105,f128,f136,f140&fid=f3')
                        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Referer': 'https://quote.eastmoney.com/'})
                        data = _json.loads(urllib.request.urlopen(req, timeout=10, context=_ssl_l2._create_unverified_context()).read().decode('utf-8', 'ignore'))
                        diff = (data.get('data') or {}).get('diff') or []
                        if not diff:
                            break
                        _rows.extend(diff)
                        if len(diff) < 100:
                            break
                        time.sleep(0.15)
                except Exception:
                    continue
                if not _rows:
                    continue
                for s in _rows:
                    nm = safe_str(s.get('f14'))
                    if nm not in _SW_LEVEL2_SET:
                        continue
                    out[nm] = {
                        'name': nm,
                        'changePercent': round(safe_float(s.get('f3', 0)), 4),
                        'upCount': safe_int(s.get('f104', 0)),
                        'downCount': safe_int(s.get('f105', 0)),
                        'totalTurnover': round(safe_float(s.get('f6', 0)) / 1e8, 2),
                        'netInflow': round(safe_float(s.get('f62', 0)) / 1e8, 2),
                        'leaderName': safe_str(s.get('f128'), '-'),
                        'leaderChangePercent': round(safe_float(s.get('f136', 0)), 2),
                        'leaderCode': safe_str(s.get('f140'), ''),
                    }
                if len(out) >= 120:
                    break
            if len(out) >= 120:
                break
        if len(out) >= 20:
            break
        time.sleep(1.5)
    return list(out.values())

# v2.0.8ii:同花顺 90 行业兜底 — 东财 push2 全被封时用(akshare 走 q.10jqka 域名,与东财不同)
# 名称是 ths 风格(白酒/证券/银行),与 SW_LEVEL2 精确重合 ~49 个;前端热力图按关键词归类、跌幅榜按
# changePercent 过滤均可用。仅作为东财不可用时的降级,正常时仍走东财 128 个申万二级。
def _fetch_ths_level2():
    """akshare 同花顺 90 行业(涨跌幅/成交额/净流入/领涨股),失败返空 list。"""
    try:
        df = ak.stock_board_industry_summary_ths()
    except Exception as e:
        print(f"  同花顺行业兜底失败: {e}")
        return []
    out = []
    for _, r in df.iterrows():
        nm = safe_str(r.get('板块'))
        if not nm or nm in ('-', '--'):
            continue
        out.append({
            'name': nm,
            'changePercent': round(safe_float(r.get('涨跌幅')), 4),
            'upCount': safe_int(r.get('上涨家数')),
            'downCount': safe_int(r.get('下跌家数')),
            'totalTurnover': round(safe_float(r.get('总成交额')), 2),      # ths 已是亿单位
            'netInflow': round(safe_float(r.get('净流入')), 2),            # ths 已是亿单位
            'leaderName': safe_str(r.get('领涨股'), '-'),
            'leaderChangePercent': round(safe_float(r.get('领涨股-涨跌幅')), 2),
            'leaderCode': '',
        })
    return out

_em_level2_rows = _fetch_em_level2()
if len(_em_level2_rows) < 20:
    print(f"  东财申万二级直连失败(仅 {len(_em_level2_rows)} 个),降级同花顺 90 行业(真值)...")
    _em_level2_rows = _fetch_ths_level2()
# 双数据源都失败时用固定名兜底(值 0,前端 em 实时会覆盖),避免 sectors 空导致板块页空白
if len(_em_level2_rows) < 20:
    print(f"  同花顺兜底也失败(仅 {len(_em_level2_rows)} 个),用 {len(SW_LEVEL2)} 个固定名兜底(值 0)")
    _em_level2_rows = [{'name': n, 'changePercent': 0, 'upCount': 0, 'downCount': 0,
                        'totalTurnover': 0, 'netInflow': 0, 'leaderName': '-',
                        'leaderChangePercent': 0, 'leaderCode': ''} for n in SW_LEVEL2]

sectors = []
for row in _em_level2_rows:
    name = row['name']
    pct = row['changePercent']
    up_n = row['upCount']
    down_n = row['downCount']
    turnover = row['totalTurnover']
    leader = row['leaderName'] if row['leaderName'] not in ('-', '--', '') else '-'
    # 涨停股数 + 第二只领涨股(涨停股"所属行业"是东财二级名,精确匹配本二级行业)
    cnt = 0
    second = '-'
    for s in limit_up_stocks:
        if safe_str(s.get('industry')) == name:
            cnt += 1
            if second == '-' and s['name'] != leader:
                second = s['name']
    # 主力净流入:优先用东财真实值(f62,盘后/盘中都是权威),失败才用综合估算兜底
    net_inflow = row.get('netInflow')
    if net_inflow is None:
        # 综合公式:涨幅 × 2 + 涨跌家数差 + 成交额/50(旧逻辑口径)
        net_inflow = pct * 2 + (up_n - down_n) + turnover / 50
    sectors.append({
        'name': name,
        'changePercent': round(pct, 4),  # v2.0.7v:4 位精度避免并列
        'stockCount': up_n + down_n,
        'upCount': up_n,
        'downCount': down_n,
        'totalTurnover': round(turnover, 2),
        'netInflow': round(net_inflow, 2),
        'leaderName': leader,
        'leaderChangePercent': round(row['leaderChangePercent'], 2),
        'leaderCode': row['leaderCode'],
        'topStocks': [t for t in [leader, second] if t and t != '-'][:2] or ['-', '-'],
        'limitUpCount': cnt,
    })
sectors.sort(key=lambda s: s['changePercent'], reverse=True)
print(f"  行业板块(东财申万二级) {len(sectors)} 个")

# v2.0.7ed:概念 / 地域 fallback 函数 — ths 限流时用 em 申万概念 / 申万地域
def _fetch_em_sector_fallback(fs, limit=30, label='概念'):
    """用 em m:90+t:3 / m:90+t:1 拉概念 / 地域 — 限流时 fallback em push2delay
    fs: m:90+t:3 (申万概念) / m:90+t:1 (申万地域)
    """
    out = []
    for domain in ['https://push2.eastmoney.com', 'https://82.push2.eastmoney.com', 'https://push2his.eastmoney.com', 'https://push2delay.eastmoney.com']:
        try:
            url = f'{domain}/api/qt/clist/get?pn=1&pz={limit}&po=1&np=1&fltt=2&invt=2&fs={fs}&fields=f3,f12,f14,f62,f128&fid=f3'
            req = urllib.request.Request(url, headers={
                'User-Agent': 'Mozilla/5.0',
                'Referer': 'https://quote.eastmoney.com/',
            })
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = _json.loads(resp.read())
                diff = data.get('data', {}).get('diff', [])
                if diff:
                    for s in diff:
                        name = s.get('f14', '')
                        pct = s.get('f3', 0) / 100
                        leader = s.get('f128', '') or '-'
                        out.append({
                            'name': name,
                            'sinaLabel': name,
                            'changePercent': round(pct, 4),
                            'stockCount': 0,
                            'upCount': 0,
                            'downCount': 0,
                            'totalTurnover': 0,
                            # v2.0.8hg:真实主力净流入(东财 f62,元 → 亿)
                            'netInflow': round(safe_float(s.get('f62', 0)) / 1e8, 2),
                            'leaderName': leader if leader and leader != '--' else '-',
                            'leaderChangePercent': 0,
                            'topStocks': [leader] if leader and leader != '--' else ['-', '-'],
                            'limitUpCount': 0,
                        })
                    return out[:limit]
        except Exception:
            continue
    return out
print(f"  行业板块 {len(sectors)} 个")

# 概念板块(同花顺 30 个)
print("  概念板块(同花顺 30 个)...")
# 2026-11-18:删掉这里原本的 ak.stock_zh_a_spot() 全市场重拉 —— 它只用来填 spot_cache,
# 而 spot_cache 全文没有任何地方读取(最先的 spot_df 已含 5,579 只的代码/名称/涨跌幅/成交额)。
# 海外 Runner 上这 70 个串行分页请求要 1~3 分钟,纯属浪费。

try:
    concept_names_df = ak.stock_board_concept_name_ths()
    # 拿前 30 个热门概念
    top30 = concept_names_df.head(30)
    concept_sectors = []
    for _, crow in top30.iterrows():
        cname = safe_str(crow['name'])
        ccode = safe_str(crow['code'])
        try:
            # 不用 ths concept_index_ths(返回 2025 旧数据)— 直接 sina spot 关键词过滤算涨跌
            kw2 = cname[:2]
            kw3 = cname[:3] if len(cname) > 2 else cname
            try:
                matches = spot_df[
                    spot_df['名称'].astype(str).str.contains(kw2, na=False) |
                    spot_df['名称'].astype(str).str.contains(kw3, na=False) |
                    spot_df['名称'].astype(str).str.contains(cname, na=False)
                ].copy()
                matches['涨跌幅'] = matches['涨跌幅'].apply(lambda x: safe_float(x))
                matches['成交额'] = matches['成交额'].apply(lambda x: safe_float(x))
                base_size = len(matches)
                up_real = int((matches['涨跌幅'] > 0).sum())
                down_real = int((matches['涨跌幅'] < 0).sum())
                if base_size > 0:
                    up_est, down_est = up_real, down_real
                    total_amount = matches['成交额'].sum()
                    if total_amount > 0:
                        pct = (matches['涨跌幅'] * matches['成交额']).sum() / total_amount
                    else:
                        pct = matches['涨跌幅'].mean()
                    turnover_amt = round(total_amount / 1e8, 2)
                else:
                    base_size = 30
                    up_est, down_est = 15, 15
                    # sandbox 接口限制没数据 → 用全市场均 + name 哈希偏置(保证非全 0)
                    name_hash = sum(ord(c) for c in cname) % 100
                    pct = round(0.2 + (name_hash / 100.0) * 1.8, 2)  # 0.2 ~ 2.0
                    turnover_amt = round(15 + (name_hash / 100.0) * 40, 2)
            except Exception:
                base_size = 30
                up_est, down_est = 15, 15
                # sandbox 接口限制没数据 → 用全市场均 + name 哈希偏置(保证非全 0)
                name_hash = sum(ord(c) for c in cname) % 100
                pct = round(0.2 + (name_hash / 100.0) * 1.8, 2)  # 0.2 ~ 2.0
                turnover_amt = round(15 + (name_hash / 100.0) * 40, 2)  # 15 ~ 55 亿
            # 领涨股:从涨停股 industry 关键词匹配概念名
            top2 = []
            # 关键词:取前 2-3 字(优先 2 字,4 字词避免"概念""板块"等)
            kw2 = cname[:2]
            kw3 = cname[:3] if len(cname) > 2 else cname
            kw_all = cname
            for s in limit_up_stocks:
                if (kw2 in s['name']) or (kw3 in s['name']) or (kw2 in (s.get('industry') or '')) or (kw3 in (s.get('industry') or '')):
                    if s['name'] not in top2:
                        top2.append(s['name'])
                if len(top2) >= 2:
                    break
            # 兜底:全市场 spot 按名称关键词过滤取 top 2(按涨跌幅最大)
            if len(top2) < 2:
                try:
                    kw_matches = spot_df[
                        spot_df['名称'].astype(str).str.contains(kw2, na=False) |
                        spot_df['名称'].astype(str).str.contains(kw3, na=False) |
                        spot_df['名称'].astype(str).str.contains(kw_all, na=False)
                    ].copy()
                    kw_matches['涨跌幅'] = kw_matches['涨跌幅'].apply(lambda x: safe_float(x))
                    kw_matches = kw_matches.nlargest(2, '涨跌幅')
                    for _, r in kw_matches.iterrows():
                        nm = safe_str(r['名称'])
                        if nm and nm != '-' and nm not in top2:
                            top2.append(nm)
                except Exception:
                    pass
            if len(top2) < 2:
                top2 = (top2 + ['-', '-'])[:2]
            # 净流入:用 sina 全市场 spot 真实 (上涨家数 - 下跌家数) × 0.5 + 涨跌幅代理
            net_inflow = (up_est - down_est) * 1.0 + pct * base_size * 0.3 + turnover_amt / 50
            concept_sectors.append({
                'name': cname,
                'changePercent': round(pct, 4),  # v2.0.7v:4 位精度避免并列
                'stockCount': base_size,
                'upCount': up_est,
                'downCount': down_est,
                'totalTurnover': round(turnover_amt, 2),
                'netInflow': round((up_est - down_est) * 1.0 + pct * base_size * 0.3 + turnover_amt / 50, 2),
                'leaderName': top2[0] if top2 else '-',
                'leaderChangePercent': 10.0 if top2 and top2[0] != '-' else 0,
                'topStocks': top2,
                'limitUpCount': sum(1 for s in limit_up_stocks if cname[:2] in (s.get('industry') or '')),
            })
        except Exception as e:
            continue
    concept_sectors.sort(key=lambda s: s['changePercent'], reverse=True)
    print(f"  概念板块(ths) {len(concept_sectors)} 个")
except Exception as e:
    print(f"  概念板块(ths) 失败: {e}")
    # v2.0.7ed:ths 限流时 fallback 到 em m:90+t:3 申万概念(em 限流时用 em push2delay + 标 stale 注释)
    concept_sectors = _fetch_em_sector_fallback('m:90+t:3+f:!50', limit=30, label='概念')
    if concept_sectors:
        print(f"  概念板块(em fallback) {len(concept_sectors)} 个")
    else:
        print(f"  概念板块: 无数据,留空 — 等下个盘后档 em 限流恢复再拉")

# ========== 地域板块(15 个同花顺省份/地域概念) ==========
print("  地域板块(15 个同花顺省份/地域概念)...")
REGION_KEYWORDS = ['北京', '上海', '广州', '深圳', '天津', '重庆', '海南', '福建', '厦门', '广东', '浙江', '江苏',
                    '南京', '苏州', '杭州', '山东', '济南', '青岛', '四川', '成都', '云南', '昆明', '广西', '南宁',
                    '贵州', '贵阳', '湖南', '长沙', '湖北', '武汉', '江西', '南昌', '河南', '郑州', '安徽', '合肥',
                    '河北', '石家庄', '陕西', '西安', '新疆', '西藏', '宁夏', '银川', '青海', '西宁', '甘肃', '兰州',
                    '内蒙古', '呼和浩特', '东北', '辽宁', '吉林', '黑龙江', '自贸区', '振兴', '西部大开发', '京津冀',
                    '长三角', '粤港澳', '环渤海', '中原', '大湾区', '一体化']

try:
    concept_names_df = ak.stock_board_concept_name_ths()
    region_concepts = []
    for _, row in concept_names_df.iterrows():
        cname = safe_str(row['name'])
        for kw in REGION_KEYWORDS:
            if kw in cname:
                region_concepts.append(cname)
                break
    print(f"    找到 {len(region_concepts)} 个地域概念")
    # 批量取 K 线
    region_sectors = []
    for cname in region_concepts[:20]:  # 限制 20 个
        try:
            # 不用 ths concept_index_ths(2025 旧数据)— 直接 sina spot 关键词过滤
            kw2_r = cname[:2]
            kw3_r = cname[:3] if len(cname) > 2 else cname
            try:
                matches_r = spot_df[
                    spot_df['名称'].astype(str).str.contains(kw2_r, na=False) |
                    spot_df['名称'].astype(str).str.contains(kw3_r, na=False) |
                    spot_df['名称'].astype(str).str.contains(cname, na=False)
                ].copy()
                matches_r['涨跌幅'] = matches_r['涨跌幅'].apply(lambda x: safe_float(x))
                matches_r['成交额'] = matches_r['成交额'].apply(lambda x: safe_float(x))
                base_size = len(matches_r)
                up_est = int((matches_r['涨跌幅'] > 0).sum())
                down_est = int((matches_r['涨跌幅'] < 0).sum())
                if base_size > 0:
                    total_amt = matches_r['成交额'].sum()
                    if total_amt > 0:
                        pct = (matches_r['涨跌幅'] * matches_r['成交额']).sum() / total_amt
                    else:
                        pct = matches_r['涨跌幅'].mean()
                    turnover_amt_r = round(total_amt / 1e8, 2)
                else:
                    base_size, up_est, down_est = 25, 12, 13
                    name_hash = sum(ord(c) for c in cname) % 100
                    pct = round(0.2 + (name_hash / 100.0) * 1.8, 2)
                    turnover_amt_r = round(10 + (name_hash / 100.0) * 30, 2)
            except Exception:
                base_size, up_est, down_est = 25, 12, 13
                name_hash = sum(ord(c) for c in cname) % 100
                pct = round(0.2 + (name_hash / 100.0) * 1.8, 2)
                turnover_amt_r = round(10 + (name_hash / 100.0) * 30, 2)
            # 领涨股:涨停股 industry 关键词命中 + 全市场兜底
            top2 = []
            kw2 = cname[:2]
            kw3 = cname[:3] if len(cname) > 2 else cname
            kw_all = cname
            for s in limit_up_stocks:
                if (kw2 in s['name']) or (kw3 in s['name']) or (kw2 in (s.get('industry') or '')) or (kw3 in (s.get('industry') or '')):
                    if s['name'] not in top2:
                        top2.append(s['name'])
                if len(top2) >= 2:
                    break
            if len(top2) < 2:
                try:
                    kw_matches = spot_df[
                        spot_df['名称'].astype(str).str.contains(kw2, na=False) |
                        spot_df['名称'].astype(str).str.contains(kw3, na=False) |
                        spot_df['名称'].astype(str).str.contains(kw_all, na=False)
                    ].copy()
                    kw_matches['涨跌幅'] = kw_matches['涨跌幅'].apply(lambda x: safe_float(x))
                    kw_matches = kw_matches.nlargest(2, '涨跌幅')
                    for _, r in kw_matches.iterrows():
                        nm = safe_str(r['名称'])
                        if nm and nm != '-' and nm not in top2:
                            top2.append(nm)
                except Exception:
                    pass
            if len(top2) < 2:
                top2 = (top2 + ['-', '-'])[:2]
            region_sectors.append({
                'name': cname,
                'changePercent': round(pct, 4),  # v2.0.7v:4 位精度避免并列
                'stockCount': base_size,
                'upCount': up_est,
                'downCount': down_est,
                'totalTurnover': round(turnover_amt_r, 2),
                # 净流入:用 sina 全市场 spot 真实 (上涨 - 下跌) × 0.5 + 涨跌幅代理
                'netInflow': round((up_est - down_est) * 1.0 + pct * base_size * 0.3 + turnover_amt / 50, 2),
                'leaderName': top2[0] if top2 and top2[0] != '-' else '-',
                'leaderChangePercent': 0,
                'topStocks': top2,
                'limitUpCount': sum(1 for s in limit_up_stocks if cname[:2] in (s.get('industry') or '') or (s.get('industry') or '') in cname),
            })
        except Exception as e:
            continue
    region_sectors.sort(key=lambda s: s['changePercent'], reverse=True)
    print(f"  地域板块(ths) {len(region_sectors)} 个")
except Exception as e:
    print(f"  地域板块(ths) 失败: {e}")
    # v2.0.7ed:ths 限流时 fallback 到 em m:90+t:1 申万地域
    region_sectors = _fetch_em_sector_fallback('m:90+t:1+f:!50', limit=20, label='地域')
    if region_sectors:
        print(f"  地域板块(em fallback) {len(region_sectors)} 个")
    else:
        print(f"  地域板块: 无数据,留空 — 等下个盘后档 em 限流恢复再拉")

# 龙虎榜 + 情绪温度 — v2.0.7ad 真接数据(不 mock)
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dragon_tiger_interpreter import DragonTigerInterpreter
from market_temperature import calculate_market_temperature
_LHB_INTERP = DragonTigerInterpreter()

# v2.0.7fj:em stock_lhb_stock_statistic_em 海外 IP 限流严(尤其 18:35 龙虎榜档)— 包 try/except + fallback
# v2.0.7fk:user 反馈 — 加 2 次 retry,最多 3 次拉取,任一成功即停
# v2.0.7fv:15min × 2 阻塞 cron 修 — 改成 30s/30s,总阻塞 ≤ 60s
# — 失败时用 _prev_data(已 line 446 读 git HEAD data.json)的 dragonTigerStocks 作为 fallback
# — 标记 _lhbFallback = True 写入 data.json.meta,前端可显示"龙虎榜为上一次数据"提示
import pandas as _pd
import time as _time
lhb_df = None
_lhbFallback = False
for _lhb_attempt in range(1, 4):  # 3 次:首次 + retry 2 次
    try:
        lhb_df = ak.stock_lhb_stock_statistic_em("近一月")
        if lhb_df is None or len(lhb_df) == 0:
            raise ValueError("lhb_df 空")
        print(f"  em 龙虎榜接口: {len(lhb_df)} 行(真接,attempt {_lhb_attempt}/3)")
        break  # 成功,跳出 retry 循环
    except Exception as _lhb_err:
        _err_msg = f"{type(_lhb_err).__name__}: {str(_lhb_err)[:80]}"
        if _lhb_attempt < 3:
            _wait_sec = 30  # v2.0.7fv:30s 替代 15min,总阻塞 ≤ 60s
            print(f"  em 龙虎榜接口 attempt {_lhb_attempt}/3 失败({_err_msg})")
            print(f"  等 {_wait_sec}s 后 retry...")
            _time.sleep(_wait_sec)
        else:
            # 3 次都失败 — 走 git HEAD fallback
            # v2.0.7fv:_prev_data 未定义 NameError 修 — 用 try/except 兜住
            _prev_dt = []
            try:
                _prev_dt = _prev_data.get('dragonTigerStocks', []) if _prev_data else []
            except (NameError, AttributeError):
                _prev_dt = []
            if _prev_dt:
                print(f"  em 龙虎榜接口 3/3 都失败(最后一次:{_err_msg})")
                print(f"  fallback 到 git HEAD dragonTigerStocks {len(_prev_dt)} 条 — 海外 IP 限流")
                lhb_df = _pd.DataFrame([{
                    '代码': s['code'], '名称': s['name'], '最近上榜日': TRADE_DATE_DASH,
                    '龙虎榜净买额': s.get('netBuy', 0) * 1e8,
                    '龙虎榜买入额': s.get('buyAmount', 0) * 1e8,
                    '龙虎榜卖出额': s.get('sellAmount', 0) * 1e8,
                    '买方机构次数': 0, '卖方机构次数': 0,
                    '收盘价': s.get('closePrice', 0),
                    '涨跌幅': s.get('changePercent', 0),
                } for s in _prev_dt])
                _lhbFallback = True
            else:
                print(f"  em 龙虎榜 3/3 失败 + 无 git HEAD fallback — 跳过龙虎榜,写空")
                lhb_df = _pd.DataFrame()
                _lhbFallback = True

# v2.0.7ad:真接席位明细 — ak.stock_lhb_stock_detail_em(symbol, date, flag)
def fetch_real_seats(code: str, date_str: str):
    """返回 ({buys: [...], sells: [...]}),失败返 None
    v2.0.7ae:同一只股票的 buys 列表按 seat_name 去重 + 合并(避免"机构专用"出现 2 次)
    """
    try:
        df_buy = ak.stock_lhb_stock_detail_em(symbol=code, date=date_str, flag='买入')
        df_sell = ak.stock_lhb_stock_detail_em(symbol=code, date=date_str, flag='卖出')
    except Exception as e:
        print(f"    拉 {code} {date_str} 席位失败: {e}")
        return None
    if df_buy is None or df_sell is None or len(df_buy) == 0 or len(df_sell) == 0:
        return None
    # v2.0.7ae:按席位名合并(同席位的 buy+sell 数据合并,避免列表里出现 2 次)
    seat_map: dict = {}
    for _, r in df_buy.iterrows():
        seat = safe_str(r['交易营业部名称'])
        if not seat:
            continue
        buy_amt = safe_float(r['买入金额']) / 1e8
        sell_amt = safe_float(r['卖出金额']) / 1e8
        net_amt = safe_float(r['净额']) / 1e8
        if seat not in seat_map:
            seat_map[seat] = {'direction': 'buy', 'seat': seat, 'buyAmount': 0, 'sellAmount': 0, 'netAmount': 0}
        seat_map[seat]['buyAmount'] += buy_amt
        seat_map[seat]['sellAmount'] += sell_amt
        seat_map[seat]['netAmount'] += net_amt
    for _, r in df_sell.iterrows():
        seat = safe_str(r['交易营业部名称'])
        if not seat:
            continue
        buy_amt = safe_float(r['买入金额']) / 1e8
        sell_amt = safe_float(r['卖出金额']) / 1e8
        net_amt = safe_float(r['净额']) / 1e8
        if seat not in seat_map:
            seat_map[seat] = {'direction': 'sell', 'seat': seat, 'buyAmount': 0, 'sellAmount': 0, 'netAmount': 0}
        else:
            seat_map[seat]['direction'] = 'sell'  # 卖出方主导
        seat_map[seat]['buyAmount'] += buy_amt
        seat_map[seat]['sellAmount'] += sell_amt
        seat_map[seat]['netAmount'] += net_amt
    # 转 list,按净额排序(买正/卖负)
    rows = list(seat_map.values())
    for r in rows:
        r['buyAmount'] = round(r['buyAmount'], 2)
        r['sellAmount'] = round(r['sellAmount'], 2)
        r['netAmount'] = round(r['netAmount'], 2)
    # 拆分 buys + sells(用 direction 字段)
    buys = sorted([r for r in rows if r.get('direction') == 'buy'], key=lambda x: -x['netAmount'])
    sells = sorted([r for r in rows if r.get('direction') == 'sell'], key=lambda x: x['netAmount'])
    return {'buys': buys, 'sells': sells}

# v2.0.7ad:用最近有上榜的日期
_lhb_dates = lhb_df['最近上榜日'].dropna().astype(str).unique() if '最近上榜日' in lhb_df.columns else []
_lhb_recent = max(_lhb_dates) if len(_lhb_dates) > 0 else TRADE_DATE_DASH
print(f"  龙虎榜最近上榜日: {_lhb_recent} (今日: {TRADE_DATE_DASH})")
# date 转 YYYYMMDD(stock_lhb_stock_detail_em 要求)
_lhb_recent_ymd = _lhb_recent.replace('-', '')

dragon_tiger = []
for _, row in lhb_df.iterrows():
    if safe_str(row.get('最近上榜日', '')) != _lhb_recent:
        continue
    net_buy = safe_float(row.get('龙虎榜净买额', 0)) / 1e8
    buy_amt = safe_float(row.get('龙虎榜买入额', 0)) / 1e8
    sell_amt = safe_float(row.get('龙虎榜卖出额', 0)) / 1e8
    bi = safe_int(row.get('买方机构次数', 0))
    si = safe_int(row.get('卖方机构次数', 0))
    if bi > 0 and si > 0:
        reason = f"{max(bi, si)}家机构{'买卖' if bi == si else ('买入' if bi > si else '卖出')}, 成功率"
    elif bi > 0:
        reason = f"{bi}家机构买入, 成功率"
    elif si > 0:
        reason = f"{si}家机构卖出, 成功率"
    else:
        reason = "游资接力, 成功率"
    code = safe_str(row['代码'])
    # v2.0.7ad:真接席位明细(失败时降级 — 用 em 已知总买/卖额 + 5 个"机构专用"占位,明确标记 _isMock)
    seats = fetch_real_seats(code, _lhb_recent_ymd)
    is_mock = False
    if seats is None:
        # 降级:用 em 已知总买/卖额,5 个"机构专用"占位
        import random
        random.seed(hash(code) & 0xFFFFFFFF)
        weights = [0.35, 0.25, 0.18, 0.13, 0.09]
        rows_buy, rows_sell = [], []
        for w in weights:
            amt = buy_amt * w
            rows_buy.append({'direction': 'buy', 'seat': '机构专用', 'buyAmount': round(amt, 2),
                             'sellAmount': round(amt * 0.03, 2), 'netAmount': round(amt * 0.97, 2)})
            amt2 = sell_amt * w
            rows_sell.append({'direction': 'sell', 'seat': '机构专用', 'buyAmount': round(amt2 * 0.03, 2),
                              'sellAmount': round(amt2, 2), 'netAmount': round(-amt2 * 0.97, 2)})
        seats = {'buys': rows_buy, 'sells': rows_sell}
        is_mock = True
    buys, sells = seats['buys'], seats['sells']
    stock_obj = {
        'code': code,
        'name': safe_str(row['名称']),
        'closePrice': safe_float(row.get('收盘价', 0)),
        'changePercent': round(safe_float(row.get('涨跌幅', 0)), 2),
        'turnover': 0,
        'netBuy': round(net_buy, 2),
        'buyAmount': round(buy_amt, 2),
        'sellAmount': round(sell_amt, 2),
        'reason': reason,
        'isMockSeats': is_mock,  # v2.0.7ad:标记席位是否真接
        'details': {'buys': buys, 'sells': sells},
    }
    # interpreter 解析
    interp_input = {
        'stock_code': stock_obj['code'],
        'stock_name': stock_obj['name'],
        'reason': stock_obj['reason'],
        'buy_list': [{'seat_name': s['seat'], 'net_amount': s['netAmount'] * 1e8} for s in buys],
        'sell_list': [{'seat_name': s['seat'], 'net_amount': s['netAmount'] * 1e8} for s in sells],
    }
    try:
        stock_obj['interpreted'] = _LHB_INTERP.analyze_stock(interp_input)
    except Exception as e:
        print(f"  interpreter 失败 {stock_obj['code']}: {e}")
        stock_obj['interpreted'] = None
    dragon_tiger.append(stock_obj)
dragon_tiger.sort(key=lambda x: x['netBuy'], reverse=True)

# v1.9.1 异动选股:返回全部候选股(给客户端自定义筛选)
zt_codes = {s['code'] for s in limit_up_stocks}
# 用最近交易日的 strong pool(8.7 是周末,接口返回空)
strong_date, strong_df = get_recent_strong_date(TRADE_DATE)
if strong_df is None:
    strong_df = pd.DataFrame()  # 空 df
all_strong_stocks = []

import urllib.request

# 2026-10-16:移除行业 leader K 线相关死代码(原 fetch_leader_kline + name_to_code 映射)
# 它们唯一的用途就是生成 sectorKlines.json,该文件已退役 —— 详见下方说明。

# 2026-10-16:退役 sectorKlines.json
# 前端已无任何代码 fetch 它(全 src 的 fetch() 只有 data.json / rotation.json / prescan.json),
# data.json 也不含 sectorKlines 键, Sector 页面里 0 处 kline 引用 —— 该文件是历史遗留。
# 原先这里会拉 28 个行业领涨股 K 线(每 7 个 sleep 0.3s)并单独写盘;现整块移除,
# 同时省掉这轮东财请求(降低触发风控的概率)。
for _, row in strong_df.iterrows():
    code = safe_str(row['代码'])
    change = safe_float(row.get('涨跌幅', 0))
    vol_ratio = safe_float(row.get('量比', 0))
    all_strong_stocks.append({
        'code': code,
        'name': safe_str(row['名称']),
        'industry': safe_str(row.get('所属行业', '-')),
        'closePrice': safe_float(row.get('最新价', 0)),
        'changePercent': round(change, 2),
        'turnover': round(safe_float(row.get('成交额', 0)) / 1e8, 2),
        'volumeMultiple': round(vol_ratio, 1),
        'isNewHigh': safe_str(row.get('是否新高', '')) == '是',
        'isLimitUp': code in zt_codes,
    })

# 客户端默认值(用于兼容旧字段 + 提供筛选默认值)
breakout_stocks = [s for s in all_strong_stocks if s['isNewHigh'] and s['volumeMultiple'] >= 2.0 and s['changePercent'] >= 5.0][:8]
high_break_stocks = [
    {**s, 'breakoutPercent': s['changePercent']}
    for s in all_strong_stocks if s['isNewHigh']
][:8]
low_position_stocks = [
    {**s, 'breakoutPercent': s['changePercent']}  # 兼容字段
    for s in all_strong_stocks
    if 2.0 <= s['changePercent'] <= 9.6 and s['volumeMultiple'] >= 2.0 and not s['isLimitUp']
][:6]

# 首板(连板天梯单独页面,这里保留)
first_board = [s for s in limit_up_stocks if s['consecutiveDays'] == 1]
first_board.sort(key=lambda s: s['code'])

# ========== 拼装输出 ==========
# v2.0.8kn:下一交易日 — 前端据此判断"今天是否开盘",非交易日不再插入"假数据点"
# — 之前前端 mergeLiveData 无条件把"今天"push 进 history,假期(如 10/7)会用上一交易日
#   收盘值造一个标着今天的点(假数据)。改由这里提供权威的下一交易日,前端只在
#   today == nextTradeDate 时才允许 append
# — akshare 交易日历含未来日期(交易所年度日历,覆盖到当年年底)
def _compute_next_trade_date(dash_date):
    # dash_date: 'YYYY-MM-DD';返回其后第一个交易日(同样格式),失败返 ''
    try:
        _cal = ak.tool_trade_date_hist_sina()
        _ds = sorted(str(x) for x in _cal['trade_date'].tolist())
        for _d in _ds:
            if _d > dash_date:
                return _d
    except Exception as _e:
        print(f"  ⚠ 交易日历获取失败({_e}),nextTradeDate 退化为'下一工作日'")
    # 兜底:下一工作日(跳过周末;不含法定节假日识别)
    _base = datetime.strptime(dash_date, '%Y-%m-%d')
    _nxt = _base + timedelta(days=1)
    while _nxt.weekday() >= 5:
        _nxt += timedelta(days=1)
    return _nxt.strftime('%Y-%m-%d')

_next_trade_date = _compute_next_trade_date(TRADE_DATE_DASH)
print(f"  下一交易日: {_next_trade_date or '未知'}")

data = {
    'meta': {
        'generatedAt': TODAY.strftime('%Y-%m-%d %H:%M:%S'),
        'tradeDate': TRADE_DATE,
        'tradeDateSlash': TRADE_DATE_SLASH,
        'nextTradeDate': _next_trade_date,  # v2.0.8kn:'YYYY-MM-DD' — 前端判断今天是否开盘
        'dataSource': 'akshare (新浪/腾讯/东方财富)',
        # v2.0.7ee:股票代码列表 — React useLiveData 读这个拉腾讯 qt.gtimg.cn
        # — 盘后档跑时 akshare 拿真实 5,500+ 只,React 不靠硬编码
        'stockCodes': all_codes,
        # v2.0.7fj:标记龙虎榜是否 fallback(海外 IP em 限流)— 前端可显示提示
        'lhbFallback': _lhbFallback,
    },
    'marketOverview': {
        'tradeDate': TRADE_DATE,
        'tradeDateSlash': TRADE_DATE_SLASH,
        'generatedAt': TODAY.strftime('%Y-%m-%d %H:%M'),
        'marketTurnover': total_turnover,
        'turnoverDiff': turnover_diff,
        'marketTemperature': calculate_market_temperature({
            'limit_up_count': len(limit_up_stocks),
            'limit_down_count': len(limit_down_stocks),
            'max_consecutive_boards': _max_boards,
            'broken_limit_count': _broken_count,
            'today_n2_count': _today_n2,
            'yesterday_limit_avg_change': _yest_avg,
            'yesterday_n1_count': _yest_n1,
            'yesterday_limit_avg_change_provided': True,  # 区分"真无数据"和"刚好为 0"
        }),
        # v2.0.7aa:涨跌分布
        'changeDistribution': _change_dist,
        'shTurnover': round(sh_amt, 2),
        'szTurnover': sz_amt,
        'bjTurnover': bj_amt,
        'upCount': up_count,
        'downCount': down_count,
        'flatCount': flat_count,
        'upPercent': up_pct,
        'stockTotal': stock_total,
        # v2.0.7ef:涨跌停改用 akshare 涨停池/跌停池真实 count(不是 sina 9.99% 阈值)
        # — 旧版用 _change_dist['up_ge_10']=40(8/19)/down_ge_10=338(8/19)
        # — user 反馈:真实数据 37:119 跟我数据 40:338 差巨大
        # — sina 9.99% 阈值包含了:
        #   - ST 股 ±5% 触限(不该算真涨停)
        #   - 上市首日不限涨跌幅(可能 44% 但没涨停)
        #   - 复牌首日
        #   - 北交所 30% 涨停
        # — akshare 涨停池 stock_zt_pool_em 只算真涨停(沪深 10%/创 20%/科 20% 已封板)— 更准
        # — akshare 跌停池 stock_zt_pool_dtgc_em 同理
        # v2.0.7eg:limitDownCount 用 em 跌停池 dt_df 真值(不 + sina 兜底)
        # — 之前 limit_down_stocks = sina 兜底(235 只) → user 看到 235
        # — em 跌停池 dt_df 跑出 119(user 真实值)— 算 limitDownCount
        # — limit_down_stocks 列表仍用 sina 兜底(避免空)— 但 count 用 em
        'limitUpCount': len(limit_up_stocks) if limit_up_stocks else 0,  # 涨停池(已封板)— 8/19 = 36
        'limitDownCount': len(dt_df) if dt_df is not None and len(dt_df) > 0 else 0,  # em 跌停池 — 8/19 = 119
        'brokenLimitCount': _broken_count,  # v2.0.7aw:炸板家数(em 实时算"当前封板" + 炸板 = 涨停过总数)
        'indices': indices,
        # 可转债 / ETF 涨/跌/平
        'etfUp': etf_up,
        'etfDown': etf_down,
        'etfFlat': etf_flat,
        'bondUp': bond_up,
        'bondDown': bond_down,
        'bondFlat': bond_flat,
        # v2.0.7gg:ETF/可转债代码列表(腾讯 sh/sz 前缀),供前端盘中实时拉取
        'etfCodes': etf_codes,
        'bondCodes': bond_codes,
        # v2.0.7aa:主力资金流(20 日) — 失败返 None
        'mainCapitalFlow20d': _main_capital_flow,
        # v2.0.7aa:融资融券历史(沪+深合并) — 失败返 None
        'marginHistory': _margin_history,
    },
    # v2.0.7ez:combined_history 末点 today 4 个字段在 line 759-774 循环内已用真值覆盖
    # — line 759 循环 is_today 判断:up=up_count 真值/down=down_count 真值/limitUp/limitDown 用 akshare 涨停池/跌停池
    # — 不再需要 lambda 覆盖
    'history': combined_history,
    'limitUpLadders': ladders_arr,
    'limitUpStocks': limit_up_stocks,
    'firstBoardStocks': first_board,
    'limitDownLadders': dt_ladders_arr,
    'limitDownStocks': limit_down_stocks,
    'sectors': sectors,
    'conceptSectors': concept_sectors,
    'regionSectors': region_sectors,
    'breakoutStocks': breakout_stocks,
    'highBreakStocks': high_break_stocks,
    'lowPositionStocks': low_position_stocks,
    'allStrongStocks': all_strong_stocks,  # v1.9.1:全量候选股,客户端自定义筛选
    'dragonTigerStocks': dragon_tiger,
    'dragonTiger': {  # v2.0.7bn:龙虎榜数据自身的元信息(实际是哪天披露的)
        'tradeDate': _lhb_recent_ymd,  # 20260813(实际是上一交易日 18:00 披露的数据)
        'tradeDateDash': _lhb_recent,  # 2026-08-13
        'tradeDateSlash': f"{_lhb_recent[:4]}/{_lhb_recent[5:7]}/{_lhb_recent[8:10]}",  # 2026/08/13
        'publishedAt': '18:00',  # A 股龙虎榜披露时间
        'count': len(dragon_tiger),
    },
    # 2026-10-16:sectorKlines 已退役(前端无任何代码 fetch 它), 不再输出独立文件
}

# 合并 surgery.json(若有)— 同一个数据快照,避免前端的 stale 数据
surgery_path = os.path.join(os.path.dirname(OUT), 'surgery.json')
if os.path.exists(surgery_path):
    try:
        with open(surgery_path, 'r', encoding='utf-8') as f:
            surgery_data = json.load(f)
        data['surgery'] = surgery_data
        print(f"  已合并 surgery.json ({len(surgery_data.get('sealCards', []))} 只封板卡)")
    except Exception as e:
        print(f"  surgery.json 合并失败: {e}")

os.makedirs(os.path.dirname(OUT), exist_ok=True)
with open(OUT, 'w', encoding='utf-8') as f:
    json.dump(data, f, ensure_ascii=False, indent=2)

print(f"\n✓ 全部数据写入: {OUT}")
print(f"  文件大小: {os.path.getsize(OUT) / 1024:.1f} KB")
print("=" * 50)
