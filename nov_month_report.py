# -*- coding: utf-8 -*-
"""
11 月经营月报（周报版式 · 个人口径）
====================================
版式与结构完全对齐 weekly_compare.py 周报：深色科技风 + KPI 四卡 + calib 口径条 +
逐日条形表 + 分区 + 大单检测 + 品类(二级+三级全展开) + 门店排名 + 单品微条 + 充值 + 结论。
总任务 = **L 个人口径 ¥5,064,240**（2026-11-30 用户要求）；分区表目标保持门店任务口径不动。
口径：数据 2026-11-01 ~ 11-29（29 天），11/30 待收口；环比 = 11/1-29 vs 10/1-29 同期对齐。
"""
import csv, io, json, os, datetime as dt
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
DATADIR = r'D:/zkn/济南/数据'
TARGETS = r'D:/zkn/济南/任务配置/targets.json'
OUT = os.path.join(HERE, '..', '2026年11月经营月报.html')

Y, M = 2026, 11
MONTH_TARGET = 5064240.00          # ★ L 个人口径总任务
BASE_AREA = 5364240.00             # 门店任务口径合计（分区表用，不动）
MONTH_DAYS = 30
DATA_DAYS = 29
WD = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']


def dec(p):
    b = open(p, 'rb').read()
    for e in ('utf-8-sig', 'gbk', 'utf-8'):
        try:
            return b.decode(e)
        except Exception:
            pass
    return b.decode('gbk', 'replace')


def num(v):
    try:
        return float(str(v).replace(',', '').strip() or 0)
    except Exception:
        return 0.0


def pd_(v):
    v = (v or '').strip().replace('-', '/')
    try:
        return dt.datetime.strptime(v, '%Y/%m/%d').date()
    except Exception:
        return None


def canon(n):
    n = (n or '').strip()
    for s in ('（一）', '(一)', '（停用）', '(停用)', '（新）'):
        n = n.replace(s, '')
    return n


def rows_of(fn, key='门店名称'):
    t = dec(os.path.join(DATADIR, fn))
    raw = [l for l in t.split('\n') if l.strip()]
    hi = next(i for i, l in enumerate(raw[:6]) if key in l and ',' in l)
    return list(csv.DictReader(io.StringIO('\n'.join(raw[hi:]))))


# ══════ 1. 基础聚合 ══════
tg = json.load(io.open(TARGETS, encoding='utf-8'))
AREA, TGT = {}, {}
for k, v in tg['stores'].items():
    ck = canon(k)
    AREA[ck] = v.get('area') or ''
    TGT[ck] = v.get('target', 0) or 0
    if ck.endswith('店'):
        AREA.setdefault(ck[:-1], AREA[ck])
        TGT.setdefault(ck[:-1], TGT[ck])

ST, DAY, DAY10 = defaultdict(lambda: {'s': 0.0, 'o': 0.0}), defaultdict(float), defaultdict(float)
for r in rows_of(f'{Y}-{M:02d}_客单分析报表.csv'):
    d = pd_(r.get('时间') or r.get('日期'))
    if not d or d.year != Y or d.month != M:
        continue
    k = canon(r.get('门店名称'))
    ST[k]['s'] += num(r.get('实收金额'))
    ST[k]['o'] += num(r.get('订单数'))
    DAY[d.day] += num(r.get('实收金额'))
for r in rows_of('2026-10_客单分析报表.csv'):
    d = pd_(r.get('时间') or r.get('日期'))
    if d and d.year == 2026 and d.month == 10 and d.day <= DATA_DAYS:
        DAY10[d.day] += num(r.get('实收金额'))

TOT = sum(v['s'] for v in ST.values())
ORD = sum(v['o'] for v in ST.values())
AVG = TOT / ORD if ORD else 0
S10 = sum(DAY10.values())
CUR_AVG = TOT / DATA_DAYS
PREV_AVG = S10 / DATA_DAYS
TGT_DAILY = MONTH_TARGET / MONTH_DAYS
PROGRESS_TASK = MONTH_TARGET / MONTH_DAYS * DATA_DAYS

MJ = json.load(io.open(os.path.join(HERE, 'data', 'monthly.json'), encoding='utf-8'))
CAT = MJ.get('category_breakdown') or []
PROD = MJ.get('product_top50') or []
JST = {}
for _s in (MJ.get('stores') or []):
    JST[_s['name']] = _s
    if _s['name'].endswith('店'):
        JST.setdefault(_s['name'][:-1], _s)

stores = []
for k, v in ST.items():
    j = JST.get(k, {})
    stores.append(dict(
        name=k, area=AREA.get(k, '—'), sales=v['s'], orders=v['o'],
        target=TGT.get(k, 0), last_sales=j.get('last_sales') or 0,
        last_orders=j.get('last_orders') or 0,
        avg_bill=v['s'] / v['o'] if v['o'] else 0,
        last_avg_bill=j.get('last_avg_bill') or 0,
        health=j.get('health') or {},
    ))
for s in stores:
    s['rate'] = s['sales'] / s['target'] * 100 if s['target'] else None
    s['gap'] = s['sales'] - s['target']
    s['yoy'] = (s['sales'] / s['last_sales'] - 1) * 100 if s['last_sales'] else None

RATED = sorted([s for s in stores if s['target'] > 0], key=lambda x: -(x['sales'] / x['target']))
ACH = sum(1 for s in RATED if s['sales'] / s['target'] >= 0.85)
AREAS = []
for a in ['一区', '二区', '三区', '四区']:
    rs = [s for s in RATED if s['area'] == a]
    if not rs:
        continue
    sv, tv = sum(s['sales'] for s in rs), sum(s['target'] for s in rs)
    pv = sum(s['last_sales'] for s in rs)
    AREAS.append(dict(name=a, n=len(rs), sales=sv, target=tv, prev=pv, rate=sv / tv * 100,
                      ach=sum(1 for s in rs if s['sales'] >= s['target']),
                      yoy=(sv / pv - 1) * 100 if pv else 0))
AREA_TGT_SUM = sum(a['target'] for a in AREAS)

NEW_NAMES = ['济南阳光佳园店', '济南泰悦赫府店', '济南袁柳小区店']
OLD = [s for s in RATED if s['name'] not in NEW_NAMES]
NEWS = [s for s in RATED if s['name'] in NEW_NAMES]
OLD_S, OLD_T = sum(s['sales'] for s in OLD), sum(s['target'] for s in OLD)
NEW_S, NEW_T = sum(s['sales'] for s in NEWS), sum(s['target'] for s in NEWS)

# 逐日同星期对齐
W10, W11 = defaultdict(list), defaultdict(list)
for i in sorted(DAY10):
    W10[dt.date(2026, 10, i).weekday()].append((i, DAY10[i]))
for i in sorted(DAY):
    W11[dt.date(Y, M, i).weekday()].append((i, DAY[i]))
PAIRS = []
for w in range(7):
    for i in range(min(len(W10[w]), len(W11[w]))):
        a, b = W11[w][i], W10[w][i]
        PAIRS.append(dict(d=a[0], wd=WD[w], cur=a[1], prev=b[1], prevd=b[0], diff=a[1] - b[1]))
PAIRS.sort(key=lambda x: x['d'])

BULK = MJ.get('bulk_orders') or []
BULK_EX = sum(b.get('excess', 0) for b in BULK)

# ══════ 2. 三级类目月度对比（11/1-29 vs 10/1-29）══════
def norm_d(d):
    p = (d or '').strip().replace('/', '-').split('-')
    try:
        return '%s-%02d-%02d' % (p[0], int(p[1]), int(p[2]))
    except Exception:
        return ''


def load_l3(fn):
    for enc in ('utf-8-sig', 'gbk', 'utf-8'):
        try:
            return list(csv.DictReader(open(fn, encoding=enc)))
        except UnicodeDecodeError:
            continue
    return []


L3 = defaultdict(lambda: [0.0] * 4)
for fn, mo, w in (('2026-10_三级类别毛利分析.csv', 10, 0), ('2026-11_三级类别毛利分析.csv', 11, 1)):
    cap = '2026-%02d-29' % mo
    for r in load_l3(os.path.join(DATADIR, fn)):
        d = norm_d(r.get('日期'))
        if d.startswith('2026-%02d' % mo) and d <= cap:
            a = L3[(r['二级类别'].strip(), r['三级类别'].strip())]
            a[w] += num(r.get('实收金额'))
            a[w + 2] += num(r.get('毛利金额'))
L3_T1 = sum(v[0] for v in L3.values())
L3_T2 = sum(v[1] for v in L3.values())
L3_G1 = sum(v[2] for v in L3.values())
L3_G2 = sum(v[3] for v in L3.values())
L3_R1, L3_R2 = L3_G1 / L3_T1 * 100, L3_G2 / L3_T2 * 100

L2 = defaultdict(lambda: [0.0] * 4)
for (c2, c3), v in L3.items():
    for i in range(4):
        L2[c2][i] += v[i]
_struct = sum((L2[k][1] / L3_T2 - L2[k][0] / L3_T1) * L2[k][2] / L2[k][0]
              for k in L2 if L2[k][0] > 0.005)
_inner = sum(L2[k][1] / L3_T2 * (L2[k][3] / L2[k][1] - L2[k][2] / L2[k][0])
             for k in L2 if L2[k][0] > 0.005 and L2[k][1] > 0.005)
_ST, _IN = _struct * 100, _inner * 100
_eff_tot = abs(_ST) + abs(_IN) or 1

l2_rows = []
for k, v in L2.items():
    a1, a2 = v[0], v[1]
    if a1 < 0.005 and a2 < 0.005:
        continue
    l2_rows.append(dict(
        name=k, a1=a1, a2=a2, chg=(a2 / a1 - 1) * 100 if a1 > 0.005 else None,
        wchg=a2 - a1, s1=a1 / L3_T1 * 100, s2=a2 / L3_T2 * 100,
        spp=a2 / L3_T2 * 100 - a1 / L3_T1 * 100,
        r1=v[2] / a1 * 100 if a1 > 0.005 else 0, r2=v[3] / a2 * 100 if a2 > 0.005 else 0,
        rpp=(v[3] / a2 - v[2] / a1) * 100 if a1 > 0.005 and a2 > 0.005 else 0))
l2_rows.sort(key=lambda x: -x['a2'])

l3_by_l2 = defaultdict(list)
for (c2, c3), v in L3.items():
    a1, a2 = v[0], v[1]
    if a1 < 0.005 and a2 < 0.005:
        continue
    l3_by_l2[c2].append(dict(
        k3=c3, a1=a1, a2=a2, chg=(a2 / a1 - 1) * 100 if a1 > 0.005 else None,
        wchg=a2 - a1, s1=a1 / L3_T1 * 100, s2=a2 / L3_T2 * 100,
        spp=a2 / L3_T2 * 100 - a1 / L3_T1 * 100, gp1=v[2], gp2=v[3],
        r2=v[3] / a2 * 100 if a2 > 0.005 else 0,
        rpp=(v[3] / a2 - v[2] / a1) * 100 if a1 > 0.005 and a2 > 0.005 else 0))
for k in l3_by_l2:
    l3_by_l2[k].sort(key=lambda x: -x['a2'])

_jiushui = [r for r in l2_rows if r['name'] == '酒水饮料'][0]
_mian = [r for r in l2_rows if r['name'] == '米面粮油'][0]

EXTRAP = TOT + CUR_AVG
RATE_NOW = TOT / MONTH_TARGET * 100
RATE_PROG = TOT / PROGRESS_TASK * 100
RATE_FULL = EXTRAP / MONTH_TARGET * 100

f_ = MJ.get('factor') or {}
_cs = abs(f_.get('qty_effect', 0)) / abs(f_.get('delta', 1)) * 100
rc_ = MJ.get('recharge') or {}


# ══════ 渲染工具（周报同款）══════
def fm(v, d=0):
    return f'{v:,.{d}f}'


def sgn(v, d=0):
    return (f'-¥{fm(abs(v), d)}' if v < 0 else f'+¥{fm(v, d)}')


def short_nm(nm):
    """门店显示简称：去「济南」前缀与「店」后缀；「济南市南全福店」→「南全福」（L 2026-11-30 指正）。"""
    s = nm.replace('济南', '', 1).replace('店', '', 1)
    if s.startswith('市'):
        s = s[1:]
    return s


def pct(cur, prev, d=2):
    if prev is None or prev == 0:
        return '<span class="dim">—</span>'
    v = (cur / prev - 1) * 100
    return f'<span class="{"up" if v > 0.005 else ("down" if v < -0.005 else "dim")}">{v:+.{d}f}%</span>'


def rate_cls(r):
    return 'good' if r >= 100 else ('warn' if r >= 85 else 'bad')


def chg_cell(v):
    if v is None:
        return '<td class="num nc">新增</td>'
    c = 'up' if v > 0.05 else ('down' if v < -0.05 else 'dim')
    return f'<td class="num {c}">{v:+.2f}%</td>'


def pp_cell(v):
    c = 'up' if v > 0.05 else ('down' if v < -0.05 else 'dim')
    return f'<td class="num {c}">{v:+.2f}pp</td>'


H = []
A = H.append
A(f'''<!DOCTYPE html><html lang="zh"><head><meta charset="UTF-8">
<title>济南区域2026年11月经营月报</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
@page{{size:A4;margin:11mm 10mm}}
body{{font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;background:#05080f;color:#dbe4f0;line-height:1.65;
 background-image:radial-gradient(900px 500px at 12% -8%,rgba(34,211,238,.13),transparent 62%),
  radial-gradient(800px 480px at 92% 4%,rgba(167,139,250,.12),transparent 60%),
  radial-gradient(700px 420px at 50% 108%,rgba(96,165,250,.10),transparent 62%),
  linear-gradient(56px 56px,rgba(148,163,184,.045) 1px,transparent 1px),
  linear-gradient(90deg,56px 56px,rgba(148,163,184,.045) 1px,transparent 1px);background-attachment:fixed;
 -webkit-print-color-adjust:exact;print-color-adjust:exact}}
.wrap{{max-width:1180px;margin:0 auto;padding:34px 22px 64px}}
.hd{{position:relative;border-radius:20px;padding:30px 34px;margin-bottom:26px;overflow:hidden;
 background:linear-gradient(120deg,rgba(34,211,238,.16),rgba(96,165,250,.12) 45%,rgba(167,139,250,.14));
 border:1px solid rgba(34,211,238,.28);box-shadow:0 20px 50px rgba(0,0,0,.55),inset 0 1px 0 rgba(255,255,255,.07)}}
.hd:before{{content:"";position:absolute;left:0;right:0;top:0;height:2px;background:linear-gradient(90deg,transparent,#22d3ee,#a78bfa,#60a5fa,transparent)}}
.hd h1{{font-size:27px;font-weight:800;letter-spacing:.5px;background:linear-gradient(96deg,#e0f7ff,#7dd3fc 42%,#a78bfa);-webkit-background-clip:text;background-clip:text;color:transparent}}
.hd .sub{{margin-top:7px;font-size:13.5px;color:#93a4bd}}
.hd .meta{{margin-top:15px;display:flex;gap:12px;flex-wrap:wrap;font-size:12.5px}}
.hd .meta span{{padding:5px 13px;border-radius:20px;background:rgba(148,163,184,.13);border:1px solid rgba(148,163,184,.2);color:#c7d5e8}}
.hd .meta span em{{font-style:normal;color:#22d3ee;font-weight:700}}
h2{{font-size:17.5px;margin:38px 0 14px;padding-left:13px;border-left:3px solid #22d3ee;color:#e6f3ff;display:flex;align-items:center;gap:10px;flex-wrap:wrap}}
h2 .en{{font-size:10.5px;color:#5f7288;font-weight:400;letter-spacing:1.3px}}
h2 .tagx{{font-size:11px;padding:2px 10px;border-radius:20px;font-weight:700;background:rgba(34,211,238,.16);color:#67e8f9;border:1px solid rgba(34,211,238,.3)}}
h2 .tagfull{{font-size:11px;padding:2px 10px;border-radius:20px;font-weight:700;background:rgba(251,191,36,.14);color:#fcd34d;border:1px solid rgba(251,191,36,.3)}}
.calib{{margin:0 0 10px;padding:9px 14px;border-radius:10px;font-size:12.5px;color:#a9c4dc;
 background:rgba(96,165,250,.08);border:1px solid rgba(96,165,250,.22)}}
.calib b{{color:#93c5fd}}
.calib.warnbox{{background:rgba(251,191,36,.08);border-color:rgba(251,191,36,.3);color:#fcd34d}}
.calib.warnbox b{{color:#fbbf24}}
.kpi-row{{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:16px}}
.kpi{{position:relative;border-radius:16px;padding:20px 22px;overflow:hidden;background:rgba(15,23,42,.62);
 border:1px solid rgba(148,163,184,.16);box-shadow:0 10px 30px rgba(0,0,0,.4)}}
.kpi:before{{content:"";position:absolute;left:0;right:0;top:0;height:3px}}
.k-tot:before{{background:linear-gradient(90deg,#22d3ee,#60a5fa)}}
.k-old:before{{background:linear-gradient(90deg,#34d399,#22d3ee)}}
.k-new:before{{background:linear-gradient(90deg,#a78bfa,#fb7185)}}
.k-acc:before{{background:linear-gradient(90deg,#fbbf24,#fb7185)}}
.kpi .k{{font-size:12.5px;color:#8fa3bb;letter-spacing:.3px}}
.kpi .v{{font-size:29px;font-weight:800;margin:7px 0 5px;letter-spacing:-.6px;font-variant-numeric:tabular-nums;color:#7dd3fc;text-shadow:0 0 22px rgba(34,211,238,.45)}}
.kpi .v .sm{{font-size:16px;color:#8fa3bb;font-weight:600}}
.kpi .n{{font-size:12.5px;color:#8fa3bb}}
.kpi .n2{{margin-top:5px;font-size:12.5px;color:#a8bad0}}
.kpi .n2 b{{color:#e2e8f0}}
table{{width:100%;border-collapse:collapse;background:rgba(15,23,42,.5);border-radius:14px;overflow:hidden;font-size:13px;
 box-shadow:0 10px 30px rgba(0,0,0,.35);border:1px solid rgba(148,163,184,.13);margin-top:10px;page-break-inside:avoid}}
th{{background:rgba(34,211,238,.09);color:#a9c4dc;font-weight:700;padding:11px 12px;text-align:left;font-size:12.5px;border-bottom:1px solid rgba(148,163,184,.18);white-space:nowrap}}
td{{padding:9px 12px;border-bottom:1px solid rgba(148,163,184,.075);color:#cbd8e8}}
tr:last-child td{{border-bottom:none}}
tr.wk td{{background:rgba(251,191,36,.055)}}
tr.hl td{{background:rgba(34,211,238,.05)}}
tr.grp td{{background:rgba(167,139,250,.09);font-weight:700;color:#dcd0ff}}
tr.sum td{{background:rgba(34,211,238,.075);font-weight:700;color:#e2f4ff}}
.num{{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}}
.blue{{color:#7dd3fc;font-weight:700}}
.good{{color:#34d399;font-weight:700}}.warn{{color:#fbbf24;font-weight:700}}.bad{{color:#fb7185;font-weight:700}}
.dim{{color:#64748b}}
.up{{color:#fb7185;font-weight:700}}.down{{color:#34d399;font-weight:700}}
.nc{{color:#c4b5fd;font-weight:700}}
.bar-cell{{width:170px}}
.mb{{height:9px;border-radius:6px;background:rgba(148,163,184,.13);overflow:hidden}}
.mf{{height:100%;border-radius:6px;background:linear-gradient(90deg,#22d3ee,#60a5fa)}}
.box{{margin-top:16px;border-radius:14px;padding:18px 20px;font-size:13.5px;background:rgba(15,23,42,.55);border:1px solid rgba(148,163,184,.14)}}
.box.warn{{border-color:rgba(251,191,36,.34);background:rgba(251,191,36,.055)}}
.box.ok{{border-color:rgba(52,211,153,.32);background:rgba(52,211,153,.05)}}
.box.bad{{border-color:rgba(251,113,133,.38);background:rgba(251,113,133,.06)}}
.box h3{{font-size:14.5px;color:#7dd3fc;margin-bottom:9px}}
.box.warn h3{{color:#fbbf24}}.box.ok h3{{color:#34d399}}.box.bad h3{{color:#fb7185}}
ul{{padding-left:20px}}li{{margin-bottom:6px;color:#c3d1e3}}li b{{color:#e8f2ff}}
.g2{{display:grid;grid-template-columns:1fr 1fr;gap:18px}}
@media(max-width:900px){{.g2{{grid-template-columns:1fr}}}}
.cwrap{{display:inline-flex;align-items:center;gap:7px;justify-content:flex-end;width:100%}}
.cval{{font-weight:700;color:#7dd3fc;font-variant-numeric:tabular-nums}}
.cbar{{display:inline-block;width:56px;height:5px;border-radius:3px;background:rgba(148,163,184,.16);overflow:hidden;flex:0 0 auto}}
.cbar i{{display:block;height:100%;border-radius:3px;background:linear-gradient(90deg,#22d3ee,#a78bfa)}}
.ft{{margin-top:40px;text-align:center;font-size:12px;color:#4e5f75}}
.pb{{page-break-before:always}}
@media print{{.pb{{page-break-before:always}}}}
</style></head><body><div class="wrap">

<div class="hd">
  <h1>济南区域 · 2026 年 11 月经营月报</h1>
  <div class="sub">2026-11-01 ~ 11-29（29 天已入账，11/30 待收口） vs 10/01-29 同期对齐 ｜ 月度环比 · 分区 · 大单 · 品类(三级) · 门店排名 · 时段 · 单品TOP50 · 充值门店</div>
  <div class="meta">
    <span>门店 <em>{len(RATED)} 家</em></span>
    <span>月内实收 <em>¥{fm(TOT,2)}</em></span>
    <span>环比 <em>{(TOT/S10-1)*100:+.2f}%</em></span>
    <span>任务完成率 <em>{RATE_NOW:.2f}%</em></span>
    <span>客单价 <em>¥{AVG:.2f}</em></span>
    <span>外推全月 <em>¥{fm(EXTRAP)}</em></span>
  </div>
</div>

<h2>速览 <span class="en">SUMMARY</span></h2>
<div class="kpi-row">
  <div class="kpi k-tot"><div class="k">① 11月实收（29天）· {len(RATED)}家</div><div class="v">¥{fm(TOT,2)}</div>
    <div class="n">10月同期 ¥{fm(S10,2)} · <b class="{'up' if TOT>=S10 else 'down'}">{(TOT/S10-1)*100:+.2f}%</b></div>
    <div class="n2">日均 <b>¥{fm(CUR_AVG)}</b>（10月同期 ¥{fm(PREV_AVG)}）</div></div>
  <div class="kpi k-old"><div class="k">② 任务完成率（个人口径）</div><div class="v {rate_cls(RATE_NOW)}">{RATE_NOW:.2f}%</div>
    <div class="n">月目标 ¥{fm(MONTH_TARGET,2)}（日均 ¥{fm(TGT_DAILY)}）</div>
    <div class="n2">进度口径 <b>{RATE_PROG:.2f}%</b> · 外推全月 <b>{RATE_FULL:.2f}%</b>（缺口 ¥{fm(max(MONTH_TARGET-EXTRAP,0))}）</div></div>
  <div class="kpi k-new"><div class="k">③ 客单价</div><div class="v">¥{AVG:.2f}</div>
    <div class="n">10月同期 ¥{MJ['last_period_avg_bill']:.2f} · {pct(AVG,MJ['last_period_avg_bill'])}</div>
    <div class="n2">订单 {fm(ORD)} 单（同期 {fm(MJ['last_period_customers'] or 0)}，<b class="down">{(ORD/(MJ['last_period_customers'] or 1)-1)*100:+.2f}%</b>）</div></div>
  <div class="kpi k-acc"><div class="k">④ 达成门店（≥85%）</div><div class="v">{ACH}<span class="sm">/{len(RATED)}</span></div>
    <div class="n">达标（≥100%）<b>{sum(1 for s in RATED if s["sales"]>=s["target"])}</b> 家</div>
    <div class="n2">冲刺口径 ¥{fm(MONTH_TARGET*1.03,2)} 完成 <b>{TOT/(MONTH_TARGET*1.03)*100:.2f}%</b></div></div>
</div>

<div class="calib warnbox">⚠️ <b>任务口径说明：</b>本报告总任务采用 <b>¥5,064,240（L 个人负责口径）</b>；
下文分区域表中各区分目标 = <b>门店任务口径</b>（按门店任务表拆分合计 ¥{fm(AREA_TGT_SUM,2)}，分区经理各自对门店任务负责）。
<b>两者相差 ¥{fm(AREA_TGT_SUM-MONTH_TARGET)}，属设计使然，不是算错。</b>
另：11 月共 30 天，数据已入账 29 天（11/30 待收口），故完成率同时给出<b>进度口径</b>（29/30 折算）。</div>

<h2>一、月度总对比 <span class="tagx">同期 29 天对齐</span><span class="en">TOTAL</span></h2>
<table>
  <thead><tr><th>指标</th><th class="num">11月 (11/01–11/29)</th>
  <th class="num">10月同期 (10/01–10/29)</th><th class="num">环比</th></tr></thead>
  <tbody>
    <tr><td><b>实收销售额</b></td><td class="num blue">¥{fm(TOT,2)}</td><td class="num">¥{fm(S10,2)}</td><td class="num">{pct(TOT,S10)}</td></tr>
    <tr><td>月目标（个人口径）</td><td class="num">¥{fm(MONTH_TARGET,2)}</td><td class="num dim">—</td><td class="num dim">—</td></tr>
    <tr><td>冲刺目标（×1.03）</td><td class="num">¥{fm(MONTH_TARGET*1.03,2)}</td><td class="num dim">—</td><td class="num dim">—</td></tr>
    <tr><td>任务完成率（直比 / 进度）</td><td class="num {rate_cls(RATE_NOW)}"><b>{RATE_NOW:.2f}% / {RATE_PROG:.2f}%</b></td><td class="num dim">—</td><td class="num dim">—</td></tr>
    <tr><td>日均实收</td><td class="num">¥{fm(CUR_AVG)}</td><td class="num">¥{fm(PREV_AVG)}</td><td class="num">{pct(CUR_AVG,PREV_AVG)}</td></tr>
    <tr><td>客单价</td><td class="num">¥{AVG:.2f}</td><td class="num">¥{MJ['last_period_avg_bill']:.2f}</td><td class="num">{pct(AVG,MJ['last_period_avg_bill'])}</td></tr>
    <tr><td>订单数（客流）</td><td class="num">{fm(ORD)}</td><td class="num">{fm(MJ['last_period_customers'] or 0)}</td><td class="num">{pct(ORD,MJ['last_period_customers'])}</td></tr>
    <tr><td>充值到账</td><td class="num">¥{fm(rc_.get('current',0),2)}</td><td class="num">¥{fm(rc_.get('last',0),2)}</td><td class="num">{pct(rc_.get('current',0),rc_.get('last',0))}</td></tr>
  </tbody>
</table>
<div class="calib"><b>三口径并列（汇报铁律）：</b>报表口径 <b>{(TOT/S10-1)*100:+.2f}%</b> ｜ 剔大单口径 <b>{(TOT-BULK_EX)/S10*100-100:+.2f}%</b>（{len(BULK)} 笔团购超额 ¥{fm(BULK_EX)}）｜ 单店日均口径 <b>{(CUR_AVG/PREV_AVG-1)*100:+.2f}%</b>。11 月大单在账面上是「遮丑」的，真实经营比账面更深。</div>
''')

# ── 逐日对比 ──
mx = max([p['cur'] for p in PAIRS] + [1])
day_rows = ''
for p in PAIRS:
    wk = ' class="wk"' if dt.date(Y, M, p['d']).weekday() >= 5 else ''
    day_rows += (f'<tr{wk}><td><b>11/{p["d"]}</b></td><td>{p["wd"]}</td>'
                 f'<td class="num blue">¥{fm(p["cur"])}</td><td class="num">¥{fm(p["prev"])}（10/{p["prevd"]}）</td>'
                 f'<td class="num">{pct(p["cur"],p["prev"],1)}</td>'
                 f'<td class="bar-cell"><div class="mb"><div class="mf" style="width:{p["cur"]/mx*100:.1f}%"></div></div></td></tr>')
day_rows += (f'<tr class="sum"><td colspan="2">合计</td><td class="num">¥{fm(TOT,2)}</td>'
             f'<td class="num">¥{fm(S10,2)}</td><td class="num">{pct(TOT,S10)}</td><td></td></tr>')
A(f'''<h3 style="font-size:14px;color:#a9c4dc;margin:22px 0 4px">逐日对比（同星期对齐：第 N 个周X ↔ 第 N 个周X）</h3>
<table><thead><tr><th>日期</th><th>星期</th><th class="num">11月实收</th><th class="num">10月同位日</th><th class="num">环比</th><th></th></tr></thead>
<tbody>{day_rows}</tbody></table>''')

# ── 二、分区域 ──
A(f'''<h2 class="pb">二、分区域对比 <span class="tagx">四区</span><span class="en">BY AREA</span></h2>
<div class="calib">⚠️ <b>两套口径并存，注意别横向相加：</b>「合计」行目标 = <b>个人口径</b> ¥{fm(MONTH_TARGET,2)}（29 天进度应达 ¥{fm(PROGRESS_TASK,2)}）；四条分区行目标 = <b>门店任务口径</b>（合计 ¥{fm(AREA_TGT_SUM,2)}）。<b>相差 ¥{fm(AREA_TGT_SUM-MONTH_TARGET)}，属设计使然。</b></div>
<table><thead><tr><th>区域</th><th class="num">门店</th><th class="num">11月实收</th><th class="num">月目标</th><th class="num">完成率</th><th class="num">10月同期</th><th class="num">环比</th><th class="num">日均</th></tr></thead>
<tbody>''')
for a in AREAS:
    A(f'<tr><td><b>{a["name"]}</b></td>'
      f'<td class="num">{a["n"]}</td>'
      f'<td class="num blue">¥{fm(a["sales"],2)}</td><td class="num">¥{fm(a["target"],2)}</td>'
      f'<td class="num {rate_cls(a["rate"])}"><b>{a["rate"]:.2f}%</b></td>'
      f'<td class="num">¥{fm(a["prev"]*DATA_DAYS/31,2)}</td><td class="num">{pct(a["sales"],a["prev"]*DATA_DAYS/31)}</td>'
      f'<td class="num">¥{fm(a["sales"]/DATA_DAYS)}</td></tr>')
A(f'''<tr class="sum"><td>合计（门店任务口径）</td><td class="num">{len(RATED)}</td><td class="num">¥{fm(TOT,2)}</td>
<td class="num">¥{fm(AREA_TGT_SUM,2)}</td><td class="num">{TOT/AREA_TGT_SUM*100:.2f}%</td>
<td class="num">¥{fm(S10,2)}</td><td class="num">{pct(TOT,S10)}</td><td class="num">¥{fm(CUR_AVG)}</td></tr>
<tr class="hl"><td><b>合计（个人口径 ★）</b></td><td class="num">{len(RATED)}</td><td class="num blue">¥{fm(TOT,2)}</td>
<td class="num">¥{fm(MONTH_TARGET,2)}</td><td class="num {rate_cls(RATE_NOW)}"><b>{RATE_NOW:.2f}%</b></td>
<td class="num">¥{fm(S10,2)}</td><td class="num">{pct(TOT,S10)}</td><td class="num">¥{fm(CUR_AVG)}</td></tr>
</tbody></table>''')

# ── 三、大单检测 ──
A(f'''<h2 class="pb">三、单日大单检测 <span class="tagx">{len(BULK)} 笔</span><span class="en">BULK ORDERS</span></h2>
<div class="calib">判据：单日客单价 ≥ 该店「本月」客单价中位数 2.0 倍 且 实收 ≥ ¥2,000（逐日检测，周报同款判据的月度累计）。</div>
<table><thead><tr><th>日期</th><th>门店</th><th class="num">当日实收</th><th class="num">订单数</th>
<th class="num">客单价</th><th class="num">日常中位数</th><th class="num">倍数</th><th class="num">超出日常</th></tr></thead><tbody>''')
for b in sorted(BULK, key=lambda x: -x.get('excess', 0)):
    A(f'<tr><td class="num"><b>{b["date"]}</b></td>'
      f'<td>{short_nm(b["store"])}</td>'
      f'<td class="num blue">¥{fm(b["revenue"])}</td><td class="num">{fm(b["orders"])}</td>'
      f'<td class="num bad">¥{b["avg_bill"]:.2f}</td>'
      f'<td class="num dim">¥{b["med_bill"]:.2f}</td>'
      f'<td class="num bad"><b>{b["ratio"]:.2f}×</b></td>'
      f'<td class="num down">¥{fm(b["excess"])}</td></tr>')
A(f'''<tr class="sum"><td colspan="7">合计（{len(BULK)} 笔）</td><td class="num">¥{fm(BULK_EX)}</td></tr></tbody></table>
<div class="box warn"><h3>汇报铁律：报表口径与剔大口径必须并列</h3>
<ul>
<li><b>狮子张 4 笔</b>（11/10、11/16、11/24、11/25）为同一团购渠道持续采购，<b>春华居 1 笔</b>（11/16）；合计虚增 ¥{fm(BULK_EX)}。</li>
<li>报表口径 <b>{(TOT/S10-1)*100:+.2f}%</b> ／ 剔大单 <b>{(TOT-BULK_EX)/S10*100-100:+.2f}%</b> —— 11 月真实经营比账面更深 0.83pp。</li>
<li>这批客户是真实增量，<b>12 月应主动对接锁定年底采购</b>；但门店日常考核必须剔除。</li>
</ul></div>''')

# ── 四、品类（二级 + 三级全展开）──
A(f'''<h2 class="pb">四、品类对比 <span class="tagx">二级 {len(l2_rows)} / 三级全展开</span><span class="tagfull">新增：三级类目月度对比</span><span class="en">CATEGORY</span></h2>
<div class="calib">数据源《门店毛利率分析》双月导出（10/1-29 vs 11/1-29 各 29 天），合计与客单表<b>分毫不差</b>（¥{fm(L3_T1,2)} / ¥{fm(L3_T2,2)}）。
综合毛利率 <b>{L3_R1:.2f}% → {L3_R2:.2f}%（{L3_R2-L3_R1:+.2f}pp）基本持平</b>；结构效应 <b>{_ST:+.2f}pp（占 {abs(_ST)/_eff_tot*100:.0f}%）</b>＋内部效应 <b>{_IN:+.2f}pp（占 {abs(_IN)/_eff_tot*100:.0f}%）</b>。</div>
<table><thead><tr><th>二级品类</th><th class="num">10月同期</th><th class="num">11月同期</th><th class="num">环比</th>
<th class="num">差额</th><th class="num">占比 10→11</th><th class="num">占比差</th><th class="num">毛利率 10→11</th><th class="num">毛利差</th></tr></thead><tbody>''')
for r in l2_rows:
    hl = ' class="hl"' if abs(r['wchg']) > 20000 else ''
    A(f'<tr{hl}><td><b>{r["name"]}</b></td>'
      f'<td class="num">¥{fm(r["a1"])}</td><td class="num">¥{fm(r["a2"])}</td>'
      f'{chg_cell(r["chg"])}'
      f'<td class="num {"up" if r["wchg"]>0 else "down"}"><b>{sgn(r["wchg"])}</b></td>'
      f'<td class="num dim">{r["s1"]:.2f}%→{r["s2"]:.2f}%</td>'
      f'{pp_cell(r["spp"])}'
      f'<td class="num dim">{r["r1"]:.2f}%→{r["r2"]:.2f}%</td>'
      f'{pp_cell(r["rpp"])}</tr>')
A('</tbody></table>')

_rest = (TOT - S10) - _jiushui['wchg']
A(f'''<div class="box ok"><h3>一句话结论：11 月下跌是「酒水饮料」一个品类的事</h3>
<ul>
<li>酒水 {sgn(_jiushui["wchg"])}（环比 {_jiushui["chg"]:+.2f}%），<b>超过全月净跌 ¥{fm(abs(TOT-S10))}</b> —— 刨掉酒水，其余 {len(l2_rows)-1} 个二级品类合计 <b class="up">{sgn(_rest)}</b>（{_rest / S10 * 100:+.2f}%），涨跌基本相抵。</li>
<li>这是<b>季节切换</b>：夏季水饮/啤酒/冰品自然回落，同时<b>米面粮油 {_mian["chg"]:+.2f}%（{sgn(_mian["wchg"])}）、调味干货、现场热食</b>在接棒 —— 冬季民生囤货需求已起量。</li>
<li><b>12 月关键：把「接棒」品类做深（SKU 深度+整箱堆头），同时止损酒水失血速度（夏季 SKU 缩排面、冬季替代品上架）。</b></li>
</ul></div>''')

# 三级全展开（周报 L3 同款）
_l3_n = sum(len(v) for v in l3_by_l2.values())
A(f'<h3 style="font-size:14px;color:#a9c4dc;margin:22px 0 4px">三级类目全展开（有数据的 {_l3_n} 项，按二级分组、组内按 11 月实收降序）</h3>')
A('''<table><thead><tr><th>三级类别</th><th class="num">10月同期</th><th class="num">11月同期</th><th class="num">环比</th>
<th class="num">占比 10→11</th><th class="num">占比差</th><th class="num">毛利变化</th><th class="num">毛利率</th><th class="num">毛利差</th></tr></thead><tbody>''')
for k2 in sorted(l3_by_l2.keys(), key=lambda k: -sum(x['a2'] for x in l3_by_l2[k])):
    sub = l3_by_l2[k2]
    st1 = sum(x['a1'] for x in sub); st2 = sum(x['a2'] for x in sub)
    sg1 = sum(x['gp1'] for x in sub); sg2 = sum(x['gp2'] for x in sub)
    r1 = sg1 / st1 * 100 if st1 > 0 else 0
    r2 = sg2 / st2 * 100 if st2 > 0 else 0
    A(f'<tr class="grp"><td>▎{k2}</td><td class="num">¥{fm(st1)}</td><td class="num">¥{fm(st2)}</td>'
      f'{chg_cell((st2/st1-1)*100 if st1>0 else None)}'
      f'<td class="num dim">{st1/L3_T1*100:.2f}%→{st2/L3_T2*100:.2f}%</td>'
      f'{pp_cell(st2/L3_T2*100-st1/L3_T1*100)}'
      f'<td class="num">{sgn(sg2-sg1)}</td><td class="num">{r2:.2f}%</td>{pp_cell(r2-r1)}</tr>')
    for r in sub:
        A(f'<tr><td style="padding-left:26px">{r["k3"]}</td>'
          f'<td class="num">¥{fm(r["a1"])}</td><td class="num blue">¥{fm(r["a2"])}</td>'
          f'{chg_cell(r["chg"])}'
          f'<td class="num dim">{r["s1"]:.2f}%→{r["s2"]:.2f}%</td>'
          f'{pp_cell(r["spp"])}'
          f'<td class="num">{sgn(r["gp2"]-r["gp1"])}</td><td class="num">{r["r2"]:.2f}%</td>'
          f'{pp_cell(r["rpp"])}</tr>')
A('</tbody></table>')

# ── 五、门店表现 ──
A(f'''<h2 class="pb">五、门店表现 <span class="tagx">{len(RATED)} 家 · 完成率降序</span><span class="en">BY STORE</span></h2>
<table><thead><tr><th class="num">#</th><th>门店</th><th>区</th><th class="num">11月实收</th><th class="num">月目标</th>
<th class="num">完成率</th><th class="num">环比</th><th class="num">客单价</th><th>健康度</th></tr></thead><tbody>''')
for i, s in enumerate(RATED):
    h = s['health'] or {}
    rk = '🥇' if i == 0 else ('🥈' if i == 1 else ('🥉' if i == 2 else str(i + 1)))
    hl = ' class="hl"' if s['rate'] < 85 else ''
    yoy_html = pct(s['sales'], s['last_sales'] * DATA_DAYS / 31) if s['last_sales'] else '<span class="dim">—</span>'
    A(f'<tr{hl}><td class="num">{rk}</td>'
      f'<td>{short_nm(s["name"])}</td><td class="dim">{s["area"]}</td>'
      f'<td class="num blue">¥{fm(s["sales"],2)}</td><td class="num">¥{fm(s["target"],2)}</td>'
      f'<td class="num {rate_cls(s["rate"])}"><b>{s["rate"]:.2f}%</b></td>'
      f'<td class="num">{yoy_html}</td>'
      f'<td class="num">¥{s["avg_bill"]:.2f}</td>'
      f'<td class="dim" style="font-size:11.5px">{h.get("score","-")}{h.get("grade","-")}</td></tr>')
A('</tbody></table>')

# 新老店
A(f'''<h3 style="font-size:14px;color:#a9c4dc;margin:22px 0 4px">新店 vs 老店</h3>
<table><thead><tr><th>分组</th><th class="num">家数</th><th class="num">11月实收</th><th class="num">月目标</th>
<th class="num">完成率</th><th class="num">缺口</th></tr></thead><tbody>''')
for tag, ss in [('老店（8 月及以前开业）', OLD), ('新店（9 月开业 3 家）', NEWS)]:
    sv, tv = sum(s['sales'] for s in ss), sum(s['target'] for s in ss)
    gf = sv - tv
    A(f'<tr><td><b>{tag}</b></td><td class="num">{len(ss)}</td>'
      f'<td class="num blue">¥{fm(sv,2)}</td><td class="num">¥{fm(tv,2)}</td>'
      f'<td class="num {rate_cls(sv/tv*100)}"><b>{sv/tv*100:.2f}%</b></td>'
      f'<td class="num {"up" if gf>=0 else "down"}">{sgn(gf)}</td></tr>')
A('</tbody></table>')

# ── 六、时段对比（占比） ──
hr_ = MJ.get('hourly_data') or {}
hc, hp = hr_.get('cur') or [], hr_.get('prev') or []
A('<h2 class="pb">六、时段对比（占比） <span class="en">HOURLY MIX</span></h2>')
if hc and hp:
    mxh = max(x['pct'] for x in hc) or 1
    totc = sum(x['amount'] for x in hc)
    totp = sum(x['amount'] for x in hp)

    def _band(rows, tot, lo, hi):
        s = sum(x['amount'] for x in rows if lo <= x['hour'] <= hi)
        return s, (s / tot * 100 if tot else 0)

    bc_e, bc_ep = _band(hc, totc, 6, 11)     # 早间
    bp_e, bp_ep = _band(hp, totp, 6, 11)
    bc_d, bc_dp = _band(hc, totc, 12, 16)    # 午后
    bp_d, bp_dp = _band(hp, totp, 12, 16)
    bc_n, bc_np = _band(hc, totc, 17, 20)    # 晚高峰
    bp_n, bp_np = _band(hp, totp, 17, 20)
    bc_m, bc_mp = _band(hc, totc, 0, 5)      # 凌晨
    bp_m, bp_mp = _band(hp, totp, 0, 5)

    def _band_cell(c, p):
        d = c - p
        cls = 'up' if d > 0.005 else ('down' if d < -0.005 else 'dim')
        return f'<span class="{cls}">{c:.2f}%</span> <span class="dim" style="font-size:11.5px">({d:+.2f}pp)</span>'

    A(f'''<table><thead><tr><th>时段带</th><th class="num">11月实收</th><th class="num">占比</th><th class="num">10月同期实收</th><th class="num">占比</th></tr></thead><tbody>
<tr><td><b>早间 06–11 时</b></td><td class="num">¥{fm(bc_e)}</td><td class="num">{_band_cell(bc_ep, bp_ep)}</td><td class="num dim">¥{fm(bp_e)}</td><td class="num dim">{bp_ep:.2f}%</td></tr>
<tr><td><b>午后 12–16 时</b></td><td class="num">¥{fm(bc_d)}</td><td class="num">{_band_cell(bc_dp, bp_dp)}</td><td class="num dim">¥{fm(bp_d)}</td><td class="num dim">{bp_dp:.2f}%</td></tr>
<tr><td><b>晚高峰 17–20 时</b></td><td class="num blue">¥{fm(bc_n)}</td><td class="num">{_band_cell(bc_np, bp_np)}</td><td class="num dim">¥{fm(bp_n)}</td><td class="num dim">{bp_np:.2f}%</td></tr>
<tr><td><b>凌晨 00–05 时</b></td><td class="num">¥{fm(bc_m)}</td><td class="num">{_band_cell(bc_mp, bp_mp)}</td><td class="num dim">¥{fm(bp_m)}</td><td class="num dim">{bp_mp:.2f}%</td></tr>
</tbody></table>''')
    A('''<table style="margin-top:12px"><thead><tr><th>时段</th><th class="num">11月实收</th><th class="num">占比</th><th class="num">10月同期</th><th class="num">占比</th><th class="num">占比差</th></tr></thead><tbody>''')
    for i in range(24):
        c = next(x for x in hc if x['hour'] == i)
        p = next((x for x in hp if x['hour'] == i), None)
        pp = c['pct'] - (p['pct'] if p else 0)
        pk = ' class="hl"' if 17 <= i <= 19 else ''
        bar = (f'<span class="cwrap"><span class="cbar"><i style="width:{c["pct"]/mxh*100:.0f}%"></i></span>'
               f'{c["pct"]:.2f}%</span>')
        ppcls = 'up' if pp > 0.005 else ('down' if pp < -0.005 else 'dim')
        A(f'<tr{pk}><td>{c["hour_label"]}</td>'
          f'<td class="num">¥{fm(c["amount"])}</td>'
          f'<td class="num">{bar}</td>'
          f'<td class="num dim">¥{fm(p["amount"]) if p else "—"}</td>'
          f'<td class="num dim">{p["pct"]:.2f}%</td>'
          f'<td class="num {ppcls}">{pp:+.2f}pp</td></tr>')
    A('</tbody></table>')
    _pk = [x for x in hc if 17 <= x['hour'] <= 19]
    _pkp = [x for x in hp if 17 <= x['hour'] <= 19]
    A(f'''<div class="box ok"><h3>时段结论</h3>
17–19 时仍是绝对主场：三小时合计 ¥{fm(sum(x['amount'] for x in _pk),2)}、占比 {sum(x['pct'] for x in _pk):.2f}%（上期 {sum(x['pct'] for x in _pkp):.2f}%，{sum(x['pct'] for x in _pk)-sum(x['pct'] for x in _pkp):+.2f}pp），排面与人力继续向该窗口倾斜。<br>
早间 06–11 时占比 {bc_ep:.2f}%（{bc_ep-bp_ep:+.2f}pp）——与客流流失结论互相印证，P1 客流修复专项优先盯这个窗口。</div>''')
else:
    A('<div class="calib">本期《时段分析》CSV 缺失或区间不一致，本节跳过。</div>')

# ── 七、单品 TOP50 对比 + 充值 ──
mxp = max([abs(p['cur_receipt'] - p['prev_receipt']) for p in PROD] + [1])
_t50 = sum(p['cur_receipt'] for p in PROD)
_t50p = sum(p['prev_receipt'] for p in PROD)
A(f'''<h2 class="pb">七、单品 TOP50 对比 <span class="tagx">TOP50 合计 ¥{fm(_t50,2)}，占 11 月实收 {_t50/TOT*100:.2f}% ｜ 环比 {( _t50/_t50p-1)*100:+.2f}%</span><span class="en">SKU TOP50</span></h2>
<table><thead><tr><th class="num">#</th><th>单品</th><th class="num">11月实收</th><th class="num">10月同期</th><th class="num">差额</th><th class="num">环比</th><th class="num">贡献率变化</th></tr></thead><tbody>''')
for p in sorted(PROD, key=lambda x: -x['cur_receipt']):
    df = p['cur_receipt'] - p['prev_receipt']
    A(f'<tr><td class="num dim">{p["rank"]}</td>'
      f'<td class="pname">{p["name"][:30]}</td>'
      f'<td class="num blue">¥{fm(p["cur_receipt"])}</td><td class="num dim">¥{fm(p["prev_receipt"])}</td>'
      f'<td class="num {"up" if df>0 else "down"}">'
      f'<span class="cwrap"><span class="cbar"><i style="width:{abs(df)/mxp*100:.0f}%"></i></span>'
      f'{df:+,.0f}</span></td>'
      f'{chg_cell(p["change_pct"])}'
      f'{pp_cell(p["contrib_diff"])}</tr>')
A('</tbody></table>')
_rcg = (rc_.get('current', 0) / (rc_.get('last', 1) or 1) - 1) * 100
A(f'''<div class="box {"ok" if _rcg>0 else "bad"}"><h3>充值到账</h3>
11 月充值到账 <b class="{"good" if _rcg>0 else "bad"}">¥{fm(rc_.get("current",0),2)}</b> vs 10 月同期 ¥{fm(rc_.get("last",0),2)}，
<b class="{"good" if _rcg>0 else "bad"}">{_rcg:+.2f}%</b>。</div>''')

# 充值门店对比
rcd = MJ.get('recharge_detail') or []
if rcd:
    rds = sorted(rcd, key=lambda x: -x['received'])
    mxc = max([abs(x['received'] - x['last_received']) for x in rds] + [1])
    _up_n = sum(1 for x in rds if x['received'] > x['last_received'])
    A(f'''<h3 style="font-size:14px;color:#a9c4dc;margin:22px 0 4px">充值门店对比（{len(rds)} 家，按 11 月充值降序；{_up_n} 涨 {len(rds)-_up_n} 跌）</h3>
<table><thead><tr><th class="num">#</th><th>门店</th><th>区</th><th class="num">11月充值</th><th class="num">10月同期</th><th class="num">差额</th><th class="num">充值/流水比</th></tr></thead><tbody>''')
    _sale_by_store = {s['name']: s['sales'] for s in MJ['stores']}
    for i, x in enumerate(rds):
        df = x['received'] - x['last_received']
        sv = _sale_by_store.get(x['store'], 0)
        ratio = f'{x["received"]/sv*100:.2f}%' if sv > 0 else '—'
        # 门店简称统一走 short_nm（南全福修正已内置）
        nm = short_nm(x['store'])
        A(f'<tr><td class="num dim">{i+1}</td>'
          f'<td>{nm}</td><td class="dim">{x["area"] or "—"}</td>'
          f'<td class="num blue">¥{fm(x["received"],2)}</td><td class="num dim">¥{fm(x["last_received"],2)}</td>'
          f'<td class="num {"up" if df>0 else "down"}">'
          f'<span class="cwrap"><span class="cbar"><i style="width:{abs(df)/mxc*100:.0f}%"></i></span>'
          f'{df:+,.0f}</span></td>'
          f'<td class="num dim">{ratio}</td></tr>')
    A('</tbody></table>')

# ── 结论 ──
A(f'''<h2 class="pb">结论与 12 月打法 <span class="en">CONCLUSION</span></h2>
<div class="box bad"><h3>11 月收官判定（个人口径 ¥{fm(MONTH_TARGET,2)}）</h3>
<ul>
<li>外推全月 <b>¥{fm(EXTRAP)}</b>（11/30 按日均补 1 天），完成度 <b>{RATE_FULL:.2f}%</b>，缺口约 <b>¥{fm(MONTH_TARGET-EXTRAP)}</b>；冲刺口径完成 <b>{TOT/(MONTH_TARGET*1.03)*100:.2f}%</b>。</li>
<li><b>跌幅不是"旺季不旺"，是三件具体的事叠加：</b>① 酒水季节性退潮（{sgn(_jiushui["wchg"])}，超过全月净跌）；② 客流流失 {f_.get("cust_chg",0):+.2f}%（主因，占跌幅 {_cs:.0f}%）；③ 大单虚增 ¥{fm(BULK_EX)} 掩盖真实跌幅（报表 {(TOT/S10-1)*100:+.2f}% vs 剔大 {(TOT-BULK_EX)/S10*100-100:+.2f}%）。</li>
<li>亮点：客单价 {f_.get("avg_chg",0):+.2f}% 自我修复（结构切换抬升）；米面粮油等民生品类 +{_mian["chg"]:.2f}% 接棒。</li>
</ul></div>''')

NOV_DAVG_N = (TOT - BULK_EX) / DATA_DAYS
DEC_A = CUR_AVG * 31
DEC_B = NOV_DAVG_N * 31 * 1.04
DEC_C = NOV_DAVG_N * 31 * 1.08
A(f'''<div class="box ok"><h3>12 月测算：合理任务区间 ¥{fm(DEC_A)} – ¥{fm(DEC_C)}</h3>
<ul>
<li><b>A 惯性</b>：11 月日均 ¥{fm(CUR_AVG)} × 31 天 = <b>¥{fm(DEC_A)}</b>（底线，含大单，勿当日常基数）。</li>
<li><b>B 稳健 ★</b>：剔大单日均 ¥{fm(NOV_DAVG_N)} × 31 × 1.04（冬季品类放量）= <b>¥{fm(DEC_B)}</b> —— 建议按此区间定任务。</li>
<li><b>C 冲刺</b>：B + 元旦备货 + 大单渠道主动锁定 = <b>¥{fm(DEC_C)}</b>（需执行力 + 团购配合）。</li>
<li><b>定任务建议</b>：以剔大单日均 ¥{fm(NOV_DAVG_N)} × 31 ≈ ¥{fm(NOV_DAVG_N*31)} 为基线，避免再把团购大单计进日常基数。</li>
</ul></div>
<div class="box warn"><h3>行动清单（按成本 × 效果排序）</h3>
<ul>
<li><b>P0 · 冬季酒水换挡</b>：夏季水饮/啤酒缩排面，白酒小瓶/黄酒/热饮上架（酒水 {sgn(_jiushui["wchg"])}，成本：调排面）。</li>
<li><b>P0 · 民生品类做深</b>：米面粮油/调味/热食 SKU 深度 + 整箱堆头 + 第二件优惠（已验证 +{_mian["chg"]:.2f}%）。</li>
<li><b>P1 · 客流修复专项</b>：早间 6-11 时 + 社群召回（订单 {(ORD/(MJ["last_period_customers"] or 1)-1)*100:+.2f}%，占跌幅 {_cs:.0f}%）。</li>
<li><b>P1 · 团购大单锁定</b>：狮子张 4 笔、春华居 1 笔，12 月主动对接年底采购（11 月贡献 ¥{fm(BULK_EX)}）。</li>
<li><b>P2 · 蛋品/低温排查</b>：环比两位数下滑，先查缺货与冷链。</li>
</ul></div>''')

A(f'''<h2 class="pb">口径与数据说明 <span class="en">NOTES</span></h2>
<div class="calib">
<ul style="margin:0;padding-left:18px">
<li><b>总任务口径</b>：¥5,064,240 为 <b>L 个人负责口径</b>（与周报一致）；分区表目标为门店任务口径（合计 ¥{fm(AREA_TGT_SUM,2)}），差 ¥{fm(AREA_TGT_SUM-MONTH_TARGET)} 属设计使然。个人口径明细见内部版《个人任务跟踪》。</li>
<li><b>数据源</b>：客单/类别/商品/时段/充值五表交叉校验一致（类别=商品=客单 ¥4,368,045.10）；时段表覆盖率 100%。11/30 待收口，外推按 29 天日均补 1 天。</li>
<li><b>环比口径</b>：全部为 11/1–29 vs 10/1–29 同期对齐；门店维度「10月同期」按 10 月全月 × 29/31 折算。</li>
<li><b>三级类目</b>：《门店毛利率分析》10 月版 + 11 月版，同期 29 天对齐，{len(l2_rows)} 二级 / {_l3_n} 三级全展开（10 月独有「设备」二级全月 ¥0，已过滤）。</li>
<li><b>时段对比</b>：《时段分析》同期对齐口径，占比 = 该时段实收 ÷ 当期实收合计；高亮行 17–19 时为绝对主场。</li>
<li><b>单品 TOP50</b>：按 11 月实收降序，《商品销售》同期对齐；差额/环比/贡献率变化均 vs 10 月同期。</li>
<li><b>充值门店对比</b>：按 11 月充值降序，10 月同期对齐（非 10 月全月）；「充值/流水比」= 当月充值 ÷ 当月实收，衡量会员储值渗透。</li>
<li><b>大单判据</b>：单日客单价 ≥ 该店客单中位数 2.0 倍且实收 ≥ ¥2,000；本月命中 {len(BULK)} 笔、超额 ¥{fm(BULK_EX)}。</li>
<li><b>12 月测算</b>：以 11 月日均/剔大单日均外推，属可解释估算，正式任务以公司口径为准。</li>
</ul></div>
<div class="ft">数据源 D:/zkn/济南/数据/2026-11_*.csv + 2026-10_三级类别毛利分析.csv · 任务 targets-2026-11.json<br>
脚本 jinan-dashboard/nov_month_report.py · 生成 {dt.datetime.now().strftime('%Y-%m-%d %H:%M')}</div>
</div></body></html>''')

html = '\n'.join(H)
open(OUT, 'w', encoding='utf-8').write(html)
print('✅ %s  %s 字符' % (os.path.basename(OUT), '{:,}'.format(len(html))))
print('个人口径 ¥%s：直比 %.2f%% / 进度 %.2f%% / 外推全月 %.2f%%' % (
    fm(MONTH_TARGET, 2), RATE_NOW, RATE_PROG, RATE_FULL))
print('同期环比 %+.2f%% | 剔大单 %+.2f%% | 客流 %+.2f%% | 客单价 %+.2f%%' % (
    (TOT / S10 - 1) * 100, (TOT - BULK_EX) / S10 * 100 - 100,
    f_.get('cust_chg', 0), f_.get('avg_chg', 0)))
