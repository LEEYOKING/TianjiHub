#!/usr/bin/env python3
"""生成「本月个股涨/跌幅榜」归档 public/monthly/{YYYY-MM}.json

为什么单独做：
  · 板块月榜直接从 rotation.json（130 天日线）算；
  · 个股没有对应的历史归档，calendar/*.json 只存每天的 TOP 名单，
    不含全市场逐日收盘，无法算区间累计。

做法：
  逐只个股拉新浪日线，覆盖「本月前的最后一个交易日 → 本月末」，
  按每日涨跌幅复利算区间累计；日均 = 几何均值；上涨天数 = 日涨幅 > 0 的天数。
  成交额 = 收盘价 × 成交量（新浪 volume 统一是「股」，无需按板块换算）。
  注意：新浪日线为**不复权**，含送转的个股区间涨幅会与前复权口径（同花顺/东财）有差异。

月末定格：文件按月命名，进入下个月后自然不再更新，等于自动冻结。

用法：
  python3 scripts/fetch_monthly_stocks.py 2026-11
"""
import concurrent.futures as cf
import calendar
import datetime
import json
import os
import ssl
import sys
import time
import urllib.request

UA = {'User-Agent': 'Mozilla/5.0'}
_SSL = ssl._create_unverified_context()
MIN_AVG_AMT = 2.0   # 日均成交额门槛 2 亿
TOP_N = 30


def http_get(url, referer='https://finance.sina.com.cn/', timeout=15):
    req = urllib.request.Request(url, headers={**UA, 'Referer': referer})
    return urllib.request.urlopen(req, timeout=timeout, context=_SSL).read()


def sina_stock_codes():
    codes = []
    for p in range(1, 80):
        url = (
            'https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/'
            f'Market_Center.getHQNodeData?num=100&page={p}&sort=symbol&asc=1&node=hs_a&_={int(time.time() * 1000)}'
        )
        try:
            rows = json.loads(http_get(url).decode('utf-8', 'ignore'))
        except Exception:
            break
        if not isinstance(rows, list) or not rows:
            break
        for r in rows:
            codes.append((r['symbol'], r.get('name') or ''))
        if len(rows) < 100:
            break
        time.sleep(0.05)
    return codes


def sina_daily(sym, n=40):
    """新浪日线：volume 统一是「股」（沪深主板/创业板/科创板一致），成交额 = 收盘 × volume。"""
    url = (
        'https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/'
        f'CN_MarketData.getKLineData?symbol={sym}&scale=240&ma=no&datalen={n}'
    )
    try:
        rows = json.loads(http_get(url).decode('utf-8', 'ignore'))
        out = []
        for r in rows:
            try:
                out.append((str(r['day']), float(r['close']), float(r['volume'])))
            except (KeyError, TypeError, ValueError):
                pass
        return out
    except Exception:
        return []


def main():
    month = sys.argv[1] if len(sys.argv) > 1 else datetime.date.today().strftime('%Y-%m')
    y, m = int(month[:4]), int(month[5:7])
    start = f'{month}-01'
    end = f'{month}-{calendar.monthrange(y, m)[1]:02d}'
    print(f'统计区间 {start} ~ {end}')

    pairs = sina_stock_codes()
    print(f'全市场 {len(pairs)} 只，开始拉日线…')
    t0 = time.time()
    rows = []

    def work(item):
        sym, name = item
        return sym, name, sina_daily(sym)

    with cf.ThreadPoolExecutor(max_workers=12) as ex:
        for i, (sym, name, kls) in enumerate(ex.map(work, pairs), 1):
            if i % 1000 == 0:
                print(f'  …{i}/{len(pairs)}')
            if not kls:
                continue
            idx = [k for k, (d, _c, _v) in enumerate(kls) if start <= d <= end]
            if not idx:
                continue
            base_i = idx[0] - 1
            if base_i < 0:
                continue
            nav = 1.0
            up_days = 0
            amt_sum = 0.0
            days = 0
            for j in idx:
                c = kls[j][1]
                prev = kls[j - 1][1]
                if prev <= 0:
                    continue
                pct = c / prev - 1
                nav *= 1 + pct
                days += 1
                if pct > 0:
                    up_days += 1
                amt_sum += c * kls[j][2]
            if days < 5:
                continue
            # 新浪 volume 统一为「股」，成交额 = 收盘价 × 成交量（无需再按板块换算单位）
            avg_amt = amt_sum / days / 1e8
            if avg_amt < MIN_AVG_AMT:
                continue
            cum = (nav - 1) * 100
            rows.append({
                'code': sym[2:],
                'name': name,
                'cumPct': round(cum, 2),
                'avgPct': round((nav ** (1 / days) - 1) * 100, 3),
                'upDays': up_days,
                'days': days,
                'avgAmt': round(avg_amt, 2),
            })

    print(f'有效样本 {len(rows)} 只，耗时 {time.time() - t0:.0f}s')
    if len(rows) < 1000:
        print('✗ 样本不足，拒绝写出')
        sys.exit(1)

    rows.sort(key=lambda r: r['cumPct'], reverse=True)
    up = rows[:TOP_N]
    down = sorted(rows, key=lambda r: r['cumPct'])[:TOP_N]

    out = {
        'meta': {
            'month': month,
            'days': max(r['days'] for r in rows),
            'generatedAt': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'minAvgAmt': MIN_AVG_AMT,
            'amountBasis': 'close×volume（估算）',
        },
        'up': up,
        'down': down,
    }
    os.makedirs('public/monthly', exist_ok=True)
    path = f'public/monthly/{month}.json'
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
    print(f'✓ {path}  涨幅榜首 {up[0]["name"]} {up[0]["cumPct"]}%，跌幅榜首 {down[0]["name"]} {down[0]["cumPct"]}%')


if __name__ == '__main__':
    main()
