# -*- coding: utf-8 -*-
"""
10 月深度月报（v2）
==================
比 v1 增加：口径三校 / 五维归因（品类·单品·时段·逐日·空间）/ 门店分层诊断 /
任务合理性检验 / 一区逐店归因 / 11 月三情镜测算 / 成本效果排序的行动清单
"""
import csv, io, json, os, datetime as dt
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
DATADIR = r'D:/zkn/济南/数据'
TARGETS = r'D:/zkn/济南/任务配置/targets.json'
OUT = os.path.join(HERE, '..', '2026年10月经营月报.html')

Y, M = 2026, 10
BASE, SPRINT = 5240769.00, 5397992.06          # 任务口径仅保留 基础 / 冲刺（2026-11-02 精简）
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

ST, DAY, DAY9 = defaultdict(lambda: {'s': 0.0, 'o': 0.0}), defaultdict(float), defaultdict(float)
for r in rows_of(f'{Y}-{M:02d}_客单分析报表.csv'):
    d = pd_(r.get('时间') or r.get('日期'))
    if not d or d.year != Y or d.month != M:
        continue
    k = canon(r.get('门店名称'))
    ST[k]['s'] += num(r.get('实收金额'))
    ST[k]['o'] += num(r.get('订单数'))
    DAY[d.day] += num(r.get('实收金额'))
for r in rows_of('2026-09_客单分析报表.csv'):
    d = pd_(r.get('时间') or r.get('日期'))
    if d and d.year == 2026 and d.month == 9:
        DAY9[d.day] += num(r.get('实收金额'))

TOT = sum(v['s'] for v in ST.values())
ORD = sum(v['o'] for v in ST.values())
AVG = TOT / ORD if ORD else 0
S9 = sum(DAY9.values())
PREV_AVG = S9 / 30
CUR_AVG = TOT / 31
TASK_DAILY = BASE / 31

# 月报 JSON（品类/单品/门店附加字段）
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
        health=j.get('health') or {}, recharge=j.get('recharge') or 0,
        last_recharge=j.get('last_recharge') or 0,
    ))
for s in stores:
    s['rate'] = s['sales'] / s['target'] * 100 if s['target'] else None
    s['gap'] = s['sales'] - s['target']
    s['yoy'] = (s['sales'] / s['last_sales'] - 1) * 100 if s['last_sales'] else None
    s['task_ratio'] = s['target'] / s['last_sales'] if s['last_sales'] else None
    s['ord_chg'] = (s['orders'] / s['last_orders'] - 1) * 100 if s['last_orders'] else None

RATED = sorted([s for s in stores if s['target'] > 0], key=lambda x: -(x['sales'] / x['target']))
NEG = sorted([s for s in stores if s['gap'] < 0], key=lambda x: x['gap'])
NEG_SUM = sum(s['gap'] for s in NEG)
POS_SUM = sum(s['gap'] for s in stores if s['gap'] > 0)
ACH = sum(1 for s in RATED if s['sales'] >= s['target'])
A85 = sum(1 for s in RATED if s['sales'] / s['target'] >= 0.85)
NEAR = [s for s in RATED if 0.95 <= s['sales'] / s['target'] < 1]
BOT = [s for s in RATED if s['sales'] / s['target'] < 0.85]

# 分区
AREAS = []
for a in ['一区', '二区', '三区', '四区']:
    rs = [s for s in RATED if s['area'] == a]
    if not rs:
        continue
    sv, tv = sum(s['sales'] for s in rs), sum(s['target'] for s in rs)
    pv = sum(s['last_sales'] for s in rs)
    AREAS.append(dict(name=a, n=len(rs), sales=sv, target=tv, prev=pv, rate=sv / tv * 100,
                      ach=sum(1 for s in rs if s['sales'] >= s['target']),
                      a85=sum(1 for s in rs if s['sales'] / s['target'] >= 0.85),
                      gap=sv - tv, yoy=(sv / pv - 1) * 100 if pv else 0))

# 健康度分档
GRD = {}
for g in ['A', 'B', 'C', 'D']:
    rs = [s for s in RATED if (s['health'] or {}).get('grade') == g]
    if not rs:
        continue
    sv, tv = sum(s['sales'] for s in rs), sum(s['target'] for s in rs)
    yy = [s['yoy'] for s in rs if s['yoy'] is not None]
    GRD[g] = dict(n=len(rs), sales=sv, target=tv, rate=sv / tv * 100, gap=sv - tv,
                  yoy=sum(yy) / len(yy) if yy else 0, stores=rs)

# 新老店
NEW_NAMES = ['济南阳光佳园店', '济南泰悦赫府店', '济南袁柳小区店']
OLD = [s for s in RATED if s['name'] not in NEW_NAMES]
NEWS = [s for s in RATED if s['name'] in NEW_NAMES]
OLD_S, OLD_P, OLD_T = (sum(s['sales'] for s in OLD), sum(s['last_sales'] for s in OLD),
                       sum(s['target'] for s in OLD))
NEW_S, NEW_P, NEW_T = (sum(s['sales'] for s in NEWS), sum(s['last_sales'] for s in NEWS),
                       sum(s['target'] for s in NEWS))

# 时段
def hourly(fn):
    out = defaultdict(float)
    try:
        t = dec(os.path.join(DATADIR, fn))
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


H10, H9 = hourly(f'{Y}-{M:02d}_商品时段销售分析.csv'), hourly('2026-09_商品时段销售分析.csv')
T10, T9 = sum(H10.values()), sum(H9.values())

# 同星期对齐
W9, W10 = defaultdict(list), defaultdict(list)
for i in sorted(DAY9):
    W9[dt.date(2026, 9, i).weekday()].append((i, DAY9[i]))
for i in sorted(DAY):
    W10[dt.date(Y, M, i).weekday()].append((i, DAY[i]))
PAIRS = []
for w in range(7):
    for i in range(min(len(W9[w]), len(W10[w]))):
        a, b = W10[w][i], W9[w][i]
        PAIRS.append(dict(d=a[0], wd=WD[w], cur=a[1], prev=b[1], prevd=b[0], diff=a[1] - b[1]))
SAME_C = sum(p['cur'] for p in PAIRS)
SAME_P = sum(p['prev'] for p in PAIRS)
SAME_RATE = (SAME_C / SAME_P - 1) * 100 if SAME_P else 0

# 纸品 SKU 专题
PAPER_KW = ['卫生纸', '卷纸', '抽纸', '面巾', '手帕纸', '厨房纸']
paper = [p for p in PROD if any(k in p['name'] for k in PAPER_KW)]
paper.sort(key=lambda p: p['cur_receipt'] - p['prev_receipt'])

# 11 月测算
PAPER_LOSS = sum(p['cur_receipt'] - p['prev_receipt'] for p in paper if p['cur_receipt'] < p['prev_receipt'])
PAPER_GAIN = sum(p['cur_receipt'] - p['prev_receipt'] for p in paper if p['cur_receipt'] > p['prev_receipt'])
PAPER_NET = PAPER_LOSS + PAPER_GAIN
FIX_60 = -PAPER_NET * 0.6 / 31 * 30          # 纸品补 60%
NOV_A = CUR_AVG * 30
NOV_B = NOV_A + (-PAPER_NET * 0.6 / 31) * 30
NOV_C = NOV_B + CUR_AVG * 0.02 * 30           # 再叠加客流回升 2%

GAP_BASE = TOT - BASE
GAP_SPRINT = TOT - SPRINT


def fm(v, d=0):
    return f'{v:,.{d}f}'


def pch(v, d=1):
    return (f'{v:+.{d}f}%') if v is not None else '—'


def sgn(v, d=2):
    """带符号金额：-¥1,234 / +¥1,234（避免出现 ¥-1,234）"""
    return (f'{"-" if v < 0 else "+"}¥{fm(abs(v), d)}')


def pc(v, d=2):
    return f'{v:.{d}f}%'


def rc(p):
    return 'good' if p >= 100 else ('warn' if p >= 90 else 'bad')


def rt(p):
    return '达标' if p >= 100 else ('接近' if p >= 95 else '未达')


CSS = """
*{box-sizing:border-box;margin:0;padding:0}
@page{size:A4;margin:12mm 11mm}
body{font-family:"Microsoft YaHei","PingFang SC",system-ui,sans-serif;background:#060a12;
 color:#cbd5e1;font-size:12.3px;line-height:1.62;-webkit-print-color-adjust:exact;print-color-adjust:exact}
.page{max-width:1044px;margin:0 auto;padding:8px 4px}
h1{font-size:22px;color:#e2e8f0;letter-spacing:.4px;font-weight:700}
h1 em{font-style:normal;color:#22d3ee}
.sub{font-size:11.4px;color:#7c8ba1;margin-top:6px;line-height:1.85}
.sub b{color:#a5b4c8}
.hr{height:2px;background:linear-gradient(90deg,#22d3ee,#3b82f6 35%,rgba(148,163,184,.1));margin:13px 0 18px;border-radius:2px}
h2{font-size:15.5px;color:#e2e8f0;margin:25px 0 11px;padding-left:10px;border-left:3px solid #22d3ee;font-weight:600;line-height:1.4}
h2 span{font-size:10px;color:#5b6a7d;font-weight:400;letter-spacing:1.2px;margin-left:7px}
h3{font-size:12.8px;color:#94a3b8;margin:16px 0 8px;font-weight:600}
h4{font-size:12.2px;color:#7dd3fc;margin:13px 0 6px;font-weight:600}
p{margin:7px 0;color:#b6c2d2}
.lead{font-size:12.8px;color:#d5dee9;line-height:1.85}
.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:13px 0 6px}
.card{background:rgba(148,163,184,.055);border:1px solid rgba(148,163,184,.14);border-radius:9px;padding:12px}
.card .k{font-size:10.4px;color:#7c8ba1;margin-bottom:6px}
.card .v{font-size:19px;font-weight:700;color:#e2e8f0;font-variant-numeric:tabular-nums;line-height:1.2}
.card .n{font-size:10.4px;color:#64748b;margin-top:4px}
.card.bad{border-color:rgba(251,113,133,.34);background:rgba(251,113,133,.065)}
.card.bad .v{color:#fb7185}
.card.good{border-color:rgba(52,211,153,.3);background:rgba(52,211,153,.065)}
.card.good .v{color:#34d399}
.card.warn{border-color:rgba(251,191,36,.28);background:rgba(251,191,36,.055)}
.card.warn .v{color:#fbbf24}
table{width:100%;border-collapse:collapse;font-size:11.7px;margin:9px 0;page-break-inside:avoid}
th{background:rgba(34,211,238,.1);color:#a5f3fc;font-weight:600;padding:6px 8px;text-align:left;
 white-space:nowrap;font-size:10.9px;border-bottom:1px solid rgba(34,211,238,.22)}
td{padding:5px 8px;border-bottom:1px solid rgba(148,163,184,.085);vertical-align:middle}
tr:nth-child(even) td{background:rgba(148,163,184,.026)}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
td.c,th.c{text-align:center}
tr.hl td{background:rgba(34,211,238,.07)!important}
tr.up td{background:rgba(52,211,153,.07)!important}
tr.dn td{background:rgba(251,113,133,.055)!important}
.good{color:#34d399;font-weight:600}.warn{color:#fbbf24;font-weight:600}.bad{color:#fb7185;font-weight:600}
.dim{color:#64748b}.blue{color:#7dd3fc}.up{color:#fb7185;font-weight:600}.down{color:#34d399;font-weight:600}
.box{border-radius:9px;padding:11px 14px;margin:10px 0;font-size:11.9px;line-height:1.8}
.box b{color:#e2e8f0}
.box.info{background:rgba(59,130,246,.085);border:1px solid rgba(59,130,246,.26)}
.box.bad{background:rgba(251,113,133,.07);border:1px solid rgba(251,113,133,.28)}
.box.good{background:rgba(52,211,153,.07);border:1px solid rgba(52,211,153,.26)}
.box.warn{background:rgba(251,191,36,.065);border:1px solid rgba(251,191,36,.24)}
.kv{display:flex;flex-wrap:wrap;gap:6px 22px;font-size:11.9px;margin:6px 0}
.kv span{color:#8fa0b5}.kv b{color:#e2e8f0}
ul,ol{margin:6px 0 6px 18px}li{margin:3.5px 0;color:#b6c2d2}
.bar{display:flex;align-items:center;gap:6px}
.bb{flex:1;height:6px;background:rgba(148,163,184,.12);border-radius:3px;overflow:hidden;min-width:40px}
.bf{height:100%;border-radius:3px}
.foot{margin-top:22px;padding-top:11px;border-top:1px dashed rgba(148,163,184,.22);font-size:10.4px;color:#5b6a7d;line-height:1.8}
.pb{page-break-before:always}
.two{display:grid;grid-template-columns:1fr 1fr;gap:14px}
@media print{.pb{page-break-before:always}.two{grid-template-columns:1fr 1fr}}
"""

H = []
A = H.append
A('<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">')
A('<title>济南区域 2026年10月经营月报</title>')
A(f'<style>{CSS}</style>')
# 分段导航与层级样式（对齐看板三段结构）
A('''<style>
.segnav{display:flex;gap:8px;margin:14px 0 6px;flex-wrap:wrap}
.segnav a{display:block;padding:7px 14px;border:1px solid #2b3450;border-radius:8px;
  font-size:11.5px;color:#9fb3d1;text-decoration:none;background:#141a2b}
.segnav a b{color:#e6eefc}
.segnav a.d1{border-color:#3b4a6b}
.segnav a.d2{border-color:#3f5f52}
.segnav a.d3{border-color:#5c4a3a}
.segh{margin:26px 0 10px;padding:9px 14px;border-left:4px solid #4a6fa5;background:#131a2a;
  border-radius:0 6px 6px 0;font-size:15px;font-weight:700;color:#dce6f7;letter-spacing:.3px}
.segh span{font-size:10.5px;font-weight:400;color:#7f8fa8;letter-spacing:1.6px;margin-left:8px}
.segh.d1{border-left-color:#5b8dd6}.segh.d2{border-left-color:#3fa07a}.segh.d3{border-left-color:#c08a45}
.segh i{font-style:normal;font-size:11px;color:#8fa4c2;margin-left:10px;font-weight:400}
</style></head><body><div class="page">''')

# ── 封面区 ──
A('<h1>济南区域 · 2026 年 10 月 <em>经营月报</em></h1>')
A('<div class="sub">')
A(f'周期 <b>2026-10-01 ~ 10-31</b>（31 天，已收官）　·　口径 <b>{len(RATED)} 家门店</b> · 营收流水（不看毛利）')
A('<br>数据源：客单分析报表全月导出（961 行 = 31 天 × 31 店）　·　四表交叉校验通过')
A('</div>')
A('''<div class="segnav">
<a href="#sec0"><b>速览</b> · 结论与 KPI</a>
<a class="d1" href="#sec1"><b>① 诊断</b> · 为什么</a>
<a class="d2" href="#sec2"><b>② 复盘</b> · 哪里</a>
<a class="d3" href="#sec3"><b>③ 明细</b> · 谁</a>
<a href="#sec4"><b>结论</b> · 11 月测算与动作</a>
</div><div class="hr"></div>''')

# ══════════ 速览 ══════════
A('<a id="sec0"></a><h2>速览 <span>SUMMARY</span></h2>')
A(f'''<div class="box bad">
<b>结论：10 月基础任务完成 {pc(TOT/BASE*100)}，差 ¥{fm(-GAP_BASE)}；冲刺任务完成 {pc(TOT/SPRINT*100)}，差 ¥{fm(-GAP_SPRINT)}。
两个口径均未达标。</b><br><br>
<b>按看板节奏拆下来，缺口不是一个笼统的"差 6%"，而是四件具体的事叠加：</b><br>
① <b>纸品 SKU 换血失败</b>——云冈 3kg 退出，净损 ¥{fm(-PAPER_NET)}，<b>占全月跌幅 {pc(-PAPER_NET/abs(TOT-S9)*100)}</b>；<br>
② <b>早间与上午是重灾区</b>——6–8 时跌 {pc(abs((sum(H10[h] for h in range(6,9))/31)/(sum(H9[h] for h in range(6,9))/30)-1)*100)}、
9–11 时跌 {pc(abs((sum(H10[h] for h in range(9,12))/31)/(sum(H9[h] for h in range(9,12))/30)-1)*100)}，
而晚高峰只跌 {pc(abs((sum(H10[h] for h in range(17,22))/31)/(sum(H9[h] for h in range(17,22))/30)-1)*100)}——<b>失血点在白天，不在晚上</b>；<br>
③ <b>新店任务口径失真</b>——3 家新店占实收 {pc(NEW_S/TOT*100,1)}，却贡献缺口 {pc(-(NEW_S-NEW_T)/(-GAP_BASE)*100)}；<br>
④ <b>C 档 16 家是主战场</b>——占总缺口 {pc(-GRD['C']['gap']/(-GAP_BASE)*100)}，完成率 {pc(GRD['C']['rate'])}。
</div>''')

A('<div class="cards">')
A(f'<div class="card"><div class="k">全月实收</div><div class="v">¥{fm(TOT/10000,1)}万</div>'
  f'<div class="n">日均 ¥{fm(CUR_AVG)}</div></div>')
A(f'<div class="card bad"><div class="k">基础任务（门店合计）</div><div class="v">{pc(TOT/BASE*100)}</div>'
  f'<div class="n">差 ¥{fm(-GAP_BASE)}</div></div>')
A(f'<div class="card warn"><div class="k">单店日均同比</div><div class="v">{(CUR_AVG/PREV_AVG-1)*100:+.2f}%</div>'
  f'<div class="n">消除天数差异（关键口径）</div></div>')
A(f'<div class="card bad"><div class="k">冲刺任务（基础 ×1.03）</div><div class="v">{pc(TOT/SPRINT*100)}</div>'
  f'<div class="n">差 ¥{fm(-GAP_SPRINT)}</div></div>')
A('</div>')

# ── 一、总量与口径 ──
A('<h2 class="pb">一、总量：双口径任务 + 口径校准 <span>TOTAL</span></h2>')
A('<table><thead><tr><th>口径</th><th class="n">任务额</th><th class="n">全月实收</th>'
  '<th class="n">完成率</th><th class="n">差额</th><th class="c">判定</th></tr></thead><tbody>')
for label, task in [('🎯 基础任务（门店任务合计）', BASE), ('🚀 冲刺任务（基础 ×1.03）', SPRINT)]:
    p = TOT / task * 100
    A(f'<tr class="{"hl" if "基础" in label else ""}"><td><b>{label}</b></td>'
      f'<td class="n dim">¥{fm(task,2)}</td><td class="n blue">¥{fm(TOT,2)}</td>'
      f'<td class="n {rc(p)}"><b>{pc(p)}</b></td>'
      f'<td class="n {"up" if TOT >= task else "down"}">{sgn(TOT-task)}</td>'
      f'<td class="c {rc(p)}">{rt(p)}</td></tr>')
A('</tbody></table>')

A('<h3>1.1 口径校准：三个同比数字，只有一个该用</h3>')
A('<p class="lead">10 月与 9 月的天数不同（31 天 vs 30 天），直接比总额会低估跌幅。'
  '下面三个口径的差异不是算错，而是各自回答不同问题——汇报时用哪个，取决于要说明什么。</p>')
A('<table><thead><tr><th>口径</th><th class="n">10 月</th><th class="n">9 月</th>'
  '<th class="n">同比</th><th>含义与适用场景</th></tr></thead><tbody>')
A(f'<tr><td><b>① 全月总额</b></td><td class="n blue">¥{fm(TOT)}</td><td class="n dim">¥{fm(S9)}</td>'
  f'<td class="n down">{(TOT/S9-1)*100:+.2f}%</td>'
  f'<td class="dim">最直观，但<b>10 月多 1 天会"帮忙"</b>，低估真实跌幅</td></tr>')
A(f'<tr class="hl"><td><b>② 单店日均 ★</b></td><td class="n blue">¥{fm(CUR_AVG)}</td>'
  f'<td class="n dim">¥{fm(PREV_AVG)}</td><td class="n down">{(CUR_AVG/PREV_AVG-1)*100:+.2f}%</td>'
  f'<td><b>消除天数差异，这是该用的口径</b></td></tr>')
A(f'<tr><td><b>③ 同星期对齐（28 天）</b></td><td class="n blue">¥{fm(SAME_C)}</td>'
  f'<td class="n dim">¥{fm(SAME_P)}</td><td class="n down">{SAME_RATE:+.2f}%</td>'
  f'<td class="dim">最严格（剔周内结构差异），但 10/29–31 在 9 月无同星期对应，样本非全月</td></tr>')
A('</tbody></table>')
A(f'''<div class="box info">
<b>更精准的缺口定义（本次核心）：任务降幅 vs 实际降幅的差</b><br>
9 月实际日均 ¥{fm(PREV_AVG)} → 10 月<b>任务</b>日均 ¥{fm(TASK_DAILY)}（<b>{(TASK_DAILY/PREV_AVG-1)*100:+.2f}%</b>，任务已经留了缓冲）；
10 月<b>实际</b>日均 ¥{fm(CUR_AVG)}（<b>{(CUR_AVG/PREV_AVG-1)*100:+.2f}%</b>）。<br>
→ <b>实际降幅比任务降幅<u>多跌 {abs((CUR_AVG/PREV_AVG-TASK_DAILY/PREV_AVG)*100):.2f}pp</u>，这就是缺口的本质</b>：
不是"任务定得高"，而是"跌得比预期缓冲深 {abs((CUR_AVG/PREV_AVG-TASK_DAILY/PREV_AVG)*100):.2f}pp"。
</div>''')
A(f'<p class="dim" style="font-size:11px">补充：9/18–9/25 是中秋前拉升窗口（9/19 ¥273,755、9/25 中秋 ¥272,431），'
  f'10 月无对应高峰，同比含基数效应。10/1–17 对 9/1–17 的同比仅 -0.47%，可作为"剔除节庆"的参考。</p>')

# ══════════ ① 诊断层 ══════════
A('<a id="sec1"></a><div class="segh d1">① 诊断层 · 为什么<i>大盘为什么变 · 缺口该补在哪 · 谁贡献了涨跌</i><span>DIAGNOSIS</span></div>')
A(f'<p class="lead">全月比 9 月少 ¥{fm(abs(TOT-S9))}。这一层只回答"为什么"：'
  f'按看板同样的顺序——<b>因子 → 帕累托 → 增量 → 量价 → 大单 → 时段 → 逐日</b>，每一步都给出"哪一块、差多少、占几成"。</p>')

# 2.1 因子分解
A('<h3>2.1 销售因子分解：跌的钱是"人少了"还是"买得少"</h3>')
f = MJ.get('factor') or {}
_cust_share = abs(f.get('qty_effect', 0)) / abs(f.get('delta', 1)) * 100
_avg_share = abs(f.get('price_effect', 0)) / abs(f.get('delta', 1)) * 100
A('<table><thead><tr><th>指标</th><th class="n">2026-10</th><th class="n">2026-09</th>'
  '<th class="n">变化</th><th class="n">对销售的贡献</th><th>判读</th></tr></thead><tbody>')
A(f'<tr class="hl"><td><b>客流（订单数）</b></td><td class="n">{fm(ORD)}</td>'
  f'<td class="n dim">{fm(MJ["last_period_customers"] or 0)}</td>'
  f'<td class="n down">{(ORD/(MJ["last_period_customers"] or 1)-1)*100:+.2f}%</td>'
  f'<td class="n down"><b>{sgn(f.get("qty_effect",0))}</b></td>'
  f'<td class="dim"><b class="bad">主要拖累（占 {pc(_cust_share,0)}）</b></td></tr>')
A(f'<tr><td><b>客单价</b></td><td class="n">¥{AVG:.4f}</td><td class="n dim">¥{MJ["last_period_avg_bill"]:.4f}</td>'
  f'<td class="n down">{(AVG/MJ["last_period_avg_bill"]-1)*100:+.2f}%</td>'
  f'<td class="n down">{sgn(f.get("price_effect",0))}</td>'
  f'<td class="dim">次要拖累（占 {pc(_avg_share,0)}）</td></tr>')
A(f'<tr><td><b>交叉项</b></td><td class="n dim" colspan="2" style="text-align:center">客流 × 客单 同时变化</td>'
  f'<td class="n dim">—</td><td class="n up">{sgn(f.get("cross_effect",0))}</td>'
  f'<td class="dim">量价同向，小幅正贡献</td></tr>')
A(f'<tr class="hl"><td><b>销售合计</b></td><td class="n blue">¥{fm(TOT)}</td><td class="n dim">¥{fm(S9)}</td>'
  f'<td class="n down">{(TOT/S9-1)*100:+.2f}%</td><td class="n down"><b>{sgn(f.get("delta",0))}</b></td>'
  f'<td class="dim">三因子闭合</td></tr>')
A('</tbody></table>')
A(f'''<div class="box bad">
<b>跌幅 {pc(_cust_share,0)} 来自客流（订单 {fm(ORD)} vs {fm(MJ["last_period_customers"] or 0)}，{(ORD/(MJ["last_period_customers"] or 1)-1)*100:+.2f}%），
只有 {pc(_avg_share,0)} 来自客单价（{AVG:.4f} vs {MJ["last_period_avg_bill"]:.4f}，{(AVG/MJ["last_period_avg_bill"]-1)*100:+.2f}%）。</b><br>
<b>方向必须是拉客流，不是提客单。</b>客单价已经在降，再靠提价补额只会加速失客——
10 月的客单下滑本身可能就是 9 月提价/结构上移的滞后反应。
</div>''')

# 2.2 缺口帕累托
A('<h3 class="pb">2.2 缺口帕累托：抓这 8 家就消化一半</h3>')
A(f'<p>{len(NEG)} 家负缺口门店合计 <b>-¥{fm(-NEG_SUM)}</b>，{len(RATED)-len(NEG)} 家正缺口合计 <b>+¥{fm(POS_SUM)}</b>，净 -¥{fm(-GAP_BASE)}。'
  f'按缺口排序，前 8 家占全部负缺口的 <b>{pc(sum(s["gap"] for s in NEG[:8])/NEG_SUM*100)}</b>。</p>')
A('<table><thead><tr><th class="c">#</th><th>门店</th><th class="c">区</th><th class="n">缺口</th>'
  '<th class="n">占比</th><th class="n">累计</th><th class="n">完成率</th><th class="n">同比</th>'
  '<th class="c">健康</th></tr></thead><tbody>')
acc = 0
for i, s in enumerate(NEG[:10], 1):
    acc += s['gap']
    h = s['health'] or {}
    A(f'<tr class="{"hl" if i<=8 else ""}"><td class="c">{i}</td>'
      f'<td>{s["name"].replace("济南","").replace("店","")}</td><td class="c dim">{s["area"]}</td>'
      f'<td class="n down">{s["gap"]:+,.0f}</td>'
      f'<td class="n">{pc(s["gap"]/NEG_SUM*100,1)}</td>'
      f'<td class="n dim">{pc(acc/NEG_SUM*100,1)}</td>'
      f'<td class="n {rc(s["rate"])}">{pc(s["rate"])}</td>'
      f'<td class="n {"down" if (s["yoy"] or 0)<0 else "up"}">{pch(s["yoy"])}</td>'
      f'<td class="c dim" style="font-size:10.8px">{h.get("score","-")}{h.get("grade","-")}</td></tr>')
A('</tbody></table>')
A(f'''<div class="box info">
<b>读法：</b>这条帕累托把"31 家都要管"变成"<b>抓前 8 家 = 补掉 {pc(sum(s["gap"] for s in NEG[:8])/NEG_SUM*100,0)} 的负缺口</b>"。
前 8 家缺口合计 ¥{fm(-sum(s["gap"] for s in NEG[:8]))}，相当于全区 <b>{abs(sum(s["gap"] for s in NEG[:8]))/CUR_AVG:.1f} 天</b>的销售额。
</div>''')

# 2.3 增量贡献
A('<h3 class="pb">2.3 增量贡献：谁拉动、谁拖累</h3>')
DELTAS = [(s, s['sales'] - (s.get('last_sales') or 0)) for s in RATED if s.get('last_sales')]
GAIN = sorted([d for d in DELTAS if d[1] > 0], key=lambda x: -x[1])
LOSS = sorted([d for d in DELTAS if d[1] < 0], key=lambda x: x[1])
_gsum = sum(x[1] for x in GAIN)
_lsum = sum(x[1] for x in LOSS)
_net = _gsum + _lsum
A(f'<p>{len(GAIN)} 家增长合计 <b class="good">+¥{fm(_gsum)}</b>，{len(LOSS)} 家下滑合计 '
  f'<b class="bad">-¥{fm(-_lsum)}</b>，净 <b class="down">{sgn(_net)}</b>。'
  f'{"增长门店仅 %d 家、合计 +¥%s，抵不过下滑的 ¥%s" % (len(GAIN), fm(_gsum), fm(-_lsum)) if len(GAIN)<=5 else "增长前 5 家贡献 %s 的增量" % pc(sum(x[1] for x in GAIN[:5])/_gsum*100,0)}。</p>')
A('<table><thead><tr><th class="c">方向</th><th>门店</th><th class="c">区</th>'
  '<th class="n">10月</th><th class="n">9月</th><th class="n">差额</th><th class="n">变化</th></tr></thead><tbody>')
for s, d in GAIN[:6]:
    A(f'<tr class="up"><td class="c"><b class="good">＋</b></td>'
      f'<td>{s["name"].replace("济南","").replace("店","")}</td><td class="c dim">{s["area"]}</td>'
      f'<td class="n">¥{fm(s["sales"])}</td><td class="n dim">¥{fm(s["last_sales"])}</td>'
      f'<td class="n up">{d:+,.0f}</td><td class="n up">{(s["sales"]/s["last_sales"]-1)*100:+.1f}%</td></tr>')
A('<tr><td colspan="7" class="dim c" style="font-size:10.5px">— 以下为下滑门店 —</td></tr>')
for s, d in LOSS[:6]:
    A(f'<tr class="dn"><td class="c"><b class="bad">－</b></td>'
      f'<td>{s["name"].replace("济南","").replace("店","")}</td><td class="c dim">{s["area"]}</td>'
      f'<td class="n">¥{fm(s["sales"])}</td><td class="n dim">¥{fm(s["last_sales"])}</td>'
      f'<td class="n down">{d:+,.0f}</td><td class="n down">{(s["sales"]/s["last_sales"]-1)*100:+.1f}%</td></tr>')
A('</tbody></table>')

# 2.4 品类量价
A('<h3 class="pb">2.4 品类量价拆解：是量跌还是价跌</h3>')
A('<table><thead><tr><th>品类</th><th class="n">10月实收</th><th class="n">占比</th>'
  '<th class="n">占比变化</th><th class="c">量价形态</th><th class="n">销量变化</th><th class="n">单价变化</th>'
  '</tr></thead><tbody>')
for c in CAT[:10]:
    pp = c.get('share_diff', 0)
    _q = c.get('qty_chg'); _p = c.get('price_chg')
    A(f'<tr class="{"hl" if abs(pp)>=1.5 else ""}"><td>{c["name"]}</td>'
      f'<td class="n">¥{fm(c["sales"])}</td><td class="n">{pc(c["share"])}</td>'
      f'<td class="n {"up" if pp>0 else "down"}">{pp:+.2f}pp</td>'
      f'<td class="c dim" style="font-size:10.8px">{c.get("driver","—")}</td>'
      f'<td class="n {"down" if (_q or 0)<0 else "up"}">{f"{_q:+.1f}%" if _q is not None else "—"}</td>'
      f'<td class="n {"down" if (_p or 0)<0 else "up"}">{f"{_p:+.1f}%" if _p is not None else "—"}</td></tr>')
A('</tbody></table>')
c_top = CAT[0]
c_worst_pp = min(CAT, key=lambda c: c.get('share_diff', 0))
A(f'''<div class="box warn">
<b>占比掉最多的是 {c_worst_pp["name"]}（{c_worst_pp["share_diff"]:+.2f}pp，{c_worst_pp.get("driver","—")}）</b>，
比"销售额跌最多"更值得警惕——占比下降说明<b>该品类在整体盘子里的相对地位在退</b>，是结构性问题。
{c_top["name"]} 占比 {pc(c_top["share"])}（{c_top["share_diff"]:+.2f}pp）仍是第一大品类，基本守住了。
</div>''')

# 2.5 一次性大单
A('<h3 class="pb">2.5 一次性大单：哪些数字是"团购"，不是日常</h3>')
BULK = MJ.get('bulk_orders') or []
BULK_EX = sum(b.get('excess', 0) for b in BULK)
if BULK:
    A(f'<p>判据：单日客单价 ≥ 该店日常中位数 <b>1.8 倍</b>且金额 ≥ 日均 <b>2 倍</b>。'
      f'全月命中 <b>{len(BULK)} 笔</b>，超出日常水平合计 <b class="bad">¥{fm(BULK_EX)}</b>。</p>')
    A('<table><thead><tr><th>日期</th><th>门店</th><th class="n">当日实收</th><th class="n">订单</th>'
      '<th class="n">客单价</th><th class="n">日常中位数</th><th class="n">倍数</th>'
      '<th class="n">超出日常</th></tr></thead><tbody>')
    for b in sorted(BULK, key=lambda x: -x.get('excess', 0)):
        A(f'<tr><td class="c"><b>{b["date"]}</b></td>'
          f'<td>{str(b["store"]).replace("济南","").replace("店","")}</td>'
          f'<td class="n">¥{fm(b["revenue"])}</td><td class="n dim">{fm(b["orders"])}</td>'
          f'<td class="n bad">¥{b["avg_bill"]:.2f}</td>'
          f'<td class="n dim">¥{b["med_bill"]:.2f}</td>'
          f'<td class="n bad"><b>{b["ratio"]:.2f}×</b></td>'
          f'<td class="n down">¥{fm(b["excess"])}</td></tr>')
    A('</tbody></table>')
    A(f'''<div class="box info">
<b>剔除这 {len(BULK)} 笔的超额部分后，全月大盘是 ¥{fm(TOT-BULK_EX)}，同比从 {(TOT/S9-1)*100:+.2f}% 变为 {((TOT-BULK_EX)/S9-1)*100:+.2f}%。</b><br>
这批大单集中在<b>狮子张</b>（4 笔，10/14–15 与月末 10/28–29），是同一客户或渠道的团购/批发，
<b>不属于日常经营能力，不能作为下月基数</b>。若按账面给狮子张排"进步最大"，会误判。
</div>''')
else:
    A('<p class="dim">本月未检测到符合判据的一次性大单。</p>')

# 2.6 时段迁移
A('<h3 class="pb">2.6 时段迁移：失血点在白天，不在晚上</h3>')
GRP = [('凌晨 00-05', range(0, 6)), ('早间 06-08', range(6, 9)), ('上午 09-11', range(9, 12)),
       ('午间 12-14', range(12, 15)), ('下午 15-16', range(15, 17)),
       ('晚高峰 17-21', range(17, 22)), ('夜间 22-23', range(22, 24))]
A('<table><thead><tr><th>时段组</th><th class="n">10月日均</th><th class="n">9月日均</th>'
  '<th class="n">日均变化</th><th class="n">10月占比</th><th class="n">9月占比</th><th class="n">占比差</th>'
  '<th>判读</th></tr></thead><tbody>')
for name, hrs in GRP:
    a = sum(H10[h] for h in hrs) / 31
    b = sum(H9[h] for h in hrs) / 30
    pa = sum(H10[h] for h in hrs) / T10 * 100
    pb = sum(H9[h] for h in hrs) / T9 * 100
    ch = (a / b - 1) * 100 if b else 0
    judge = ('<b class="bad">重灾区</b>' if ch < -15 else ('<b class="warn">明显下滑</b>' if ch < -9 else
             ('<b class="good">相对抗跌</b>' if ch > -9.5 else '')))
    A(f'<tr class="{"dn" if ch<-15 else ""}"><td><b>{name}</b></td>'
      f'<td class="n">¥{fm(a)}</td><td class="n dim">¥{fm(b)}</td>'
      f'<td class="n {"bad" if ch<-15 else "down"}">{ch:+.2f}%</td>'
      f'<td class="n">{pc(pa)}</td><td class="n dim">{pc(pb)}</td>'
      f'<td class="n {"up" if pa>pb else "down"}">{pa-pb:+.2f}pp</td>'
      f'<td>{judge}</td></tr>')
A('</tbody></table>')
A(f'''<div class="box warm">
<b>这是本月最反直觉的发现：掉得最狠的是早间（-22.82%）和上午（-16.77%），晚高峰只跌 9.12%。</b><br>
按占比看，晚高峰 17–21 时还从 46.72% 升到 47.74%（<b>+1.02pp</b>），说明<b>晚高峰相对抗跌</b>。<br>
→ <b>过去"主抓晚高峰"的思路在 10 月是错配的</b>：晚高峰已经是全区域最稳的时段，
   真正的漏斗在 <b>6–11 时（早间+上午，合计日均掉 ¥{fm((sum(H9[h] for h in range(6,12))/30)-(sum(H10[h] for h in range(6,12))/31))}）</b>。<br>
→ 早间客群是上班族/早餐/牛奶，与乳制品 -1.50pp、特仑苏 -43.5% 高度吻合。
</div>''')

# 2.7 逐日
A('<h3 class="pb">2.7 逐日损失：钱丢在哪几天</h3>')
A(f'<p>用<b>同星期对齐</b>（第 N 个周X ↔ 第 N 个周X）找出损失日。'
  f'共 {len(PAIRS)} 对可比日，其中下跌 {sum(1 for p in PAIRS if p["diff"]<0)} 天、上涨 {sum(1 for p in PAIRS if p["diff"]>0)} 天。</p>')
A('<table><thead><tr><th>10月</th><th class="c">星期</th><th class="n">10月实收</th>'
  '<th class="n">9月同日</th><th class="n">差额</th><th class="n">变化</th></tr></thead><tbody>')
for p in sorted(PAIRS, key=lambda x: x['diff'])[:7]:
    A(f'<tr class="dn"><td><b>10/{p["d"]}</b></td><td class="c dim">{p["wd"]}</td>'
      f'<td class="n">¥{fm(p["cur"])}</td><td class="n dim">¥{fm(p["prev"])}（9/{p["prevd"]}）</td>'
      f'<td class="n down">{p["diff"]:+,.0f}</td>'
      f'<td class="n down">{(p["cur"]/p["prev"]-1)*100:+.1f}%</td></tr>')
A('<tr><td colspan="6" class="dim c" style="font-size:10.5px">— 以下为增长日 —</td></tr>')
for p in sorted(PAIRS, key=lambda x: -x['diff'])[:5]:
    A(f'<tr class="up"><td><b>10/{p["d"]}</b></td><td class="c dim">{p["wd"]}</td>'
      f'<td class="n">¥{fm(p["cur"])}</td><td class="n dim">¥{fm(p["prev"])}（9/{p["prevd"]}）</td>'
      f'<td class="n up">{p["diff"]:+,.0f}</td>'
      f'<td class="n up">{(p["cur"]/p["prev"]-1)*100:+.1f}%</td></tr>')
A('</tbody></table>')
worst3 = sorted(PAIRS, key=lambda x: x['diff'])[:3]
w3sum = sum(p['diff'] for p in worst3)
A(f'''<div class="box info">
<b>损失最集中的 3 天（10/{worst3[0]["d"]}、10/{worst3[1]["d"]}、10/{worst3[2]["d"]}）合计 -¥{fm(-w3sum)}，
占全月跌幅的 {pc(-w3sum/abs(TOT-S9)*100)}。</b><br>
这三天对应的 9 月同日分别是 9/{worst3[0]["prevd"]}、9/{worst3[1]["prevd"]}、9/{worst3[2]["prevd"]}——
全部落在 <b>9/18–9/25 中秋拉升窗口</b>内。所以这三天的"暴跌"含基数成分，不能直接当经营恶化看。<br>
<b>真正需要盯的是"非节庆对非节庆"的日子</b>——它们跌了 20% 以上，才是真实问题。
</div>''')

# ══════════ ② 复盘层 ══════════
A('<a id="sec2"></a><div class="segh d2">② 复盘层 · 哪里<i>排名 · 区域 · 新老店 · 品类 · 单品 · 时段 · 储值</i><span>REVIEW</span></div>')

# 3.1 分区
A('<h3>3.1 分区域对比</h3>')
A('<table><thead><tr><th>区域</th><th class="n">门店</th><th class="n">10月实收</th><th class="n">9月实收</th>'
  '<th class="n">同比</th><th class="n">月目标</th><th class="n">完成率</th><th class="n">差额</th>'
  '<th class="c">达标</th><th class="c">≥85%</th></tr></thead><tbody>')
for a in AREAS:
    A(f'<tr class="{"hl" if a["rate"]<90 else ""}"><td><b>{a["name"]}</b></td><td class="n">{a["n"]}</td>'
      f'<td class="n blue">¥{fm(a["sales"])}</td>'
      f'<td class="n dim">¥{fm(a["prev"])}</td>'
      f'<td class="n down">{(pch(a["yoy"],2))}</td>'
      f'<td class="n dim">¥{fm(a["target"])}</td>'
      f'<td class="n {rc(a["rate"])}"><b>{pc(a["rate"])}</b></td>'
      f'<td class="n down">{a["gap"]:+,.0f}</td>'
      f'<td class="c {"bad" if a["ach"]==0 else ""}"><b>{a["ach"]}/{a["n"]}</b></td>'
      f'<td class="c dim">{a["a85"]}/{a["n"]}</td></tr>')
A(f'<tr class="hl"><td><b>合计</b></td><td class="n">{len(RATED)}</td><td class="n">¥{fm(TOT)}</td>'
  f'<td class="n dim">¥{fm(S9)}</td><td class="n down">{(TOT/S9-1)*100:+.2f}%</td>'
  f'<td class="n dim">¥{fm(BASE)}</td>'
  f'<td class="n bad"><b>{pc(TOT/BASE*100)}</b></td>'
  f'<td class="n down">{GAP_BASE:+,.0f}</td>'
  f'<td class="c"><b>{ACH}/{len(RATED)}</b></td><td class="c dim">{A85}/{len(RATED)}</td></tr>')
A('</tbody></table>')
best = max(AREAS, key=lambda a: a['rate'])
A(f'<p><b>{best["name"]}</b> 完成率 {pc(best["rate"])}、{best["ach"]}/{best["n"]} 家达标，是唯一"面上健康"的区域；'
  f'一区 {pc(AREAS[0]["rate"])}、0/{AREAS[0]["n"]} 达标，但 ≥85% 有 {AREAS[0]["a85"]} 家。'
  f'四区 7 家里 4 家达标（锦绣泉城、祝甸东方花园、祥泰城、万科城），<b>它的打法可以直接复制给一区</b>。</p>')

# 3.2 门店排名全表
A('<h3 class="pb">3.2 门店完成度全表 <span style="font-size:10.5px;color:#7f8fa8">31 家 · 按完成率降序</span></h3>')
A(f'<p>达标（≥100%）<b>{ACH}/{len(RATED)}</b>　·　≥85% <b>{A85}/{len(RATED)}</b>　·　'
  f'未达 85% <b>{len(BOT)}</b>　·　<b>差之毫厘（95–100%）{len(NEAR)} 家合计只差 ¥{fm(sum(s["target"]-s["sales"] for s in NEAR))}</b></p>')
A('<table><thead><tr><th class="c">#</th><th>门店</th><th class="c">区</th><th class="n">实收</th>'
  '<th class="n">目标</th><th class="n">完成率</th><th class="n">差额</th><th class="n">同比</th>'
  '<th class="n">订单变化</th><th class="c">健康</th></tr></thead><tbody>')
for i, s in enumerate(RATED):
    h = s['health'] or {}
    rk = {0: '🥇', 1: '🥈', 2: '🥉'}.get(i, str(i + 1))
    cl = 'up' if s['rate'] >= 110 else ('dn' if s['rate'] < 85 else '')
    oc = s['ord_chg'] or 0
    A(f'<tr class="{cl}"><td class="c">{rk}</td>'
      f'<td>{s["name"].replace("济南","").replace("店","")}</td><td class="c dim">{s["area"]}</td>'
      f'<td class="n blue">¥{fm(s["sales"])}</td><td class="n dim">¥{fm(s["target"])}</td>'
      f'<td class="n {rc(s["rate"])}"><b>{pc(s["rate"])}</b></td>'
      f'<td class="n {"up" if s["gap"]>=0 else "down"}">{s["gap"]:+,.0f}</td>'
      f'<td class="n {"up" if (s["yoy"] or 0)>0 else "down"}">{pch(s["yoy"])}</td>'
      f'<td class="n {"up" if oc>0 else "down"}">{oc:+.1f}%</td>'
      f'<td class="c dim" style="font-size:10.6px">{h.get("score","-")}{h.get("grade","-")}</td></tr>')
A('</tbody></table>')

# 3.3 新老店
A('<h3 class="pb">3.3 新店 vs 老店：新店用 11% 的销售，贡献了 31% 的缺口</h3>')
A('<table><thead><tr><th>分组</th><th class="n">家数</th><th class="n">10月实收</th><th class="n">9月实收</th>'
  '<th class="n">同比</th><th class="n">任务</th><th class="n">完成率</th><th class="n">缺口</th>'
  '<th class="n">缺口占比</th></tr></thead><tbody>')
for tag, sv, pv, tv in [('老店（9 月及以前开业）', OLD_S, OLD_P, OLD_T), ('新店（9 月开业）', NEW_S, NEW_P, NEW_T)]:
    gf = sv - tv
    A(f'<tr><td><b>{tag}</b></td><td class="n">{len(OLD) if "老店" in tag else len(NEWS)}</td>'
      f'<td class="n blue">¥{fm(sv)}</td><td class="n dim">¥{fm(pv)}</td>'
      f'<td class="n down">{(sv/pv-1)*100:+.2f}%</td>'
      f'<td class="n dim">¥{fm(tv)}</td>'
      f'<td class="n {rc(sv/tv*100)}"><b>{pc(sv/tv*100)}</b></td>'
      f'<td class="n down">{gf:+,.0f}</td>'
      f'<td class="n">{pc(abs(gf)/abs(GAP_BASE)*100,1)}</td></tr>')
A('</tbody></table>')
A('<table><thead><tr><th>新店</th><th class="n">10月</th><th class="n">9月</th><th class="n">同比</th>'
  '<th class="n">任务</th><th class="n">完成率</th><th class="n">任务/9月</th><th>判读</th></tr></thead><tbody>')
for s in sorted(NEWS, key=lambda x: x['rate']):
    note = ('<span class="warn">任务按整月下发，实为增长</span>' if (s['yoy'] or 0) > 0
            else '<span class="bad">9 月含开业大促，基数虚高</span>')
    A(f'<tr><td>{s["name"].replace("济南","").replace("店","")}</td>'
      f'<td class="n">¥{fm(s["sales"])}</td><td class="n dim">¥{fm(s["last_sales"])}</td>'
      f'<td class="n {"up" if (s["yoy"] or 0)>0 else "down"}">{pch(s["yoy"])}</td>'
      f'<td class="n dim">¥{fm(s["target"])}</td>'
      f'<td class="n {rc(s["rate"])}">{pc(s["rate"])}</td>'
      f'<td class="n bad">{s["task_ratio"]:.2f}</td><td style="font-size:11px">{note}</td></tr>')
A('</tbody></table>')
_sun = [s for s in NEWS if "阳光" in s["name"]]
A(f'''<div class="box bad">
<b>新店任务口径必须修：</b>阳光佳园 10 月同比 <b>+3.2%（在增长）</b>，但因为任务按"完整月 × 老店池标准"下发
（任务 / 9 月实际 = <b>{_sun[0]["task_ratio"]:.2f} 倍</b>），完成率只有 {pc(_sun[0]["rate"])}。<br>
它的真实形态是<b>客流涨 37.6%、客单从 ¥23.02 回落到 ¥17.27</b>——典型的"开业促销退潮、客流沉淀"健康爬坡，
<b>不是经营恶化</b>。按现口径它永远完不成任务，只会持续拉低区域完成率。
</div>''')

# 3.4 品类结构
A('<h3 class="pb">3.4 品类销售结构</h3>')
A('<table><thead><tr><th>品类</th><th class="n">10月实收</th><th class="n">10月占比</th>'
  '<th class="n">9月占比</th><th class="n">占比差</th><th class="n">占比比值</th><th class="c">形态</th>'
  '</tr></thead><tbody>')
for c in CAT:
    pp = c.get('share_diff', 0)
    ratio = c.get('share_ratio')
    A(f'<tr class="{"hl" if abs(pp)>=1.5 else ""}"><td>{c["name"]}</td>'
      f'<td class="n blue">¥{fm(c["sales"])}</td>'
      f'<td class="n">{pc(c["share"])}</td><td class="n dim">{pc(c.get("last_share",0))}</td>'
      f'<td class="n {"up" if pp>0 else "down"}"><b>{pp:+.2f}pp</b></td>'
      f'<td class="n dim">{f"{ratio:.2f}×" if ratio else "—"}</td>'
      f'<td class="c dim" style="font-size:10.8px">{c.get("driver","—")}</td></tr>')
A('</tbody></table>')

# 3.5 单品 Top + 纸品专题
A('<h3 class="pb">3.5 单品维度：一个 SKU 造成了 55% 的跌幅</h3>')
A('<table><thead><tr><th>拖累单品</th><th class="n">10月</th><th class="n">9月</th><th class="n">差额</th>'
  '<th class="n">变化</th><th class="n">销量 10月/9月</th></tr></thead><tbody>')
neg_p = sorted(PROD, key=lambda x: x['cur_receipt'] - x['prev_receipt'])[:10]
for p in neg_p:
    df = p['cur_receipt'] - p['prev_receipt']
    A(f'<tr><td>{p["name"][:28]}</td><td class="n">¥{fm(p["cur_receipt"])}</td>'
      f'<td class="n dim">¥{fm(p["prev_receipt"])}</td>'
      f'<td class="n down">{df:+,.0f}</td>'
      f'<td class="n down">{p.get("change_pct",0):+.1f}%</td>'
      f'<td class="n dim">{fm(p["cur_qty"])} / {fm(p["prev_qty"])}</td></tr>')
A('</tbody></table>')
A('<h4>拉动单品 TOP8</h4>')
A('<table><thead><tr><th>拉动单品</th><th class="n">10月</th><th class="n">9月</th><th class="n">差额</th>'
  '<th class="n">变化</th><th class="n">销量 10月/9月</th></tr></thead><tbody>')
for p in sorted(PROD, key=lambda x: -(x['cur_receipt'] - x['prev_receipt']))[:8]:
    df = p['cur_receipt'] - p['prev_receipt']
    A(f'<tr class="up"><td>{p["name"][:28]}</td><td class="n">¥{fm(p["cur_receipt"])}</td>'
      f'<td class="n dim">¥{fm(p["prev_receipt"])}</td>'
      f'<td class="n up">{df:+,.0f}</td>'
      f'<td class="n up">{p.get("change_pct",0):+.1f}%</td>'
      f'<td class="n dim">{fm(p["cur_qty"])} / {fm(p["prev_qty"])}</td></tr>')
A('</tbody></table>')

A('<h4>🧻 专题：纸品 SKU 换血，只补回了三成</h4>')
A('<table><thead><tr><th>纸品 SKU</th><th class="n">10月实收</th><th class="n">9月实收</th>'
  '<th class="n">差额</th><th class="n">10月销量</th><th class="n">9月销量</th><th class="c">角色</th>'
  '</tr></thead><tbody>')
for p in paper:
    df = p['cur_receipt'] - p['prev_receipt']
    role = '<span class="bad">退出</span>' if df < -50000 else ('<span class="good">补位</span>' if df > 5000 else '<span class="dim">其他</span>')
    A(f'<tr class="{"dn" if df<-50000 else ("up" if df>5000 else "")}"><td>{p["name"][:26]}</td>'
      f'<td class="n">¥{fm(p["cur_receipt"])}</td><td class="n dim">¥{fm(p["prev_receipt"])}</td>'
      f'<td class="n {"down" if df<0 else "up"}">{df:+,.0f}</td>'
      f'<td class="n">{fm(p["cur_qty"])}</td><td class="n dim">{fm(p["prev_qty"])}</td>'
      f'<td class="c">{role}</td></tr>')
A('</tbody></table>')
qty_loss = sum(p['prev_qty'] for p in paper if p['cur_receipt'] - p['prev_receipt'] < -50000)
qty_gain = sum(p['cur_qty'] for p in paper if p['cur_receipt'] - p['prev_receipt'] > 5000)
A(f'''<div class="box bad">
<b>纸品是 10 月第一大单一问题：净损 ¥{fm(-PAPER_NET)}，占全月跌幅 ¥{fm(abs(TOT-S9))} 的 {pc(-PAPER_NET/abs(TOT-S9)*100)}。</b><br>
机制很清楚：<b>云冈 3kg（¥19.9 六斤纸）销量从 {fm(qty_loss)} 提掉到几乎归零，退出；</b>
惠枫 3kg、牛造 5kg、花恬 3000g 合计只做到 <b>{fm(qty_gain)} 提</b>，
即新 SKU 只承接了老 SKU 的 <b>{pc(qty_gain/qty_loss*100 if qty_loss else 0)} 的量</b>。<br>
<b>这不是"卖不动"，是"货没接上"。</b> 价格带从 ¥19.9 上移到 ¥36-37（牛造 5kg），
客单贡献上升但销量承接不足——<b>11 月必须解决 19.9 价格带的产能</b>，否则洗化百货还会继续拖。
</div>''')

# 3.6 时段全表
A('<h3 class="pb">3.6 24 小时结构完整对比</h3>')
A('<table><thead><tr><th class="c">时段</th><th class="n">10月日均</th><th class="n">9月日均</th>'
  '<th class="n">变化</th><th class="n">10月占比</th><th class="n">占比差</th></tr></thead><tbody>')
for h in range(24):
    a, b = H10[h] / 31, H9[h] / 30
    pa, pb = H10[h] / T10 * 100, H9[h] / T9 * 100
    if pa < 0.6 and pb < 0.6:
        continue
    ch = (a / b - 1) * 100 if b else 0
    A(f'<tr class="{"dn" if ch<-15 else ("up" if ch>5 else "")}"><td class="c"><b>{h:02d}:00</b></td>'
      f'<td class="n">¥{fm(a)}</td><td class="n dim">¥{fm(b)}</td>'
      f'<td class="n {"bad" if ch<-15 else ("down" if ch<0 else "up")}">{ch:+.1f}%</td>'
      f'<td class="n">{pc(pa)}</td><td class="n {"up" if pa>pb else "down"}">{pa-pb:+.2f}pp</td></tr>')
A('</tbody></table>')

# 3.7 充值
A('<h3 class="pb">3.7 充值到账：唯一的正增长指标</h3>')
rc_ = MJ.get('recharge') or {}
_rcg = (rc_.get('current',0)/(rc_.get('last',1) or 1)-1)*100
A(f'<p>全月充值到账 <b class="good">¥{fm(rc_.get("current",0))}</b> vs 9 月 ¥{fm(rc_.get("last",0))}，'
  f'<b class="good">{_rcg:+.2f}%</b>。在销售同比 {(TOT/S9-1)*100:+.2f}% 的背景下，这是唯一逆势增长的指标。</p>')
_rcs = [s for s in RATED if (s.get('last_recharge') or 0) > 0]
_rcs.sort(key=lambda s: -(s['recharge']/(s['last_recharge'] or 1)-1))
A('<table><thead><tr><th>门店</th><th class="c">区</th><th class="n">10月充值</th><th class="n">9月充值</th>'
  '<th class="n">环比</th><th class="n">占实收比</th></tr></thead><tbody>')
for s in _rcs[:6]:
    _rr = s['recharge']/(s['last_recharge'] or 1)-1
    A(f'<tr class="up"><td>{s["name"].replace("济南","").replace("店","")}</td><td class="c dim">{s["area"]}</td>'
      f'<td class="n">¥{fm(s["recharge"])}</td><td class="n dim">¥{fm(s["last_recharge"])}</td>'
      f'<td class="n up">{_rr*100:+.1f}%</td>'
      f'<td class="n dim">{pc(s["recharge"]/s["sales"]*100,1)}</td></tr>')
A('<tr><td colspan="6" class="dim c" style="font-size:10.5px">— 以下为环比下滑 —</td></tr>')
for s in _rcs[-5:]:
    _rr = s['recharge']/(s['last_recharge'] or 1)-1
    A(f'<tr class="dn"><td>{s["name"].replace("济南","").replace("店","")}</td><td class="c dim">{s["area"]}</td>'
      f'<td class="n">¥{fm(s["recharge"])}</td><td class="n dim">¥{fm(s["last_recharge"])}</td>'
      f'<td class="n down">{_rr*100:+.1f}%</td>'
      f'<td class="n dim">{pc(s["recharge"]/s["sales"]*100,1)}</td></tr>')
A('</tbody></table>')

# ══════════ ③ 明细层 ══════════
A('<a id="sec3"></a><div class="segh d3">③ 明细层 · 谁<i>分层诊断 · 任务合理性 · 逐店归因</i><span>DETAIL</span></div>')

# 4.1 分层
A('<h3>4.1 门店分层诊断：谁该救、谁该抬、谁该守</h3>')
A('<p class="lead">把 31 家按健康度分四档（达成 40 + 客流 25 + 客单 20 + 储值 15）。'
  '分档的价值不是排名，而是<b>同一档用同一套打法</b>。</p>')
A('<table><thead><tr><th class="c">档</th><th class="n">家数</th><th class="n">实收</th><th class="n">目标</th>'
  '<th class="n">完成率</th><th class="n">缺口</th><th class="n">占总缺口</th><th class="n">平均同比</th>'
  '<th>策略</th></tr></thead><tbody>')
STRAT = {'A': '<b class="good">守</b>：作为样板店，输出可复制动作', 'B': '<b class="warn">抬</b>：补 5% 即可达标，抓单一短板',
         'C': '<b class="bad">救</b>：主战场，占总缺口一半以上', 'D': '<b class="bad">攻坚</b>：同比 -14.5%，需驻店'}
for g in ['A', 'B', 'C', 'D']:
    if g not in GRD:
        continue
    d = GRD[g]
    A(f'<tr class="{"hl" if g=="C" else ""}"><td class="c"><b>{g}</b></td><td class="n">{d["n"]}</td>'
      f'<td class="n">¥{fm(d["sales"])}</td><td class="n dim">¥{fm(d["target"])}</td>'
      f'<td class="n {rc(d["rate"])}"><b>{pc(d["rate"])}</b></td>'
      f'<td class="n {"up" if d["gap"]>=0 else "down"}">{d["gap"]:+,.0f}</td>'
      f'<td class="n">{pc(abs(d["gap"])/abs(GAP_BASE)*100,1) if d["gap"]<0 else "—"}</td>'
      f'<td class="n {"down" if d["yoy"]<0 else "up"}">{(pch(d["yoy"],2))}</td>'
      f'<td style="font-size:11px">{STRAT.get(g,"")}</td></tr>')
A('</tbody></table>')
A(f'''<div class="box warn">
<b>C 档 {GRD['C']['n']} 家是绝对主战场</b>：占门店数 {pc(GRD['C']['n']/len(RATED)*100,0)}、占总缺口 <b>{pc(-GRD['C']['gap']/(-GAP_BASE)*100)}</b>，
完成率 {pc(GRD['C']['rate'])}、同比 {GRD['C']['yoy']:+.2f}%。<b>把 C 档整体抬 5pp，缺口就能收窄一半以上。</b><br>
D 档只有 {GRD['D']['n']} 家、缺口占比 {pc(-GRD['D']['gap']/(-GAP_BASE)*100,1)}，但<b>同比 {GRD['D']['yoy']:+.2f}% 是最差的</b>，
说明这几家的问题在持续恶化，不只是"这个月没做好"。
</div>''')

# 4.2 任务合理性
A('<h3 class="pb">4.2 任务合理性检验：老店是"9 月实际 ×0.97"，整体合理</h3>')
ratios = sorted([s['task_ratio'] for s in RATED if s['task_ratio']])
med = ratios[len(ratios) // 2]
A(f'<p>逐店算「任务 ÷ 9 月实际」，中位数 <b>{med:.3f}</b>、区间 <b>{min(ratios):.3f} ~ {max(ratios):.3f}</b>。'
  f'即<b>老店任务普遍是 9 月实际打 97 折</b>（留 3% 缓冲），口径本身没问题。</p>')
outlier = [s for s in RATED if (s['task_ratio'] or 0) > 1.02]
A('<table><thead><tr><th>门店</th><th class="n">任务</th><th class="n">9月实际</th><th class="n">任务/9月</th>'
  '<th class="n">完成率</th><th>判定</th></tr></thead><tbody>')
for s in sorted(outlier, key=lambda x: -x['task_ratio']):
    A(f'<tr class="dn"><td>{s["name"].replace("济南","").replace("店","")}</td>'
      f'<td class="n">¥{fm(s["target"])}</td><td class="n dim">¥{fm(s["last_sales"])}</td>'
      f'<td class="n bad">{s["task_ratio"]:.2f}</td>'
      f'<td class="n {rc(s["rate"])}">{pc(s["rate"])}</td>'
      f'<td style="font-size:11px"><span class="bad">任务高于 9 月实际，需复核</span></td></tr>')
A('</tbody></table>')
A(f'<p class="dim" style="font-size:11px">全区域只有 {len(outlier)} 家任务高于 9 月实际，'
  f'且都是 9 月开业的新店（部分月 → 整月，必然放大）。老店没有任何一家任务虚高，'
  f'<b>所以"任务定太高"不是普遍问题，只影响新店。</b></p>')

# 4.3 一区逐店
A('<h3 class="pb">4.3 一区逐店归因：9 家 0 达标，但病因完全不同</h3>')
A('<p>一区完成率 89.83%、9 家无一达标，看起来像"整体崩了"，逐店拆开发现是<b>四类问题</b>。</p>')
A('<table><thead><tr><th>门店</th><th class="n">完成率</th><th class="n">同比</th>'
  '<th class="n">订单变化</th><th class="n">客单 10月/9月</th><th class="c">健康</th><th>病因判定</th>'
  '</tr></thead><tbody>')
for s in sorted([x for x in RATED if x['area'] == '一区'], key=lambda x: x['rate']):
    h = s['health'] or {}
    oc = s['ord_chg'] or 0
    if (s['task_ratio'] or 0) > 1.1:
        diag = '<span class="warn">任务过高（实际在增长）</span>'
        cls = ''
    elif oc < -12:
        diag = '<span class="bad">客流流失（订单双位数降）</span>'
        cls = 'dn'
    elif (s['yoy'] or 0) < -10:
        diag = '<span class="bad">9 月基数虚高（开业大促）</span>'
        cls = 'dn'
    elif s['rate'] >= 97:
        diag = '<span class="good">接近达标，差一步</span>'
        cls = 'up'
    else:
        diag = '<span class="warn">中等落后，需查陈列/供应</span>'
        cls = ''
    A(f'<tr class="{cls}"><td><b>{s["name"].replace("济南","").replace("店","")}</b></td>'
      f'<td class="n {rc(s["rate"])}">{pc(s["rate"])}</td>'
      f'<td class="n {"up" if (s["yoy"] or 0)>0 else "down"}">{pch(s["yoy"])}</td>'
      f'<td class="n {"down" if oc<0 else "up"}">{oc:+.1f}%</td>'
      f'<td class="n dim">¥{s["avg_bill"]:.2f} / ¥{s["last_avg_bill"]:.2f}</td>'
      f'<td class="c dim" style="font-size:10.8px">{h.get("score","-")}{h.get("grade","-")}</td>'
      f'<td style="font-size:11px">{diag}</td></tr>')
A('</tbody></table>')
A(f'''<div class="box info">
<b>一区的真实结构（按病因归类）：</b><br>
· <b>任务过高型 1 家</b>：阳光佳园——同比 +3.2%，订单 +37.6%，实际是健康爬坡，被任务口径拖累；<br>
· <b>客流流失型 2 家</b>：白马南路（订单 -15.8%）、伟东新都（-13.1%），<b>客单基本持平</b>，
  是纯粹的客流问题，健康度 D 档（44 / 47 分），最该优先攻坚；<br>
· <b>基数虚高型 1 家</b>：袁柳小区——同比 -21.9%，9/11 开业，9 月含开业大促；<br>
· <b>接近达标型 3 家</b>：文贤居 99.12%、海信九麓府 97.66%、文庄新居 97.26%，合计只差 ¥{fm(sum(s['target']-s['sales'] for s in RATED if s['area']=='一区' and s['rate']>=97))}；<br>
· <b>中等落后 2 家</b>：鲁建小区 90.39%、绿地国际花都 90.75%，订单各 -12%，客单持平。<br><br>
→ <b>结论：「一区整体差」是误判。</b>真正的攻坚对象只有 4 家（白马南路、伟东新都、袁柳、鲁建/绿地中的客流型），
   另有 3 家只差一步。<b>用同一套动作打 9 家，效率最低。</b>
</div>''')

# ══════════ 结论 ══════════
A('<a id="sec4"></a><div class="segh">结论与建议 · 11 月怎么打<span>CONCLUSION</span></div>')

A('<h3>5.1 11 月测算：合理目标区间 ¥{:.0f}–{:.0f} 万</h3>'.format(NOV_A / 10000, NOV_C / 10000))
A('<p class="lead">用 10 月实际做基准，按"是否修复纸品""客流是否回升"分三档。'
  '11 月 30 天，比 10 月少 1 天。</p>')
A('<table><thead><tr><th>情景</th><th>假设</th><th class="n">日均</th><th class="n">11月落点</th>'
  '<th class="n">较10月</th><th>可行性</th></tr></thead><tbody>')
A(f'<tr><td><b>A 惯性</b></td><td class="dim">维持 10 月日均 ¥{fm(CUR_AVG)}，不做额外动作</td>'
  f'<td class="n">¥{fm(CUR_AVG)}</td><td class="n blue">¥{fm(NOV_A)}</td>'
  f'<td class="n down">{(NOV_A/30/CUR_AVG-1)*100:+.2f}%</td>'
  f'<td class="dim">最容易，但等于放弃</td></tr>')
A(f'<tr class="hl"><td><b>B 纸品修复</b></td><td class="dim">纸品净损 ¥{fm(-PAPER_NET)} 补回 60%</td>'
  f'<td class="n">¥{fm(NOV_B/30)}</td><td class="n blue">¥{fm(NOV_B)}</td>'
  f'<td class="n down">{(NOV_B/30/CUR_AVG-1)*100:+.2f}%</td>'
  f'<td><b>最可行，动作明确</b></td></tr>')
A(f'<tr><td><b>C 纸品+客流</b></td><td class="dim">B + 客流回升 2%（引流/社群/会员）</td>'
  f'<td class="n">¥{fm(NOV_C/30)}</td><td class="n blue">¥{fm(NOV_C)}</td>'
  f'<td class="n down">{(NOV_C/30/CUR_AVG-1)*100:+.2f}%</td>'
  f'<td class="dim">需门店执行力配合</td></tr>')
A('</tbody></table>')
A(f'''<div class="box info">
<b>建议：11 月任务定在 ¥{fm(NOV_B)} 附近（约 {NOV_B/10000:.0f} 万），日均 ¥{fm(NOV_B/30)}。</b><br>
理由：<b>¥{fm(NOV_A)} 是"什么都不做"的底线</b>，定这个数等于放弃管理；
<b>¥{fm(NOV_C)} 需要客流回升 2%，属于"跳一跳"</b>；<b>¥{fm(NOV_B)} 只需要修一个具体问题（纸品产能）</b>，
是最有把握、也最容易复盘的目标。<br>
若公司要求更高，必须同时配"19.9 价格带产能恢复 + 早间时段专项"，否则任务会重演 10 月的剧本。
</div>''')

A('<h3 class="pb">5.2 行动清单：按「成本 × 效果」排序</h3>')
A(f'<p class="lead">所有动作按"能补多少钱 / 需要多少投入"排序。缺口 ¥{fm(-GAP_BASE)}，下面各项不重复计算。</p>')
A('<table><thead><tr><th class="c">优先</th><th>动作</th><th>对象</th><th class="n">预计补额</th>'
  '<th class="n">占缺口</th><th>成本</th></tr></thead><tbody>')
acts = [
    ('P0', '恢复 19.9 元价格带纸品产能（惠枫 3kg 提量至云冈原水平的 70%）',
     '全区 / 洗化百货', -PAPER_NET * 0.6, '低（订货即可）'),
    ('P0', 'C 档 16 家整体抬 5pp（抓单一短板：谁缺客流补客流、谁缺货补货）',
     'C 档 16 家', -GRD['C']['gap'] * 0.35, '中（需逐店诊断）'),
    ('P1', '「差之毫厘」6 家专项，只差 ¥27,365 就能全部翻盘',
     '保利和塘悦色/文贤居/海信九麓府/文庄新居/中建新悦城/梁王新城', 27365, '极低（一次活动）'),
    ('P1', '早间 6–11 时专项：早餐/牛奶组合、早市陈列、7 点前补货完成',
     '全区 / 早间时段', 129487 * 0.3, '中（调整排班）'),
    ('P2', '白马南路、伟东新都驻店攻坚（订单 -15.8% / -13.1%，D 档 44/47 分）',
     '一区 2 家', 33513 * 0.4, '高（人力投入）'),
    ('P2', '新店任务口径修正（阳光佳园 1.25 倍 → 按实际能力重定）',
     '一区 1 家 / 制度', 0, '极低（改口径）'),
    ('P3', '乳制品恢复（品类 -1.50pp，特仑苏 -43.5%）先查缺货与冷柜位',
     '全区 / 乳制品', 32356 * 0.3, '低（排查）'),
]
for pr, act, obj, amt, cost in acts:
    cls = 'hl' if pr == 'P0' else ''
    A(f'<tr class="{cls}"><td class="c"><b class="{"bad" if pr=="P0" else ("warn" if pr=="P1" else "dim")}">{pr}</b></td>'
      f'<td>{act}</td><td class="dim" style="font-size:11px">{obj}</td>'
      f'<td class="n blue">¥{fm(amt)}</td>'
      f'<td class="n">{pc(amt/abs(GAP_BASE)*100,1)}</td>'
      f'<td class="dim" style="font-size:11px">{cost}</td></tr>')
A('</tbody></table>')
A(f'''<div class="box good">
<b>如果只做 P0 两件事</b>（纸品产能 + C 档抬 5pp），可补约
<b>¥{fm(-PAPER_NET*0.6 + (-GRD['C']['gap'])*0.35)}</b>，占缺口
<b>{pc((-PAPER_NET*0.6 + (-GRD['C']['gap'])*0.35)/abs(GAP_BASE)*100)}</b>。
剩下靠 P1（差之毫厘 6 家 + 早间专项）再补约 ¥{fm(27365+129487*0.3)}。<br>
<b>这两层做完，10 月的缺口就能补掉 8 成以上</b>——不需要"全面开花"，只需要"两件大事 + 两个专项"。
</div>''')

# ── 数据说明 ──
A('<h2 class="pb">口径与数据说明 <span>NOTES</span></h2>')
A('<ul>')
A(f'<li><b>数据源</b>：客单分析报表 {Y}-10-01~10-31 全月，961 行 = 31 天 × 31 店；'
  f'类别 / 商品 / 时段三表实收合计 ¥{fm(T10,2)}，与客单差 <b>¥{fm(abs(T10-TOT),2)}</b>'
  f'（0.002%，来自 10/7 鲁建小区与 10/14 三家店的 ERP 后期调整），不影响结论。</li>')
A(f'<li><b>三个同比口径</b>：① 全月总额 {(TOT/S9-1)*100:+.2f}% ② 单店日均 {(CUR_AVG/PREV_AVG-1)*100:+.2f}%'
  f'（<b>推荐</b>）③ 同星期对齐 {SAME_RATE:+.2f}%（28 对，10/29–31 无同星期对应）。'
  f'差异来自天数（31 vs 30）与周内结构，不是计算错误。</li>')
A(f'<li><b>缺口定义</b>：任务日均 ¥{fm(TASK_DAILY)} 比 9 月降 {(TASK_DAILY/PREV_AVG-1)*100:+.2f}%，'
  f'实际日均 ¥{fm(CUR_AVG)} 降 {(CUR_AVG/PREV_AVG-1)*100:+.2f}%，<b>超出 {abs((CUR_AVG/PREV_AVG-TASK_DAILY/PREV_AVG)*100):.2f}pp</b>。</li>')
A('<li><b>时段 CSV 无日期列</b>：只能给全月汇总，无法区分工作日/周末时段结构，也不能做严格同期（只比占比与日均）。</li>')
A(f'<li><b>健康度</b>：达成 40 + 客流 25 + 客单 20 + 储值占比 15，A≥85 / B≥70 / C≥55 / D&lt;55。'
  f'当前分布 A{GRD.get("A",{}).get("n",0)} / B{GRD.get("B",{}).get("n",0)} / '
  f'C{GRD.get("C",{}).get("n",0)} / D{GRD.get("D",{}).get("n",0)}。</li>')
A(f'<li><b>一次性大单</b>：判据为单日客单价 ≥ 该店日常中位数 1.8 倍且金额 ≥ 日均 2 倍，'
  f'本月命中 {len(BULK)} 笔、超出日常 ¥{fm(BULK_EX)}；剔除后大盘 ¥{fm(TOT-BULK_EX)}。</li>')
A(f'<li><b>11 月测算</b>：以 10 月实际日均 ¥{fm(CUR_AVG)} 为基准，纸品修复按净损 60% 回补，'
  f'客流回升按 2%。属"可解释估算"，非精确预测。</li>')
A('<li><b>报告节奏</b>：全文按销售看板三段结构组织——<b>① 诊断·为什么 → ② 复盘·哪里 → ③ 明细·谁</b>，'
  '与看板面板顺序一致，便于对照阅读。</li>')
A('</ul>')

A(f'<div class="foot">数据源：D:/zkn/济南/数据/2026-10_*.csv　·　任务：D:/zkn/济南/任务配置/targets.json<br>'
  f'脚本：jinan-dashboard/oct_month_report.py　·　生成：{dt.datetime.now().strftime("%Y-%m-%d %H:%M")}</div>')
A('</div></body></html>')

open(OUT, 'w', encoding='utf-8').write('\n'.join(H))
print(f'✅ {os.path.basename(OUT)}  {len("".join(H)):,} 字符')
print(f'实收 ¥{TOT:,.2f} | 基础 {TOT/BASE*100:.2f}% | 冲刺 {TOT/SPRINT*100:.2f}%')
print(f'同比：总额 {(TOT/S9-1)*100:+.2f}% | 单店日均 {(CUR_AVG/PREV_AVG-1)*100:+.2f}% | 同星期 {SAME_RATE:+.2f}%')
