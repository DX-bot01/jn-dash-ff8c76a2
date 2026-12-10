# -*- coding: utf-8 -*-
"""
月度收官完成度报告生成器
=============================
用途：月末用总部「客单分析报表」测算当月双任务（基础/冲刺）完成度，
     并输出可直接汇报的 HTML 报告。

用法：
    python monthly_close_report.py                        # 自动找 Downloads 里最新的客单分析报表
    python monthly_close_report.py <csv路径>              # 指定数据文件
    python monthly_close_report.py <csv路径> 2026 9       # 指定年月

⚠️ 换月时需更新 MONTH_TASKS（任务额）与本文件顶部常量。
"""
import csv, io, json, re, sys, os, glob, datetime as dt
from collections import defaultdict

# ══════════ 配置（换月需更新）══════════
TARGETS_JSON = r'D:/zkn/济南/任务配置/targets.json'
DOWNLOAD_DIR = r'C:/Users/L/Downloads'
OUT_DIR = os.path.dirname(os.path.abspath(__file__)) + '/..'

# 各月任务额：{年月: (基础任务, 冲刺任务)}
MONTH_TASKS = {
    (2026, 9): (4908969.48, 5262667.69),
    # (2026, 10): (xxx, xxx),   ← 换月时补
}

# 不计任务目标的门店（销售计入大盘）
NO_TASK_STORES = {
    '济南阳光佳园店',
}


def canon(n):
    n = (n or '').strip()
    for s in ('（一）', '(一)', '（停用）', '(停用)', '（新）'):
        n = n.replace(s, '')
    return n


def pdate(v):
    v = (v or '').strip().replace('-', '/')
    try:
        return dt.datetime.strptime(v, '%Y/%m/%d').date()
    except Exception:
        return None


def num(v):
    try:
        return float(v or 0)
    except Exception:
        return 0.0


def find_latest():
    pats = [os.path.join(DOWNLOAD_DIR, '*客单分析报表*.csv'),
            r'D:/zkn/济南/数据/本月_客单分析报表.csv']
    files = []
    for p in pats:
        files += glob.glob(p)
    files = [f for f in files if os.path.getsize(f) > 1000]
    if not files:
        raise SystemExit('未找到客单分析报表 CSV')
    return max(files, key=os.path.getmtime)


def load(path, year=None, month=None):
    lines = io.open(path, encoding='utf-8-sig', errors='replace').read().split('\n')
    hi = next((i for i, l in enumerate(lines[:6])
               if ('门店名称' in l or '门店编号' in l) and ',' in l), 0)
    rows = list(csv.DictReader(lines[hi:]))
    # 识别年月
    ds = [pdate(r.get('时间') or r.get('日期')) for r in rows]
    ds = [d for d in ds if d]
    if not ds:
        raise SystemExit('数据中没有可解析的日期')
    if year and month:
        y, m = year, month
    else:
        cnt = defaultdict(int)
        for d in ds:
            cnt[(d.year, d.month)] += 1
        y, m = max(cnt, key=lambda k: cnt[k])   # 取记录数最多的月份
    return rows, y, m


def build(path, y, m):
    t = json.load(io.open(TARGETS_JSON, encoding='utf-8'))
    AREA, TGT = {}, {}
    for k, v in t['stores'].items():
        ck = canon(k)
        a = v.get('area') or ''
        tg = v.get('target', 0) or 0
        AREA[ck] = a
        TGT[ck] = tg
        if ck.endswith('店'):
            AREA.setdefault(ck[:-1], a)
            TGT.setdefault(ck[:-1], tg)

    rows, yy, mm = load(path, y, m)
    lo = dt.date(yy, mm, 1)
    hi_ = dt.date(yy, mm + 1, 1) - dt.timedelta(days=1) if mm < 12 else dt.date(yy, 12, 31)

    ST = defaultdict(lambda: {'s': 0.0, 'o': 0.0, 'days': set()})
    for r in rows:
        d = pdate(r.get('时间') or r.get('日期'))
        if not d or not (lo <= d <= hi_):
            continue
        v = ST[canon(r.get('门店名称'))]
        v['s'] += num(r.get('实收金额'))
        v['o'] += num(r.get('订单数'))
        v['days'].add(d)

    out = []
    for k, v in ST.items():
        out.append(dict(name=k, area=AREA.get(k, '—'), sales=v['s'],
                        orders=v['o'], days=len(v['days']),
                        target=TGT.get(k, 0), is_new=k in NO_TASK_STORES))
    out.sort(key=lambda x: -x['sales'])
    return out, yy, mm


def render(rows, y, m, data_path):
    base, sprint = MONTH_TASKS.get((y, m), (0, 0))
    if not base:
        raise SystemExit(f'未配置 {y}年{m}月 的任务额，请在 MONTH_TASKS 中补充')
    TOT = sum(r['sales'] for r in rows)
    TOT_OLD = sum(r['sales'] for r in rows if not r['is_new'])
    TOT_NEW = TOT - TOT_OLD
    fi = lambda v: f'{v:,.0f}'
    f2 = lambda v: f'{v:,.2f}'

    def st(p):
        return ('good', '达标') if p >= 100 else (('warn', '接近') if p >= 85 else ('bad', '未达'))

    def trow(label, amt, task):
        p = amt / task * 100
        c, tx = st(p)
        return (f'<tr><td><b>{label}</b></td><td class="num dim">¥{f2(task)}</td>'
                f'<td class="num blue">¥{f2(amt)}</td>'
                f'<td class="num {c}"><b>{p:.2f}%</b></td>'
                f'<td class="num {"up" if amt>=task else "down"}">{amt-task:+,.2f}</td>'
                f'<td class="num {c}">{tx}</td></tr>')

    A_ROWS = (trow('🎯 基础任务', TOT, base) + trow('🚀 冲刺任务', TOT, sprint))
    B_ROWS = (trow('🎯 基础任务', TOT_OLD, base) + trow('🚀 冲刺任务', TOT_OLD, sprint))

    area_rows = ''
    for a in ['一区', '二区', '三区', '四区', '新增门店']:
        rs = [r for r in rows if r['area'] == a]
        if not rs:
            continue
        s = sum(r['sales'] for r in rs)
        tg = sum(r['target'] for r in rs)
        p = s / tg * 100 if tg else 0
        c, tx = st(p)
        ach = sum(1 for r in rs if r['target'] > 0 and r['sales'] >= r['target'])
        nr = sum(1 for r in rs if r['target'] > 0)
        if a == '新增门店':
            area_rows += (f'<tr class="new"><td><b>新增门店</b> <span class="newtag">未下任务</span></td>'
                          f'<td class="num">{len(rs)}</td><td class="num">¥{fi(s)}</td>'
                          f'<td class="num dim">¥0</td><td class="num dim">—</td><td class="num dim">—</td></tr>')
        else:
            area_rows += (f'<tr><td><b>{a}</b></td><td class="num">{len(rs)}</td>'
                          f'<td class="num blue">¥{fi(s)}</td><td class="num dim">¥{fi(tg)}</td>'
                          f'<td class="num {c}"><b>{p:.2f}%</b></td>'
                          f'<td class="num">{ach}/{nr}</td></tr>')

    rated = sorted([r for r in rows if r['target'] > 0],
                   key=lambda x: -(x['sales'] / x['target']))
    srows = ''
    for i, r in enumerate(rated):
        p = r['sales'] / r['target'] * 100
        c, tx = st(p)
        rk = {0: '🥇', 1: '🥈', 2: '🥉'}.get(i, str(i + 1))
        cl = 'big-up' if p >= 110 else ('big-down' if p < 85 else '')
        srows += (f'<tr class="{cl}"><td class="num"><b>{rk}</b></td>'
                  f'<td>{r["name"].replace("济南","").replace("店","")}</td>'
                  f'<td class="dim">{r["area"]}</td>'
                  f'<td class="num blue">¥{fi(r["sales"])}</td>'
                  f'<td class="num dim">¥{fi(r["target"])}</td>'
                  f'<td class="num {c}"><b>{p:.2f}%</b></td>'
                  f'<td class="num {"up" if r["sales"]>=r["target"] else "down"}">{r["sales"]-r["target"]:+,.0f}</td>'
                  f'<td class="num {c}">{tx}</td></tr>')
    ach = sum(1 for r in rated if r['sales'] >= r['target'])
    a85 = sum(1 for r in rated if r['sales'] / r['target'] >= 0.85)
    near = sorted([r for r in rated if 0.95 <= r['sales'] / r['target'] < 1],
                  key=lambda x: -(x['sales'] / x['target']))
    near_txt = '、'.join(
        f'{r["name"].replace("济南","").replace("店","")} {r["sales"]/r["target"]*100:.2f}%（缺 ¥{r["target"]-r["sales"]:,.0f}）'
        for r in near) or '无'
    bot = sorted([r for r in rated if r['sales'] / r['target'] < 0.85],
                 key=lambda x: x['sales'] / x['target'])
    bot_txt = '、'.join(
        f'{r["name"].replace("济南","").replace("店","")}（{r["sales"]/r["target"]*100:.1f}%，缺 ¥{r["target"]-r["sales"]:,.0f}）'
        for r in bot) or '无'

    return dict(TOT=TOT, TOT_OLD=TOT_OLD, TOT_NEW=TOT_NEW, base=base, sprint=sprint,
                A_ROWS=A_ROWS, B_ROWS=B_ROWS, area_rows=area_rows, srows=srows,
                ach=ach, a85=a85, rated=rated, near_txt=near_txt, bot_txt=bot_txt,
                fi=fi, f2=f2)


if __name__ == '__main__':
    args = sys.argv[1:]
    path = args[0] if args and not args[0].isdigit() else find_latest()
    y = int(args[1]) if len(args) > 2 else None
    m = int(args[2]) if len(args) > 2 else None
    rows, yy, mm = build(path, y, m)
    D = render(rows, yy, mm, path)
    print(f'数据源: {os.path.basename(path)}')
    print(f'周期: {yy}-{mm:02d}  门店 {len(rows)} 家  全月实收 ¥{D["TOT"]:,.2f}')
    print(f'  基础任务 ¥{D["base"]:,.2f} → {D["TOT"]/D["base"]*100:.2f}%')
    print(f'  冲刺任务 ¥{D["sprint"]:,.2f} → {D["TOT"]/D["sprint"]*100:.2f}%')
    print(f'  门店达标 {D["ach"]}/{len(D["rated"])}；≥85% 共 {D["a85"]}/{len(D["rated"])}')
    print('（HTML 渲染函数 render() 已就绪，由调用方组装页面）')
