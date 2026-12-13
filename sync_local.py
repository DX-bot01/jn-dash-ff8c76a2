# -*- coding: utf-8 -*-
"""
济南看板 → 本地数据同步
在电脑开机（或手动）时，把 GitHub Pages 上已更新的看板数据拉一份到本地。

数据源（公开，无需 token）：
  https://dx-bot01.github.io/jn-dash-ff8c76a2/data/daily.json    当日逐店
  https://dx-bot01.github.io/jn-dash-ff8c76a2/data/monthly.json  当月累计逐店
  https://dx-bot01.github.io/jn-dash-ff8c76a2/data/weekly.json   近 7 日逐店

落地目录：D:/zkn/济南/数据/看板同步/
  快照存档/<数据日期>/      原始 JSON 三份，长期留存
  月度汇总.csv              逐月：实收/订单/客单/门店/任务/完成度（覆盖写）
  门店月累计.csv            当月逐店：实收/订单/客单/任务/完成度（覆盖写）
  门店日销台账.csv          逐日逐店（追加去重，漏天可用 7 日汇总补区间记录）
  数据状态.txt              最新数据日期、落后天数、门店数
  同步日志.txt              每次运行记录
"""
import json, csv, os, sys, time, datetime, urllib.request, urllib.error

BASE = 'https://dx-bot01.github.io/jn-dash-ff8c76a2/data/'
OUT = r'D:/zkn/济南/数据/看板同步'
SNAP = os.path.join(OUT, '快照存档')
LOG = os.path.join(OUT, '同步日志.txt')

os.makedirs(SNAP, exist_ok=True)


def log(msg):
    line = f'[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}'
    print(line)
    with open(LOG, 'a', encoding='utf-8') as f:
        f.write(line + '\n')


def fetch(name, tries=3):
    url = BASE + name
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'jinan-local-sync/1.0'})
            with urllib.request.urlopen(req, timeout=40) as r:
                data = r.read()
            return json.loads(data.decode('utf-8'))
        except Exception as e:
            last = e
            wait = 5 * (3 ** i)
            log(f'  {name} 第 {i + 1} 次失败：{e}；{wait}s 后重试')
            time.sleep(wait)
    raise last


def write_csv(path, header, rows, mode='w'):
    new = not os.path.exists(path)
    with open(path, mode, encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        if new or mode == 'w':
            w.writerow(header)
        w.writerows(rows)


def norm_date(s):
    s = str(s)
    digits = ''.join(ch for ch in s if ch.isdigit())
    if len(digits) >= 8:
        return f'{digits[:4]}-{digits[4:6]}-{digits[6:8]}'
    return s


# 初始月度基线（已核定的 2026 年 1-12 月，单位元；12 月为运行日之前的最新值，会被覆盖）
BASELINE = [
    ('2026-01', 762056.71, 33945, 6, 762056.71),
    ('2026-02', 1593219.91, 70031, 11, 1593219.91),
    ('2026-03', 2064009.23, 127007, 13, 2064009.23),
    ('2026-04', 2701765.01, 175562, 18, 2701765.01),
    ('2026-05', 3128793.31, 205232, 20, 3221300.43),
    ('2026-06', 3250176.06, 229239, 22, 3846373.13),
    ('2026-07', 4301809.05, None, 22, 6216252.45),
    ('2026-08', 4873029.52, 344465, 28, 4854237.68),
    ('2026-09', 5354124.21, 351799, 31, 4908969.48),
    ('2026-10', 4920505.47, 330683, 31, 5240769.00),
    ('2026-11', 4509704.74, 288524, 31, 5364240.00),
    ('2026-12', None, None, 32, 5248241.00),
]


def main():
    log('=== 开始同步 ===')
    daily = fetch('daily.json')
    monthly = fetch('monthly.json')
    weekly = fetch('weekly.json')

    d_date = norm_date(daily.get('date', ''))
    today = datetime.date.today()
    try:
        lag = (today - datetime.datetime.strptime(d_date, '%Y-%m-%d').date()).days
    except Exception:
        lag = -1

    # 1. 快照存档
    ddir = os.path.join(SNAP, d_date)
    os.makedirs(ddir, exist_ok=True)
    for nm, obj in (('daily', daily), ('monthly', monthly), ('weekly', weekly)):
        with open(os.path.join(ddir, f'{nm}.json'), 'w', encoding='utf-8') as f:
            json.dump(obj, f, ensure_ascii=False)

    # 2. 月度汇总
    mon_rows = {}
    for m, rev, orders, nstore, task in BASELINE:
        if rev:
            mon_rows[m] = [m, f'{rev:.2f}', orders if orders else '', nstore,
                           f'{rev / orders:.2f}' if orders else '',
                           f'{task:.2f}', f'{rev / task * 100:.2f}']
        else:
            mon_rows[m] = [m, '', '', nstore, '', f'{task:.2f}', '']
    cur_m = d_date[:7]
    cur_rev = float(monthly.get('total_sales') or 0)
    cur_ord = int(monthly.get('total_customers') or 0)
    cur_task = float(monthly.get('target_amount') or 0)
    cur_n = len(monthly.get('stores') or [])
    if cur_m in mon_rows or cur_rev:
        mon_rows[cur_m] = [cur_m, f'{cur_rev:.2f}', cur_ord, cur_n,
                           f'{cur_rev / cur_ord:.2f}' if cur_ord else '',
                           f'{cur_task:.2f}', f'{cur_rev / cur_task * 100:.2f}' if cur_task else '']
    rows = [mon_rows[k] for k in sorted(mon_rows)]
    write_csv(os.path.join(OUT, '月度汇总.csv'),
              ['月份', '实收(元)', '订单数', '在营门店', '客单价', '月任务(元)', '完成度(%)'], rows)

    # 3. 门店月累计
    srows = []
    for s in monthly.get('stores') or []:
        sales = float(s.get('sales') or 0)
        cust = int(s.get('customers') or 0)
        tgt = float(s.get('target') or 0)
        srows.append([s.get('name', ''), s.get('area', ''), f'{sales:.2f}', cust,
                      f'{sales / cust:.2f}' if cust else '',
                      f'{tgt:.2f}', f'{sales / tgt * 100:.2f}' if tgt else '',
                      s.get('status', '')])
    srows.sort(key=lambda r: -float(r[2]))
    write_csv(os.path.join(OUT, '门店月累计.csv'),
              ['门店', '区域', '当月实收(元)', '订单数', '客单价', '月任务(元)', '完成度(%)', '状态'],
              srows)

    # 4. 日销台账（追加去重）
    led = os.path.join(OUT, '门店日销台账.csv')
    seen = set()
    if os.path.exists(led):
        with open(led, encoding='utf-8-sig') as f:
            for row in csv.reader(f):
                if row and row[0] not in ('数据日期',) and len(row) > 1:
                    seen.add((row[0], row[1]))
    new_rows = []
    for s in daily.get('stores') or []:
        key = (d_date, s.get('name', ''))
        if key in seen:
            continue
        sales = float(s.get('sales') or 0)
        cust = int(s.get('customers') or 0)
        new_rows.append([d_date, s.get('name', ''), s.get('area', ''), f'{sales:.2f}', cust,
                         f'{sales / cust:.2f}' if cust else '', s.get('status', '')])
    if new_rows:
        write_csv(led, ['数据日期', '门店', '区域', '实收(元)', '订单数', '客单价', '状态'],
                  new_rows, mode='a')
    log(f'  日销台账新增 {len(new_rows)} 行（{d_date}）')

    # 5. 状态
    st = [
        f'最新数据日期：{d_date}',
        f'本地同步时间：{datetime.datetime.now():%Y-%m-%d %H:%M:%S}',
        f'落后今天：{lag} 天' if lag >= 0 else '落后今天：未知',
        f'当月实收：{cur_rev:,.2f} 元；当月任务：{cur_task:,.2f} 元；完成度：{cur_rev / cur_task * 100:.2f}%' if cur_task else '',
        f'在营门店（看板口径）：{cur_n} 家',
        f'当月订单：{cur_ord:,}；客单价：{cur_rev / cur_ord:.2f}' if cur_ord else '',
        f'近 7 日区间：{weekly.get("date", "")}',
    ]
    with open(os.path.join(OUT, '数据状态.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(x for x in st if x) + '\n')

    log(f'  完成。数据日期 {d_date}，落后 {lag} 天，当月实收 {cur_rev:,.2f}')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as e:
        log(f'!!! 同步失败：{e}')
        sys.exit(1)
