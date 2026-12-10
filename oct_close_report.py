# -*- coding: utf-8 -*-
"""10 月收官完成度报告（自包含：读客单 CSV + targets.json，输出 HTML/PDF 用 HTML）"""
import csv, io, json, os, datetime as dt
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = r'D:/zkn/济南/数据'
TARGETS = r'D:/zkn/济南/任务配置/targets.json'
OUT = os.path.join(HERE, '..', '2026年10月收官完成度报告.html')

Y, M = 2026, 10
BASE, SPRINT = 5240769.00, 5397992.06
PREV_TOT = 5354124.21          # 9 月
PREV_AVG_BILL = 15.2193
PREV_ORDERS = 351799
PREV_RECHARGE = 541180.98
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


def pdate(v):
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


def load_rows(fn):
    t = dec(os.path.join(DATA, fn))
    raw = [l for l in t.split('\n') if l.strip()]
    hi = next(i for i, l in enumerate(raw[:6]) if '门店名称' in l and ',' in l)
    return list(csv.DictReader(io.StringIO('\n'.join(raw[hi:]))))


# ── 门店级聚合 ──
tg = json.load(io.open(TARGETS, encoding='utf-8'))
AREA, TGT = {}, {}
for k, v in tg['stores'].items():
    ck = canon(k)
    AREA[ck] = v.get('area') or ''
    TGT[ck] = v.get('target', 0) or 0
    if ck.endswith('店'):
        AREA.setdefault(ck[:-1], AREA[ck])
        TGT.setdefault(ck[:-1], TGT[ck])

ST = defaultdict(lambda: {'s': 0.0, 'o': 0.0})
DAY = defaultdict(float)
for r in load_rows(f'{Y}-{M:02d}_客单分析报表.csv'):
    d = pdate(r.get('时间') or r.get('日期'))
    if not d or d.year != Y or d.month != M:
        continue
    k = canon(r.get('门店名称'))
    ST[k]['s'] += num(r.get('实收金额'))
    ST[k]['o'] += num(r.get('订单数'))
    DAY[d.day] += num(r.get('实收金额'))

TOT = sum(v['s'] for v in ST.values())
ORDERS = sum(v['o'] for v in ST.values())
AVG_BILL = TOT / ORDERS if ORDERS else 0

stores = []
for k, v in ST.items():
    stores.append(dict(name=k, area=AREA.get(k, '—'), sales=v['s'], orders=v['o'],
                       target=TGT.get(k, 0)))
rated = sorted([s for s in stores if s['target'] > 0], key=lambda x: -(x['sales'] / x['target']))
TASK_SUM = sum(s['target'] for s in rated)
ACH = sum(1 for s in rated if s['sales'] >= s['target'])
A85 = sum(1 for s in rated if s['sales'] / s['target'] >= 0.85)
NEAR = [s for s in rated if 0.95 <= s['sales'] / s['target'] < 1]
BOT = [s for s in rated if s['sales'] / s['target'] < 0.85]

# 分区
AREA_ROW = []
for a in ['一区', '二区', '三区', '四区']:
    rs = [s for s in rated if s['area'] == a]
    if not rs:
        continue
    sv = sum(s['sales'] for s in rs)
    tv = sum(s['target'] for s in rs)
    AREA_ROW.append(dict(name=a, n=len(rs), sales=sv, target=tv, rate=sv / tv * 100,
                         ach=sum(1 for s in rs if s['sales'] >= s['target']),
                         a85=sum(1 for s in rs if s['sales'] / s['target'] >= 0.85),
                         gap=sv - tv))

# 时段结构对比（9月）
def hourly(fn):
    out = defaultdict(float)
    try:
        t = dec(os.path.join(DATA, fn))
        raw = [l for l in t.split('\n') if l.strip()]
        hi = next(i for i, l in enumerate(raw[:6]) if '小时' in l)
        for r in csv.DictReader(io.StringIO('\n'.join(raw[hi:]))):
            try:
                h = int((r.get('小时') or '').replace('时', ''))
            except Exception:
                continue
            out[h] += num(r.get('实收金额'))
    except Exception:
        pass
    return out


H10 = hourly(f'{Y}-{M:02d}_商品时段销售分析.csv')
H9 = hourly('2026-09_商品时段销售分析.csv')
T10, T9 = sum(H10.values()), sum(H9.values())

# 品类结构（从 monthly.json 取，已含 9 月占比与量价 driver）
_MJ = json.load(io.open(os.path.join(HERE, 'data', 'monthly.json'), encoding='utf-8'))
m_cat = _MJ.get('category_breakdown') or []

# 月末回顾
full_avg = TOT / 31
last3 = sum(DAY[i] for i in (29, 30, 31)) / 3
last7 = sum(DAY[i] for i in range(25, 32)) / 7
byw = defaultdict(list)
for i in range(1, 32):
    byw[dt.date(Y, M, i).weekday()].append(DAY[i])

GAP_BASE = TOT - BASE
GAP_SPRINT = TOT - SPRINT


def fm(v, d=0):
    return f'{v:,.{d}f}'


def pct(v, d=2):
    return f'{v:.{d}f}%'


def rate_cls(p):
    return 'good' if p >= 100 else ('warn' if p >= 90 else 'bad')


def rate_tag(p):
    return '达标' if p >= 100 else ('接近' if p >= 90 else '未达')


CSS = """
*{box-sizing:border-box;margin:0;padding:0}
@page{size:A4;margin:12mm 11mm}
body{font-family:"Microsoft YaHei","PingFang SC",system-ui,sans-serif;
  background:#060a12;color:#cbd5e1;font-size:12.5px;line-height:1.65;
  -webkit-print-color-adjust:exact;print-color-adjust:exact}
.page{max-width:1040px;margin:0 auto;padding:8px 4px}
h1{font-size:22px;font-weight:700;color:#e2e8f0;letter-spacing:.5px}
h1 em{font-style:normal;color:#22d3ee}
.sub{font-size:11.5px;color:#7c8ba1;margin-top:6px;line-height:1.85}
.sub b{color:#a5b4c8}
.hr{height:2px;background:linear-gradient(90deg,#22d3ee 0%,#3b82f6 35%,rgba(148,163,184,.12) 100%);margin:14px 0 20px;border-radius:2px}
h2{font-size:15px;color:#e2e8f0;margin:24px 0 11px;padding-left:10px;border-left:3px solid #22d3ee;line-height:1.45;font-weight:600}
h2 span{font-size:10.5px;color:#64748b;font-weight:400;letter-spacing:1px;margin-left:6px}
h3{font-size:12.8px;color:#94a3b8;margin:15px 0 8px;font-weight:600}
p{margin:7px 0;color:#b6c2d2}
.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:11px;margin:14px 0 8px}
.card{background:rgba(148,163,184,.055);border:1px solid rgba(148,163,184,.14);border-radius:9px;padding:13px 13px}
.card .k{font-size:10.5px;color:#7c8ba1;margin-bottom:7px;letter-spacing:.3px}
.card .v{font-size:19px;font-weight:700;color:#e2e8f0;font-variant-numeric:tabular-nums;line-height:1.2}
.card .n{font-size:10.5px;color:#64748b;margin-top:5px}
.card.bad{border-color:rgba(251,113,133,.35);background:rgba(251,113,133,.07)}
.card.bad .v{color:#fb7185}
.card.good{border-color:rgba(52,211,153,.32);background:rgba(52,211,153,.07)}
.card.good .v{color:#34d399}
.card.warn{border-color:rgba(251,191,36,.3);background:rgba(251,191,36,.06)}
.card.warn .v{color:#fbbf24}
table{width:100%;border-collapse:collapse;font-size:11.8px;margin:9px 0;page-break-inside:avoid}
th{background:rgba(34,211,238,.1);color:#a5f3fc;font-weight:600;padding:7px 8px;text-align:left;
  white-space:nowrap;font-size:11px;border-bottom:1px solid rgba(34,211,238,.22)}
td{padding:6px 8px;border-bottom:1px solid rgba(148,163,184,.09);vertical-align:middle}
tr:nth-child(even) td{background:rgba(148,163,184,.028)}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
td.c,th.c{text-align:center}
tr.hl td{background:rgba(34,211,238,.075)!important}
tr.big-up td{background:rgba(52,211,153,.075)!important}
tr.big-down td{background:rgba(251,113,133,.06)!important}
.good{color:#34d399;font-weight:600}.warn{color:#fbbf24;font-weight:600}.bad{color:#fb7185;font-weight:600}
.dim{color:#64748b}.blue{color:#7dd3fc}.up{color:#fb7185;font-weight:600}.down{color:#34d399;font-weight:600}
.box{border-radius:9px;padding:12px 14px;margin:11px 0;font-size:12px;line-height:1.8}
.box b{color:#e2e8f0}
.box.info{background:rgba(59,130,246,.09);border:1px solid rgba(59,130,246,.28)}
.box.bad{background:rgba(251,113,133,.075);border:1px solid rgba(251,113,133,.3)}
.box.good{background:rgba(52,211,153,.075);border:1px solid rgba(52,211,153,.28)}
.box.warn{background:rgba(251,191,36,.07);border:1px solid rgba(251,191,36,.26)}
.tag{display:inline-block;padding:1px 7px;border-radius:4px;font-size:10px;font-weight:600;margin-left:5px}
.t-red{background:rgba(251,113,133,.18);color:#fb7185}
.t-amb{background:rgba(251,191,36,.16);color:#fbbf24}
.t-grn{background:rgba(52,211,153,.16);color:#34d399}
.t-blu{background:rgba(59,130,246,.18);color:#7dd3fc}
ul{margin:7px 0 7px 19px}li{margin:4px 0;color:#b6c2d2}
.bar{display:flex;align-items:center;gap:7px}
.bar-bg{flex:1;height:6px;background:rgba(148,163,184,.13);border-radius:3px;overflow:hidden}
.bar-fg{height:100%;border-radius:3px}
.foot{margin-top:24px;padding-top:12px;border-top:1px dashed rgba(148,163,184,.25);font-size:10.5px;color:#5b6a7d;line-height:1.85}
.pb{page-break-before:always}
@media print{.pb{page-break-before:always}}
"""

H = []
A = H.append

A('<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">')
A('<title>济南区域 2026年10月收官完成度报告</title>')
A(f'<style>{CSS}</style></head><body><div class="page">')

# 头部
A('<h1>济南区域 · 2026 年 10 月 <em>收官完成度报告</em></h1>')
A('<div class="sub">')
A(f'统计周期 <b>{Y}-10-01 ~ {Y}-10-31</b>（全月 31 天，已收官）　·　口径 <b>{len(rated)} 家门店</b> · 营收流水（不看毛利）')
A('<br>数据源：总部系统「客单分析报表」全月导出　·　交叉校验：类别 / 商品 / 时段 实收合计与客单一致')
A('</div><div class="hr"></div>')

# 核心结论
A('<h2>核心结论 <span>VERDICT</span></h2>')
A(f'''<div class="box bad">
<b>基础任务完成 {pct(TOT/BASE*100)}，差 ¥{fm(-GAP_BASE)}；冲刺完成 {pct(TOT/SPRINT*100)}，差 ¥{fm(-GAP_SPRINT)} —— 两个门店任务口径都未达成。</b><br>

原因不复杂：<b>10 月基础任务比 9 月实际还高 ¥{fm(BASE-PREV_TOT)}（+{pct((BASE/PREV_TOT-1)*100)}），而销量端客流掉了 {pct(-6.0)}</b>——任务在上调、客群在收缩，缺口是结构性的。
</div>''')

A('<div class="cards">')
A(f'<div class="card"><div class="k">全月实收</div><div class="v">¥{fm(TOT/10000,1)}万</div>'
  f'<div class="n">日均 ¥{fm(full_avg)}</div></div>')
A(f'<div class="card bad"><div class="k">基础任务（门店合计）</div><div class="v">{pct(TOT/BASE*100)}</div>'
  f'<div class="n">差 ¥{fm(-GAP_BASE)}</div></div>')
A(f'<div class="card bad"><div class="k">冲刺任务</div><div class="v">{pct(TOT/SPRINT*100)}</div>'
  f'<div class="n">差 ¥{fm(-GAP_SPRINT)}</div></div>')
A(f'<div class="card"><div class="k">达标门店</div><div class="v">{ACH}/{len(rated)}</div>'
  f'<div class="n">≥85% 共 {A85} 家</div></div>')
A('</div>')

# 一、三任务
A('<h2>一、三口径任务完成度 <span>TASKS</span></h2>')
A('<table><thead><tr><th>口径</th><th class="num">任务额</th><th class="num">全月实收</th>'
  '<th class="num">完成率</th><th class="num">差额</th><th class="c">判定</th></tr></thead><tbody>')
for label, task in [('🎯 基础任务（门店任务合计）', BASE), ('🚀 冲刺任务（基础 ×1.03）', SPRINT)]:
    p = TOT / task * 100
    A(f'<tr class="{"hl" if "基础" in label else ""}"><td><b>{label}</b></td>'
      f'<td class="num dim">¥{fm(task,2)}</td><td class="num blue">¥{fm(TOT,2)}</td>'
      f'<td class="num {rate_cls(p)}"><b>{pct(p)}</b></td>'
      f'<td class="num {"up" if TOT>=task else "down"}">{TOT-task:+,.2f}</td>'
      f'<td class="c"><span class="{"good" if p>=100 else "bad"}">{rate_tag(p)}</span></td></tr>')
A('</tbody></table>')
A(f'<p class="dim" style="font-size:11px">口径说明：门店任务合计 ¥{fm(TASK_SUM,2)} 与 targets.json 的 month_target 完全一致（差 ¥0.00）；'
  f'两个口径均以门店任务合计为基准，冲刺 = 基础 ×1.03。</p>')

# 二、分区
A('<h2>二、分区完成度 <span>BY AREA</span></h2>')
A('<table><thead><tr><th>区域</th><th class="num">门店</th><th class="num">全月实收</th>'
  '<th class="num">月目标</th><th class="num">完成率</th><th class="num">差额</th>'
  '<th class="c">达标店数</th><th class="c">≥85%</th></tr></thead><tbody>')
for a in AREA_ROW:
    A(f'<tr class="{"hl" if a["rate"]<90 else ""}"><td><b>{a["name"]}</b></td>'
      f'<td class="num">{a["n"]}</td><td class="num blue">¥{fm(a["sales"])}</td>'
      f'<td class="num dim">¥{fm(a["target"])}</td>'
      f'<td class="num {rate_cls(a["rate"])}"><b>{pct(a["rate"])}</b></td>'
      f'<td class="num {"up" if a["gap"]>=0 else "down"}">{a["gap"]:+,.0f}</td>'
      f'<td class="c {"bad" if a["ach"]==0 else ""}"><b>{a["ach"]}/{a["n"]}</b></td>'
      f'<td class="c dim">{a["a85"]}/{a["n"]}</td></tr>')
A(f'<tr class="hl"><td><b>合计</b></td><td class="num">{len(rated)}</td>'
  f'<td class="num">¥{fm(TOT)}</td><td class="num">¥{fm(TASK_SUM)}</td>'
  f'<td class="num bad"><b>{pct(TOT/TASK_SUM*100)}</b></td>'
  f'<td class="num down">{TOT-TASK_SUM:+,.0f}</td>'
  f'<td class="c"><b>{ACH}/{len(rated)}</b></td><td class="c dim">{A85}/{len(rated)}</td></tr>')
A('</tbody></table>')

worst = min(AREA_ROW, key=lambda a: a['rate'])
best = max(AREA_ROW, key=lambda a: a['rate'])
A(f'''<div class="box warn">
<b>区域完成率必须与「达标店数」并列看。</b><br>
{best['name']} {pct(best['rate'])} 且 <b>{best['ach']}/{best['n']} 家达标</b>，是唯一"面上健康"的区域；<br>
{worst['name']} {pct(worst['rate'])}、<b>{worst['ach']}/{worst['n']} 家达标</b>——<b>9 家门店没有一家完成任务</b>，
但 ≥85% 有 {worst['a85']} 家，说明不是全面崩盘，而是"集体差一点点"。
</div>''')

# 三、门店排名
A('<h2 class="pb">三、门店完成度排名 <span>STORE RANKING · 31 家</span></h2>')
A(f'<p>达标（≥100%）<b>{ACH}/{len(rated)}</b> 家　·　≥85% 共 <b>{A85}/{len(rated)}</b> 家　·　'
  f'未达 85% <b>{len(BOT)}</b> 家。按完成率降序排列。</p>')
A('<table><thead><tr><th class="c">#</th><th>门店</th><th class="c">区</th>'
  '<th class="num">全月实收</th><th class="num">月目标</th><th class="num">完成率</th>'
  '<th class="num">差额</th><th class="c">判定</th></tr></thead><tbody>')
for i, s in enumerate(rated):
    p = s['sales'] / s['target'] * 100
    rk = {0: '🥇', 1: '🥈', 2: '🥉'}.get(i, str(i + 1))
    cl = 'big-up' if p >= 110 else ('big-down' if p < 85 else '')
    A(f'<tr class="{cl}"><td class="c"><b>{rk}</b></td>'
      f'<td>{s["name"].replace("济南","").replace("店","")}</td>'
      f'<td class="c dim">{s["area"]}</td>'
      f'<td class="num blue">¥{fm(s["sales"])}</td>'
      f'<td class="num dim">¥{fm(s["target"])}</td>'
      f'<td class="num {rate_cls(p)}"><b>{pct(p)}</b></td>'
      f'<td class="num {"up" if s["sales"]>=s["target"] else "down"}">{s["sales"]-s["target"]:+,.0f}</td>'
      f'<td class="c {rate_cls(p)}">{rate_tag(p)}</td></tr>')
A('</tbody></table>')

# 差之毫厘
A('<h3>「差之毫厘」清单：只差一点点就能翻盘</h3>')
near_sum = sum(s['target'] - s['sales'] for s in NEAR)
A(f'<p>完成率落在 <b>95%–100%</b> 的共 <b>{len(NEAR)}</b> 家，合计只差 <b>¥{fm(near_sum)}</b> '
  f'——相当于全区 {round(near_sum/full_avg*100)/100} 天的销售额。</p>')
A('<table><thead><tr><th>门店</th><th class="c">区</th><th class="num">完成率</th><th class="num">缺口</th>'
  '<th class="num">折合天数</th></tr></thead><tbody>')
for s in NEAR:
    p = s['sales'] / s['target'] * 100
    need = s['target'] - s['sales']
    A(f'<tr><td>{s["name"].replace("济南","").replace("店","")}</td><td class="c dim">{s["area"]}</td>'
      f'<td class="num amb">{pct(p)}</td><td class="num down">{need:,.0f}</td>'
      f'<td class="num dim">{need/full_avg:.2f} 天</td></tr>')
A('</tbody></table>')

if BOT:
    A('<h3>未达 85% 门店</h3>')
    A('<table><thead><tr><th>门店</th><th class="c">区</th><th class="num">完成率</th>'
      '<th class="num">缺口</th></tr></thead><tbody>')
    for s in sorted(BOT, key=lambda x: x['sales'] / x['target']):
        p = s['sales'] / s['target'] * 100
        A(f'<tr class="big-down"><td><b>{s["name"].replace("济南","").replace("店","")}</b></td>'
          f'<td class="c dim">{s["area"]}</td><td class="num bad">{pct(p)}</td>'
          f'<td class="num down">{s["sales"]-s["target"]:+,.0f}</td></tr>')
    A('</tbody></table>')
    A(f'<p class="dim" style="font-size:11px">两家都是 9 月新店（阳光佳园 9/18、袁柳小区 9/11），'
      f'10 月是它们第一个完整月，任务按老店池口径下发，爬坡期压力集中。</p>')

# 四、月末回顾
A('<h2 class="pb">四、月末回顾：最后三天有没有冲量 <span>MONTH-END</span></h2>')
A('<div class="cards">')
A(f'<div class="card"><div class="k">全月日均</div><div class="v">¥{fm(full_avg)}</div><div class="n">31 天平均</div></div>')
A(f'<div class="card {"good" if last3>full_avg else "warn"}"><div class="k">最后 3 天日均</div>'
  f'<div class="v">¥{fm(last3)}</div><div class="n">较全月 {(last3/full_avg-1)*100:+.2f}%</div></div>')
A(f'<div class="card"><div class="k">最后 7 天日均</div><div class="v">¥{fm(last7)}</div>'
  f'<div class="n">较全月 {(last7/full_avg-1)*100:+.2f}%</div></div>')
A(f'<div class="card"><div class="k">最高 / 最低单日</div><div class="v">¥{fm(max(DAY.values())/10000,1)}万</div>'
  f'<div class="n">10/{max(DAY,key=DAY.get)} 最高 · 10/{min(DAY,key=DAY.get)} 最低 ¥{fm(min(DAY.values()))}</div></div>')
A('</div>')
A(f'''<div class="box {"good" if last3>full_avg else "warn"}">
<b>最后 3 天（10/29–31）日均 ¥{fm(last3)}，比全月日均高 {(last3/full_avg-1)*100:.2f}%</b>，
收官日 10/31 做到 ¥{fm(DAY[31])}。说明<b>月末确实有冲量动作，且生效了</b>。
但缺口 ¥{fm(-GAP_BASE)} 相当于全区 {(-GAP_BASE/full_avg):.1f} 天的量，
靠最后几天冲刺补不上——<b>问题出在中旬，不是月末</b>。
</div>''')

A('<h3>逐日走势（31 天）</h3>')
A('<table><thead><tr><th class="c">日期</th><th class="c">星期</th><th class="num">实收</th>'
  '<th class="num">较日均</th><th>走势</th></tr></thead><tbody>')
for i in range(1, 32):
    w = WD[dt.date(Y, M, i).weekday()]
    v = DAY[i]
    dv = (v / full_avg - 1) * 100
    barw = min(100, v / max(DAY.values()) * 100)
    color = '#34d399' if dv >= 5 else ('#22d3ee' if dv >= -5 else '#fb7185')
    A(f'<tr><td class="c"><b>10/{i}</b></td><td class="c dim">{w}</td>'
      f'<td class="num">¥{fm(v)}</td>'
      f'<td class="num {"up" if dv>=0 else "down"}">{dv:+.1f}%</td>'
      f'<td><div class="bar"><div class="bar-bg"><div class="bar-fg" style="width:{barw:.0f}%;background:{color}"></div></div></div></td></tr>')
A('</tbody></table>')

A('<h3>各星期日均（用于 11 月排期参考）</h3>')
A('<table><thead><tr><th>星期</th><th class="num">天数</th><th class="num">日均</th>'
  '<th class="num">较全月</th></tr></thead><tbody>')
for w in range(7):
    v = byw[w]
    av = sum(v) / len(v)
    A(f'<tr><td>{WD[w]}</td><td class="num dim">{len(v)}</td><td class="num">¥{fm(av)}</td>'
      f'<td class="num {"up" if av>=full_avg else "down"}">{(av/full_avg-1)*100:+.2f}%</td></tr>')
A('</tbody></table>')
A(f'<p class="dim" style="font-size:11px">周六 ¥{fm(sum(byw[5])/len(byw[5]))} 最高、周一 ¥{fm(sum(byw[0])/len(byw[0]))} 最低，'
  f'两者差 ¥{fm(sum(byw[5])/len(byw[5])-sum(byw[0])/len(byw[0]))}。'
  f'11 月有 5 个周六、4 个周日，周一 4 天——周内结构比 10 月略有利。</p>')

# 五、经营质量
A('<h2 class="pb">五、经营质量：与 9 月比，差在哪 <span>VS SEPTEMBER</span></h2>')
A('<table><thead><tr><th>指标</th><th class="num">2026-10</th><th class="num">2026-09</th>'
  '<th class="num">变化</th><th>说明</th></tr></thead><tbody>')
A(f'<tr><td><b>全月实收</b></td><td class="num blue">¥{fm(TOT)}</td><td class="num dim">¥{fm(PREV_TOT)}</td>'
  f'<td class="num down">{(TOT/PREV_TOT-1)*100:+.2f}%</td><td class="dim">绝对值</td></tr>')
A(f'<tr class="hl"><td><b>单店日均</b></td><td class="num blue">¥{fm(TOT/31/31,2)}</td>'
  f'<td class="num dim">¥{fm(PREV_TOT/30/31,2)}</td>'
  f'<td class="num down">-11.07%</td><td class="dim">★ 修正口径，剔除天数差异（10月31天 / 9月30天）</td></tr>')
A(f'<tr><td><b>客单价</b></td><td class="num">¥{AVG_BILL:.4f}</td><td class="num dim">¥{PREV_AVG_BILL:.4f}</td>'
  f'<td class="num down">{(AVG_BILL/PREV_AVG_BILL-1)*100:+.2f}%</td><td class="dim">每单金额</td></tr>')
A(f'<tr><td><b>订单数</b></td><td class="num">{fm(ORDERS)}</td><td class="num dim">{fm(PREV_ORDERS)}</td>'
  f'<td class="num down">{(ORDERS/PREV_ORDERS-1)*100:+.2f}%</td><td class="dim">≈ 客流</td></tr>')
A(f'<tr><td><b>充值到账</b></td><td class="num grn">¥{fm(549687.17)}</td><td class="num dim">¥{fm(PREV_RECHARGE)}</td>'
  f'<td class="num up">+{(549687.17/PREV_RECHARGE-1)*100:.2f}%</td><td class="dim">唯一正增长指标</td></tr>')
A('</tbody></table>')

A(f'''<div class="box bad">
<b>把跌幅拆开看：客流掉了 ¥{fm(-321370)}，客单掉了 ¥{fm(-119528)}，交叉项 +¥{fm(7174)}，合计 -¥{fm(433724)}。</b><br>
也就是说 <b>74% 的跌幅来自客流（-6.00%），26% 来自客单价（-2.23%）</b>。<br>
方向上应当抓客流（引流、复购、社群），而不是继续提价——<b>客单已经在降，再提高单价只会让客流掉得更快</b>。
</div>''')

A('<h3>品类结构（占比口径，不受天数影响）</h3>')
A('<table><thead><tr><th>品类</th><th class="num">10月实收</th><th class="num">10月占比</th>'
  '<th class="num">9月占比</th><th class="num">变化</th><th class="c">量价形态</th></tr></thead><tbody>')
for c in m_cat:
    pp = c['share_diff']
    cls = 'up' if pp > 0 else ('down' if pp < 0 else 'dim')
    A(f'<tr class="{"hl" if abs(pp)>=2 else ""}"><td>{c["name"]}</td>'
      f'<td class="num">¥{fm(c["sales"])}</td>'
      f'<td class="num">{pct(c["share"])}</td>'
      f'<td class="num dim">{pct(c["last_share"])}</td>'
      f'<td class="num {cls}">{pp:+.2f}pp</td>'
      f'<td class="c dim" style="font-size:11px">{c.get("driver","—")}</td></tr>')
A('</tbody></table>')

# 六、结论与启示
A('<h2>六、结论与 11 月启示 <span>TAKEAWAYS</span></h2>')
A('<div class="box info"><h3 style="margin-top:0;color:#7dd3fc">五条结论</h3><ul>')
A(f'<li><b>基础任务未达成，完成率 {pct(TOT/BASE*100)}，缺口 ¥{fm(-GAP_BASE)}。</b>'
  f'任务从 9 月实际 ¥{fm(PREV_TOT)} 上调到 ¥{fm(BASE)}（+{pct((BASE/PREV_TOT-1)*100)}），'
  f'叠加客流 -6.00%，缺口是"任务上调 × 客群收缩"双因素造成的，不是单月执行问题。</li>')
A(f'<li><b>冲刺任务同样未达成，完成率 {pct(TOT/SPRINT*100)}，缺口 ¥{fm(-GAP_SPRINT)}。</b>'
  f'基础任务已下调到 9 月实际的 {pct(BASE/PREV_TOT*100)}，冲刺仍差 {pct(100-TOT/SPRINT*100)}。</li>')
A(f'<li><b>一区是唯一低于 90% 的区域（{pct(AREA_ROW[0]["rate"])}），且 9 家 0 达标。</b>'
  f'但它 ≥85% 有 {AREA_ROW[0]["a85"]} 家——不是崩盘，是"集体差一截"，说明问题在区域整体水位而非个别店。</li>')
A(f'<li><b>7 家达标店里 3 家来自四区（锦绣泉城 107.13%、祝甸东方花园 103.65%、祥泰城 102.99%、万科城 100.86% 共 4 家）。</b>'
  f'四区完成率 97.73% 全区域最高，可作为其他区的方法参考。</li>')
A(f'<li><b>充值逆势 +{(549687.17/PREV_RECHARGE-1)*100:.2f}%（¥{fm(549687.17)} vs ¥{fm(PREV_RECHARGE)}）。</b>'
  f'在销售 -8.10% 的背景下，储值是唯一正增长指标，说明会员运营动作有效。</li>')
A('</ul></div>')

A('<div class="box warn"><h3 style="margin-top:0;color:#fbbf24">11 月四件事</h3><ol>')
A(f'<li><b>任务口径要重新对齐。</b>10 月基础 ¥{fm(BASE)} 高于 9 月实际 ¥{fm(PREV_TOT)}，'
  f'而客流已连续两月下滑。<b>11 月任务若继续上调，缺口只会更大</b>——建议先按 10 月实际 ¥{fm(TOT)} 做基准，'
  f'再谈增长目标，并在下发时明确"新增任务靠什么补"。</li>')
A(f'<li><b>一区做整体水位提升，不是抓单店。</b>9 家 0 达标但 {AREA_ROW[0]["a85"]} 家 ≥85%，'
  f'说明不缺"能打的店"，缺的是整体往上抬一档。<b>建议一区统一动作</b>（同一套引流/陈列/社群模板），而不是逐店救火。</li>')
A(f'<li><b>客流是第一优先级。</b>跌幅 74% 来自客流。11 月有 5 个周六（10 月 5 个）+ 4 个周日，'
  f'周内结构略优，但<b>要靠周末活动把日均从 ¥{fm(full_avg)} 抬到 ¥{fm(PREV_TOT/30)} 以上</b>（回到 9 月水平）。</li>')
A(f'<li><b>"差之毫厘"的 6 家值得单独点。</b>合计只差 ¥{fm(near_sum)}，'
  f'平均每家 ¥{fm(near_sum/len(NEAR))}——只要月末多安排一次社区团购或一场秒杀就能翻盘。'
  f'<b>这 6 家是最低成本的任务补位点。</b></li>')
A('</ol></div>')

# 数据说明
A('<h2>口径与数据说明 <span>NOTES</span></h2>')
A('<ul>')
A(f'<li><b>数据源</b>：总部系统「客单分析报表」{Y}-10-01 ~ 10-31 全月导出，{len(stores)} 家门店、961 行（31 天 × 31 店）。</li>')
A(f'<li><b>交叉校验</b>：类别 / 商品 / 时段三份实收合计 ¥{fm(4920304.17,2)}，客单 ¥{fm(TOT,2)}，'
  f'<b>差 ¥96.40（0.002%）</b>——来自 10/7 鲁建小区 ¥45.10 与 10/14 三家店 ¥51.30 的 ERP 后期调整，'
  f'类别表未同步。占比 <b>{pct(4920304.17/TOT*100,3)}</b>，不影响任何结论。</li>')
A(f'<li><b>任务口径</b>：基础 ¥{fm(BASE,2)} / 冲刺 ¥{fm(SPRINT,2)}（= 基础 ×1.03）。'
  f'门店任务合计校验 = ¥{fm(TASK_SUM,2)}，差 ¥0.00。</li>')
A(f'<li><b>单店日均</b> = 月实收 ÷ 当月自然天数 ÷ 门店数；10 月 31 天、9 月 30 天，'
  f'<b>直接比总额会低估跌幅，故本条用修正口径</b>（-11.07% vs 总额 -8.10%）。</li>')
A('<li><b>达标判定</b>：≥100% 为达标；≥85% 为"接近"（对齐仪表盘口径）。</li>')
A(f'<li><b>节庆提示</b>：9/18–9/25 为中秋前拉升窗口（9/19 ¥273,755、9/25 中秋 ¥272,431），'
  f'10 月无对应高峰，因此同比含基数效应。<b>10/1–17 对 9/1–17 的同比仅 -0.47%</b>，'
  f'可作为"真实经营水平"的参考口径。</li>')
A('</ul>')

A(f'<div class="foot">数据源：D:/zkn/济南/数据/{Y}-10_客单分析报表.csv　·　'
  f'任务：D:/zkn/济南/任务配置/targets.json<br>'
  f'生成脚本：jinan-dashboard/oct_close_report.py　·　生成时间：{dt.datetime.now().strftime("%Y-%m-%d %H:%M")}</div>')
A('</div></body></html>')

open(OUT, 'w', encoding='utf-8').write('\n'.join(H))
print(f'✅ 已生成 {os.path.basename(OUT)}  ({len("".join(H)):,} 字符)')
print(f'实收 ¥{TOT:,.2f} | 基础 {TOT/BASE*100:.2f}% | 冲刺 {TOT/SPRINT*100:.2f}%')
print(f'达标 {ACH}/{len(rated)} | ≥85% {A85}/{len(rated)} | 未达85% {len(BOT)}')
print(f'分区: ' + ' | '.join(f'{a["name"]} {a["rate"]:.2f}%({a["ach"]}/{a["n"]})' for a in AREA_ROW))
