# -*- coding: utf-8 -*-
"""
济南 10 月 剩余任务达成测算 + 单品建议（截至 2026-10-20）
用法: python remain_forecast_sku.py
数据源: data/monthly.json + _sku_analysis.json（由商品销售 CSV 聚合出近7天/前13天）
产出:   ../2026年10月剩余任务达成测算与单品建议.html
"""
import json, csv, io, datetime as dt
from pathlib import Path
from collections import defaultdict

HERE = Path(__file__).resolve().parent
TGT, SPR = 5240769.00, 5397992.06
MONTH_DAYS = 31
CUTOFF = dt.date(2026, 10, 20)
WD = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
SPLIT_DAY = 13          # 10/1–13 为「前段」，10/14–20 为「近 7 天」

m = json.load(open(HERE / 'data' / 'monthly.json', encoding='utf-8'))


def build_sku():
    """从「商品销售分析」CSV 聚合 SKU 级：前段日均 vs 近 7 天日均（脚本自包含，不依赖中间文件）"""
    p = Path('D:/zkn/济南/数据/2026-10_商品销售分析.csv')
    b = p.read_bytes()
    t = None
    for e in ('utf-8-sig', 'gbk', 'utf-8'):
        try:
            t = b.decode(e)
            break
        except Exception:
            pass
    raw = t.split('\n')
    hi = next(i for i, l in enumerate(raw[:6]) if '商品名称' in l)
    rows = list(csv.DictReader(raw[hi:]))

    def num(s):
        try:
            return float(str(s).replace(',', '').strip() or 0)
        except Exception:
            return 0.0

    agg = defaultdict(lambda: {'a': [0, 0], 'b': [0, 0], 'g': 0.0, 'n': ''})
    for r in rows:
        d = (r.get('日期') or '').strip()
        try:
            day = int(d.split('/')[-1])
        except Exception:
            continue
        sku_id = (r.get('sku货号') or '').strip()
        if not sku_id:
            continue
        q = num(r.get('销售数量'))
        v = num(r.get('实收金额'))
        g = num(r.get('毛利金额'))
        e = agg[sku_id]
        e['n'] = r.get('商品名称', '').strip()
        if day <= SPLIT_DAY:
            e['a'][0] += q
            e['a'][1] += v
        else:
            e['b'][0] += q
            e['b'][1] += v
        e['g'] += g

    days_b = CUTOFF.day - SPLIT_DAY          # 7
    days_a = SPLIT_DAY                       # 13
    out = []
    for sku_id, e in agg.items():
        d7 = e['b'][1] / days_b
        d13 = e['a'][1] / days_a
        if d7 < 200 and d13 < 200:
            continue
        out.append(dict(
            sku=sku_id, name=e['n'],
            d7=d7, d13=d13,
            acc=(d7 / d13 - 1) * 100 if d13 > 0 else None,
            price=(e['b'][1] / e['b'][0]) if e['b'][0] else 0,
            gm=(e['g'] / (e['a'][1] + e['b'][1]) * 100) if (e['a'][1] + e['b'][1]) else 0,
        ))
    out.sort(key=lambda x: -x['d7'])
    return out


sku = build_sku()

cur = m['total_sales']
dr = m['daily_revenue']
labels, daily = dr['labels'], dr['cur']
elapsed = len(daily)
left_days = MONTH_DAYS - elapsed

by_wd = {w: [] for w in range(7)}
for i, lb in enumerate(labels):
    d = dt.date(2026, 10, int(lb.split('/')[-1]))
    by_wd[d.weekday()].append(daily[i])
wd_avg = {w: (sum(v) / len(v) if v else 0) for w, v in by_wd.items()}

rem_dates = [CUTOFF + dt.timedelta(days=i) for i in range(1, left_days + 1)]
rem_cnt = {w: 0 for w in range(7)}
for d in rem_dates:
    rem_cnt[d.weekday()] += 1

last7_daily = sum(daily[-7:]) / 7
prev13_daily = sum(daily[:13]) / 13
need_daily = (TGT - cur) / left_days
need_daily_s = (SPR - cur) / left_days
lift = (need_daily / last7_daily - 1) * 100

# ── 情景 ──
sc_week = sum(wd_avg[w] * rem_cnt[w] for w in range(7))          # A 星期结构
sc_7d = last7_daily * left_days                                   # B 近7天日均

# ── 单品测算 ──
def tot(names, key='d13'):
    return sum(x[key] for x in sku if any(n in x['name'] for n in names))

# A 缺货回补：纸蛋老 SKU 回到前 13 天水平（近 7 天已含部分到货，故只算差额）
PAPER_EGG = ['花恬亲肤无芯卷纸', '云冈云感亲护', '晋龙安心鲜鸡蛋']
paper_egg_back = sum(max(0, x['d13'] - x['d7']) for x in sku if any(n in x['name'] for n in PAPER_EGG))

# B 乳品抢救
DAIRY = ['特仑苏纯牛奶250', '金典纯牛奶', '小枕', '安慕希酸奶黄桃', '佳宝全脂', '沙漠有机']
dairy_back = sum(max(0, x['d13'] - x['d7']) for x in sku if any(n in x['name'] for n in DAIRY))

# C 加速品加码（近7天日均≥500 且 环比>+10%，再提 10%）
fast = [x for x in sku if x['acc'] is not None and x['acc'] > 10 and x['d7'] >= 500]
fast_daily = sum(x['d7'] for x in fast)
fast_gain = fast_daily * 0.10

# D 新品放量（前13天为0 或 无环比，近7天≥300）
newp = [x for x in sku if x['acc'] is None and x['d7'] >= 300]
new_daily = sum(x['d7'] for x in newp)
new_gain = new_daily * 0.30

PLAN = [
    ('A 缺货回补', '纸品/鸡蛋到货后回到缺货前水平（净增空间）', paper_egg_back),
    ('B 乳品抢救', '特仑苏/金典/安慕希/佳宝等回到前 13 天日均', dairy_back),
    ('C 加速品加码', f'{len(fast)} 个正在放量的单品再提 10%', fast_gain),
    ('D 新品放量', f'{len(newp)} 个新品（五常大米等）提 30%', new_gain),
]
plan_daily = sum(p[2] for p in PLAN)
plan_total = plan_daily * left_days

sc_sku = sc_7d + plan_total                                    # C 单品优化
gap_after = TGT - (cur + sc_sku)

# ── 分区 ──
dtk = m['daily_track']
areas = []
for a in dtk['areas']:
    if a['name'] not in ('一区', '二区', '三区', '四区'):
        continue
    nd = (a['month_target'] - a['cum']) / left_days
    now = a['cum'] / elapsed
    areas.append({**a, 'need_daily': nd, 'now_daily': now,
                  'lift': (nd / now - 1) * 100})
stores = sorted([s for s in dtk['stores'] if (s.get('month_target') or 0) > 0],
                key=lambda s: s['gap'])[:8]
total_gap = dtk['total']['gap']


def fm(x, d=0):
    return f'{x:,.{d}f}'


def pc(x, d=2):
    return f'{x:.{d}f}%'


def bar(p, color):
    return f'<div class="bar"><i style="width:{max(0,min(100,p)):.1f}%;background:{color}"></i></div>'


def plan_rows():
    out = []
    for name, desc, d in PLAN:
        out.append(f'''<tr>
      <td><b>{name}</b><div class="sub">{desc}</div></td>
      <td class="r up">+¥{fm(d)}</td>
      <td class="r"><b>+¥{fm(d*left_days)}</b></td>
      <td class="r dim">{d*left_days/(TGT-cur)*100:.1f}%</td>
    </tr>''')
    return '\n'.join(out)


def slow_rows():
    rows = [x for x in sku if x['acc'] is not None and x['acc'] < -20 and x['d13'] >= 400]
    rows.sort(key=lambda x: -(x['d13'] - x['d7']))
    out = []
    for x in rows[:10]:
        back = max(0, x['d13'] - x['d7'])
        out.append(f'''<tr>
      <td><b>{x['name'][:26]}</b></td>
      <td class="r dim">{fm(x['d13'])}</td>
      <td class="r">{fm(x['d7'])}</td>
      <td class="r down">{x['acc']:+.1f}%</td>
      <td class="r up">+{fm(back)}</td>
      <td class="r dim">¥{x['price']:.1f}</td>
    </tr>''')
    return '\n'.join(out)


def fast_rows():
    rows = sorted(fast, key=lambda x: -x['d7'])[:10]
    out = []
    for x in rows:
        out.append(f'''<tr>
      <td><b>{x['name'][:26]}</b></td>
      <td class="r">{fm(x['d7'])}</td>
      <td class="r up">{x['acc']:+.1f}%</td>
      <td class="r dim">¥{x['price']:.1f}</td>
      <td class="r {'up' if x['gm']>=12 else 'dim'}">{x['gm']:.1f}%</td>
      <td class="r up">+{fm(x['d7']*0.10)}</td>
    </tr>''')
    return '\n'.join(out)


def matrix_rows():
    """四象限：毛利 × 增速"""
    def pick(fn, n=6):
        r = [x for x in sku if x['d7'] >= 300]
        r = [x for x in r if fn(x)]
        r.sort(key=lambda x: -x['d7'])
        return r[:n]
    q1 = pick(lambda x: x['gm'] >= 12 and (x['acc'] or 0) > 0)          # 高毛利+正增
    q2 = pick(lambda x: x['gm'] >= 12 and (x['acc'] or 0) <= 0)         # 高毛利+持平/降
    q3 = pick(lambda x: x['gm'] < 12 and (x['acc'] or 0) > 0)           # 低毛利+正增
    q4 = pick(lambda x: x['gm'] < 0)                                    # 负毛利
    def lst(r):
        return '<br>'.join(f"{x['name'][:22]}<span class='dim'> · ¥{x['price']:.0f} · 毛{x['gm']:.0f}%</span>" for x in r) or '—'
    return [
        ('① 主推（高毛利+在涨）', 'q1', lst(q1), '端架+堆头，社群主推，优先给排面'),
        ('② 保供（高毛利+平/跌）', 'q2', lst(q2), '先查缺货与陈列，恢复后自然回来'),
        ('③ 引流（低毛利+在涨）', 'q3', lst(q3), '控量不控价，用来到店，别当销售主力'),
        ('④ 处置（负毛利）', 'q4', lst(q4), '调价或换品，亏钱卖必须有引流理由'),
    ]


def matrix_html():
    out = []
    for title, cls, body, act in matrix_rows():
        out.append(f'''<div class="quad {cls}">
      <div class="qh">{title}</div>
      <div class="qb">{body}</div>
      <div class="qa">→ {act}</div>
    </div>''')
    return '\n'.join(out)


html = f'''<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>济南区域 2026年10月 剩余任务达成测算与单品建议</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:#05080f;color:#dbe4f0;font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;
  font-size:14px;line-height:1.65;padding:32px 20px 60px;background-image:
  radial-gradient(circle at 12% 0%,rgba(34,211,238,.10),transparent 45%),
  radial-gradient(circle at 88% 6%,rgba(167,139,250,.08),transparent 42%);}}
.wrap{{max-width:1180px;margin:0 auto}}
h1{{font-size:26px;font-weight:700;margin-bottom:6px}} h1 em{{font-style:normal;color:#22d3ee}}
.meta{{color:#7c8aa3;font-size:12.5px;margin-bottom:26px}}
h2{{font-size:17px;font-weight:700;margin:34px 0 14px;padding-left:12px;border-left:3px solid #22d3ee}}
h2 span{{font-size:12px;font-weight:400;color:#7c8aa3;margin-left:8px}}
.card{{background:rgba(15,23,42,.62);border:1px solid rgba(148,163,184,.14);border-radius:14px;padding:18px 20px;margin-bottom:16px}}
.verdict{{border-left:4px solid #fb7185;background:linear-gradient(90deg,rgba(251,113,133,.10),rgba(15,23,42,.62))}}
.verdict .big{{font-size:21px;font-weight:700;margin:6px 0 10px;line-height:1.5}}
.grid4{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}}
@media(max-width:860px){{.grid4{{grid-template-columns:repeat(2,1fr)}}}}
.kpi{{background:rgba(15,23,42,.62);border:1px solid rgba(148,163,184,.14);border-radius:12px;padding:14px 16px}}
.kpi .k{{font-size:11.5px;color:#7c8aa3;margin-bottom:6px}}
.kpi .v{{font-size:19px;font-weight:700;font-variant-numeric:tabular-nums}}
.kpi .s{{font-size:11.5px;color:#7c8aa3;margin-top:4px}}
table{{width:100%;border-collapse:collapse}}
th{{font-size:11.5px;color:#7c8aa3;font-weight:500;text-align:left;padding:9px 10px;border-bottom:1px solid rgba(148,163,184,.28);white-space:nowrap}}
td{{font-size:13px;padding:9px 10px;border-bottom:1px solid rgba(148,163,184,.10);vertical-align:top}}
.r{{text-align:right;font-variant-numeric:tabular-nums}}
.dim{{color:#7c8aa3}}.sub{{font-size:11px;color:#7c8aa3;line-height:1.5;margin-top:2px}}
.up{{color:#fb7185}}.down{{color:#34d399}}
.tag{{display:inline-block;padding:2px 9px;border-radius:20px;font-size:12px;font-weight:700}}
.tag.ok{{background:rgba(52,211,153,.14);color:#34d399}}
.tag.warn{{background:rgba(251,191,36,.15);color:#fbbf24}}
.tag.bad{{background:rgba(251,113,133,.15);color:#fb7185}}
.bar{{position:relative;height:9px;border-radius:5px;background:rgba(148,163,184,.14);margin-top:5px}}
.bar i{{position:absolute;left:0;top:0;bottom:0;border-radius:5px}}
.quad{{border:1px solid rgba(148,163,184,.16);border-radius:12px;padding:14px 16px;background:rgba(15,23,42,.5)}}
.quad .qh{{font-size:13.5px;font-weight:700;margin-bottom:8px}}
.quad.q1{{border-color:rgba(52,211,153,.4)}} .quad.q1 .qh{{color:#34d399}}
.quad.q2{{border-color:rgba(96,165,250,.35)}} .quad.q2 .qh{{color:#60a5fa}}
.quad.q3{{border-color:rgba(251,191,36,.35)}} .quad.q3 .qh{{color:#fbbf24}}
.quad.q4{{border-color:rgba(251,113,133,.4)}} .quad.q4 .qh{{color:#fb7185}}
.quad .qb{{font-size:12px;line-height:1.9}}
.quad .qa{{font-size:11.5px;color:#7c8aa3;margin-top:9px;padding-top:8px;border-top:1px dashed rgba(148,163,184,.2)}}
.grid2{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}
@media(max-width:860px){{.grid2{{grid-template-columns:1fr}}}}
ul{{margin:8px 0 0 18px}} li{{margin-bottom:7px;font-size:13px}}
.hl{{color:#22d3ee;font-weight:700}}
.note{{font-size:11.5px;color:#7c8aa3;margin-top:10px;line-height:1.65}}
.ft{{margin-top:36px;padding-top:14px;border-top:1px solid rgba(148,163,184,.14);font-size:11.5px;color:#64748b;line-height:1.7}}
@media print{{body{{background:#fff;color:#111;padding:0}}h1,h2,.hl{{color:#1F3864}}
  .card,.kpi,.quad{{background:#f8fafc;border-color:#cbd5e1}}th,td{{border-color:#cbd5e1}}
  .tag{{border:1px solid #94a3b8}}.verdict{{background:#fff5f5}}}}
</style></head><body><div class="wrap">

<h1>济南区域 · 10月 <em>剩余任务达成测算 & 单品建议</em></h1>
<div class="meta">数据截至 <b>2026-10-20</b>（{elapsed} 天 / 全月 {MONTH_DAYS} 天）　·　剩余 <b>{left_days}</b> 天（10/21–10/31）　·　31 家门店 · 实收流水口径</div>

<div class="card verdict">
  <div style="font-size:12px;color:#fb7185">核心结论</div>
  <div class="big">剩余 {left_days} 天日均要做到 <b>¥{fm(need_daily)}</b>（当前 ¥{fm(last7_daily)}，需 <b class="down">+{lift:.2f}%</b>）；<br>
  按自然节奏推算全月 <b>{pc((cur+sc_week)/TGT*100)}</b>，缺口 <b class="down">¥{fm(TGT-cur-sc_week)}</b>。</div>
  <div><b>单品精细化最多补 ¥{fm(plan_total)}（占缺口 {plan_total/(TGT-cur-sc_week)*100:.1f}%）</b>，
  补完之后仍差 <b class="down">¥{fm(gap_after)}</b> ——
  <b>靠推几个单品达标是不成立的，必须同时做门店级动作。</b></div>
  <div class="note">
    <span class="tag bad">基础任务：不可达</span>
    <span class="tag warn">冲刺任务：差距更大（日均需 ¥{fm(need_daily_s)}）</span><br>
    现实目标：<b>单品动作到位 = {pc((cur+sc_sku)/TGT*100)}</b>（¥{fm(cur+sc_sku)}）；
    再叠加门店级动作（堆头/社群/会员/时段）把日均多拉 ¥{fm(gap_after/left_days)}，有望到 <b>98%</b> 左右。
  </div>
</div>

<h2>一、剩余任务测算 <span>三种推法，同一结论</span></h2>
<div class="grid4">
  <div class="kpi"><div class="k">累计实收（1–20 日）</div><div class="v">¥{fm(cur)}</div><div class="s">20 天日均 ¥{fm(cur/elapsed)}</div></div>
  <div class="kpi"><div class="k">剩余需完成</div><div class="v">¥{fm(TGT-cur)}</div><div class="s">基础任务 ¥{fm(TGT)}</div></div>
  <div class="kpi"><div class="k">剩余日均需达</div><div class="v down">¥{fm(need_daily)}</div><div class="s">近 7 天实际 ¥{fm(last7_daily)}</div></div>
  <div class="kpi"><div class="k">需提升</div><div class="v down">+{lift:.2f}%</div><div class="s">冲刺需 ¥{fm(need_daily_s)}／天</div></div>
</div>

<div class="card" style="margin-top:12px">
<table>
  <thead><tr><th>推法</th><th class="r">剩余 {left_days} 天预计</th><th class="r">全月预计</th><th class="r">完成率</th><th class="r">缺口</th><th style="width:160px">进度</th></tr></thead>
  <tbody>
    <tr><td><b>A 星期结构外推</b><div class="sub">按 1–20 日各星期实际日均 × 剩余分布（周一1/周二1/周三2/周四2/周五2/周六2/周日1）</div></td>
      <td class="r">{fm(sc_week)}</td><td class="r"><b>{fm(cur+sc_week)}</b></td>
      <td class="r"><span class="tag bad">{pc((cur+sc_week)/TGT*100)}</span></td>
      <td class="r down">−¥{fm(TGT-cur-sc_week)}</td>
      <td>{bar((cur+sc_week)/TGT*100,'#0ea5e9')}</td></tr>
    <tr><td><b>B 近 7 天日均外推</b><div class="sub">¥{fm(last7_daily)}/天 × {left_days} 天</div></td>
      <td class="r">{fm(sc_7d)}</td><td class="r"><b>{fm(cur+sc_7d)}</b></td>
      <td class="r"><span class="tag bad">{pc((cur+sc_7d)/TGT*100)}</span></td>
      <td class="r down">−¥{fm(TGT-cur-sc_7d)}</td>
      <td>{bar((cur+sc_7d)/TGT*100,'#0ea5e9')}</td></tr>
    <tr><td><b>C 单品优化后</b><div class="sub">B + 下方四项单品动作全部落地</div></td>
      <td class="r">{fm(sc_sku)}</td><td class="r"><b>{fm(cur+sc_sku)}</b></td>
      <td class="r"><span class="tag warn">{pc((cur+sc_sku)/TGT*100)}</span></td>
      <td class="r down">−¥{fm(gap_after)}</td>
      <td>{bar((cur+sc_sku)/TGT*100,'#fbbf24')}</td></tr>
    <tr style="background:rgba(34,211,238,.05)"><td><b>达标线</b><div class="sub">需要 {left_days} 天日均 ¥{fm(need_daily)}</div></td>
      <td class="r">{fm(TGT-cur)}</td><td class="r"><b>¥{fm(TGT)}</b></td>
      <td class="r"><span class="tag ok">100.00%</span></td><td class="r">—</td>
      <td>{bar(100,'#22d3ee')}</td></tr>
  </tbody>
</table>
<div class="note">A 与 B 只差 ¥{fm(abs(sc_7d-sc_week))}，说明<b>剩余天数的星期分布不构成额外阻力</b>，问题是日均水平本身不够。
C 已把单品动作全部计入，仍只有 {pc((cur+sc_sku)/TGT*100)} —— <b>结构性缺口 ¥{fm(gap_after)} 需要门店级动作补</b>。</div>
</div>

<h2>二、缺口在哪 <span>区域 + 门店双击</span></h2>
<div class="card">
<table>
  <thead><tr><th>区域</th><th class="r">累计</th><th class="r">月目标</th><th class="r">累计达成</th><th class="r">当前缺口</th><th class="r">当前日均</th><th class="r">剩余日均需达</th><th class="r">需提升</th></tr></thead>
  <tbody>
  {''.join(f'''<tr><td><b>{a['name']}</b><div class="sub">{a.get('manager','')} · {a['stores']} 家</div></td>
    <td class="r">{fm(a['cum'])}</td><td class="r">{fm(a['month_target'])}</td>
    <td class="r"><span class="tag {'bad' if a['rate']<93 else 'warn' if a['rate']<97 else 'ok'}">{pc(a['rate'])}</span></td>
    <td class="r down">−¥{fm(-a['gap'])}</td><td class="r">{fm(a['now_daily'])}</td>
    <td class="r"><b>{fm(a['need_daily'])}</b></td>
    <td class="r"><span class="tag {'bad' if a['lift']>=20 else 'warn' if a['lift']>=10 else 'ok'}">+{a['lift']:.1f}%</span></td></tr>'''
    for a in areas)}
  </tbody>
</table>
<div class="note">一区缺口 <b class="down">¥{fm(-areas[0]['gap'])}</b>、需日均 <b>+{areas[0]['lift']:.1f}%</b>，是唯一进入"要动结构"量级的区域；
二区/四区需提升 {areas[3]['lift']:.1f}%/{areas[1]['lift']:.1f}%，属于"节奏微调"就能摸到的范围。</div>
</div>

<div class="card">
<div style="font-size:13px;margin-bottom:8px"><b>门店缺口 Top8</b>　<span class="dim">合计 −¥{fm(-sum(s['gap'] for s in stores))}，占总缺口 {pc(sum(s['gap'] for s in stores)/total_gap*100,1)}</span></div>
<table>
  <thead><tr><th class="r">#</th><th>门店</th><th>区</th><th class="r">累计缺口</th><th class="r">累计达成</th><th class="r">剩余日均需达</th><th class="r">需提升</th></tr></thead>
  <tbody>
  {''.join(f'''<tr><td class="r dim">{i}</td><td><b>{s['name'].replace('济南','')}</b></td><td class="dim">{s['area']}</td>
    <td class="r down">−¥{fm(-s['gap'])}</td><td class="r">{pc(s['rate'])}</td>
    <td class="r">¥{fm(((s['month_target'] or 0)-(s['cum'] or 0))/left_days)}</td>
    <td class="r">{pc((((s['month_target'] or 0)-(s['cum'] or 0))/left_days)/(s['cum']/max(s['elapsed'],1))*100-100,1)}</td></tr>'''
    for i, s in enumerate(stores, 1))}
  </tbody>
</table>
<div class="note">抓这 8 家可消化 {pc(sum(s['gap'] for s in stores)/total_gap*100,1)} 的缺口。<b>31 家里 8 家达到时间进度</b>，
23 家落后 —— 大盘普遍偏慢，不是个别店的问题。</div>
</div>

<h2>三、单品层面：能补多少 <span>四个动作，合计 ¥{fm(plan_total)}</span></h2>
<div class="card">
<table>
  <thead><tr><th>动作</th><th class="r">日均增益</th><th class="r">{left_days} 天合计</th><th class="r">占缺口</th></tr></thead>
  <tbody>{plan_rows()}</tbody>
  <tfoot><tr style="background:rgba(34,211,238,.06)"><td><b>合计</b></td>
    <td class="r up"><b>+¥{fm(plan_daily)}</b></td><td class="r"><b>+¥{fm(plan_total)}</b></td>
    <td class="r dim">{plan_total/(TGT-cur)*100:.1f}%</td></tr></tfoot>
</table>
<div class="note">口径说明：A/B 用「近 7 天 vs 前 13 天」的差额作为<b>可回补空间</b>（近 7 天已含部分到货，故是净空间，不与「补货」重复计算）；
C/D 为假设值（C 提速 10%、D 提速 30%），落地程度决定实际贡献。
<b>即使四项全中，也只有 ¥{fm(plan_total)}，仍差 ¥{fm(gap_after)}</b>。</div>
</div>

<h2>四、该抢哪些单品：减速品 <span>回到前 13 天水平就能拿回 ¥{fm(sum(max(0,x['d13']-x['d7']) for x in sku if x['acc'] is not None and x['acc']<-20 and x['d13']>=400))}/天</span></h2>
<div class="card">
<table>
  <thead><tr><th>单品</th><th class="r">前13天日均</th><th class="r">近7天日均</th><th class="r">变化</th><th class="r">可回补/天</th><th class="r">单价</th></tr></thead>
  <tbody>{slow_rows()}</tbody>
</table>
<div class="note"><b>纸和蛋都在减速名单里，这是最确定的部分</b>：晋龙鸡蛋 −63.3%、花恬卷纸 −87.1%、云冈卫生纸 −58.3%，
而新到的牛造卷纸 5kg（¥36.9）已 +100.6% —— 说明<b>纸品内部正在换 SKU</b>，老规格断货、新规格顶上。
动作要点：老 SKU 若已停产，就把排面直接让给新 SKU，别留空位；鸡蛋到货即上堆头。</div>
</div>

<h2>五、该加码哪些单品：加速品 <span>{len(fast)} 个，日均 ¥{fm(fast_daily)}，各提 10% 即 +¥{fm(fast_gain)}/天</span></h2>
<div class="card">
<table>
  <thead><tr><th>单品</th><th class="r">近7天日均</th><th class="r">环比前13天</th><th class="r">单价</th><th class="r">毛利率</th><th class="r">+10% 增益</th></tr></thead>
  <tbody>{fast_rows()}</tbody>
</table>
<div class="note">⚠️ <b>注意「暴涨品」的可持续性</b>：娃哈哈 AD钙奶 +156.8%、娃哈哈纯净水 12 瓶装 +188.2%、A2β 牛奶 +156.4%
这类三位数增长，多来自促销或首铺，<b>别把它们当常态写进承诺</b>；先确认促销档期是否延续。</div>
</div>

<h2>六、单品策略矩阵 <span>按「毛利 × 增速」分四类，动作不同</span></h2>
<div class="grid2">{matrix_html()}</div>
<div class="card" style="margin-top:12px">
<b>三个必须马上确认的口径问题</b>
<ul>
<li><b>普利思纯净水 533ml 毛利率 −7.5%</b>（日均 ¥{fm([x['d7'] for x in sku if '普利思' in x['name']][0] if [x for x in sku if '普利思' in x['name']] else 0)}）——
  负毛利还在主推位，要么调价、要么换规格、要么明确它的引流定位（凭什么叫顾客为它进店？）。</li>
<li><b>晋龙鸡蛋 30 枚（¥19.9）毛利率 −3.4%</b> —— 鸡蛋做引流可以接受，但要知道这是「用毛利换客流」。
  正确用法是<b>把它放在门店最里面</b>，强制动线经过乳品/酒水，用连带把钱赚回来。</li>
<li><b>乳品全线在跌</b>（特仑苏 −31.7%、金典 −24.6%、安慕希 −31.5%、佳宝 −31.4%）——
  乳品是<b>客单价的主要载体</b>（单价 ¥44–¥60），它跌直接解释了本月客单 −1.32%。
  先查是不是缺货/冷柜位置问题，这一项比做促销更值得花时间。</li>
</ul>
</div>

<h2>七、剩余 {left_days} 天怎么排 <span>两段式：先补确定性，再冲缺口</span></h2>
<div class="card">
<b style="color:#22d3ee">第一段 10/21–10/25（5 天）· 补确定性</b>
<ul>
<li><b>纸蛋回补</b>：鸡蛋上堆头+端架，卷纸新规格（牛造 5kg ¥36.9）接替老规格排面，目标日均回补 ¥{fm(paper_egg_back)}。</li>
<li><b>乳品排查</b>：特仑苏/金典/安慕希/佳宝逐店查库存与冷柜——这四项日均差额 ¥{fm(dairy_back)}，
  先确认是"没货"还是"没陈列"；没货报补，没陈列调位。乳品回来顺带把客单价拉起来。</li>
<li><b>负毛利处置</b>：普利思与鸡蛋明确引流定位，其余负毛利 SKU 一律清退或调价。</li>
</ul>
<b style="color:#22d3ee;display:block;margin-top:14px">第二段 10/26–10/31（6 天）· 冲缺口</b>
<ul>
<li><b>加速品集中推</b>：汾酒 42/53 度（日均 ¥{fm(sum(x['d7'] for x in sku if '汾酒' in x['name']))}，单价 ¥43，提客单主力）、
  爆汁肉肠（毛利 31.6%，利润担当）、A2β 牛奶（毛利 14.5%），做组合陈列。</li>
<li><b>新品放量</b>：折扣牛五常大米 5kg（¥39.8，日均 ¥{fm([x['d7'] for x in sku if '五常大米' in x['name']][0] if [x for x in sku if '五常大米' in x['name']] else 0)}）做第二陈列位。</li>
<li><b>一区专项</b>：缺口 ¥{fm(-areas[0]['gap'])}、需 +{areas[0]['lift']:.1f}%，把袁柳小区/白马南路/阳光佳园三家列为重点，
  每日跟踪日均，不达标当天上动作。</li>
<li><b>月末两天连冲</b>：10/30（周五）、10/31（周六）是本月最后的高峰日，提前把促销资源压在这两天。</li>
</ul>
<div class="note">底线判断：<b>纸蛋+乳品到位 + 加速品不掉</b> → 落点约 {pc((cur+sc_sku)/TGT*100)}（¥{fm(cur+sc_sku)}），缺口 {pc(gap_after/TGT*100)}；
<b>再加上门店级动作（堆头/社群/会员/时段延长）把日均再多拉 ¥{fm(gap_after/left_days)}</b> → 才能摸到 98% 以上。
冲刺任务需日均 ¥{fm(need_daily_s)}（比当前高 <b>{(need_daily_s/last7_daily-1)*100:.1f}%</b>），本月不建议作为承诺口径。</div>
</div>

<div class="ft">
数据来源：总部 ERP「客单/类别/商品/充值/时段」五表（2026-10-01 至 10-20），五表实收合计一致 ¥{fm(cur,2)}；
单品数据取自「商品销售分析」按 SKU 聚合，对比区间为 前 13 天（10/1–13）vs 近 7 天（10/14–20）。<br>
任务口径：10月基础 ¥{fm(TGT)} ／ 冲刺 ¥{fm(SPR)}（基础×1.03）。销售额均指<b>实收流水</b>，不考虑毛利率（毛利仅作单品结构参考）。
· 济南区域运营部
</div>

</div></body></html>'''

out = HERE.parent / '2026年10月剩余任务达成测算与单品建议.html'
out.write_text(html, encoding='utf-8')
print(f'✅ 已生成: {out}')
print(f'   累计 ¥{cur:,.0f} / {TGT:,.0f} = {cur/TGT*100:.2f}% | 剩余需日均 ¥{need_daily:,.0f}（+{lift:.2f}%）')
print(f'   A 星期结构 {sc_week:,.0f} → 全月 {cur+sc_week:,.0f} = {(cur+sc_week)/TGT*100:.2f}%')
print(f'   B 近7天     {sc_7d:,.0f} → 全月 {cur+sc_7d:,.0f} = {(cur+sc_7d)/TGT*100:.2f}%')
print(f'   C 单品优化  {sc_sku:,.0f} → 全月 {cur+sc_sku:,.0f} = {(cur+sc_sku)/TGT*100:.2f}%  缺 ¥{gap_after:,.0f}')
print(f'   单品动作合计 +¥{plan_total:,.0f}（日均 +{plan_daily:,.0f}）')
for n, _, d in PLAN:
    print(f'     {n}: +¥{d:,.0f}/天 → 11天 +¥{d*left_days:,.0f}')
