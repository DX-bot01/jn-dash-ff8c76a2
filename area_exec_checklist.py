# -*- coding: utf-8 -*-
"""
济南区域 2026年11月 · 各区域任务执行清单
自包含：读 11/10 月 CSV + data/monthly.json + 11月任务表
产出：../2026年11月各区域任务执行清单.html
"""
import csv, json, os, datetime as dt
from pathlib import Path
from collections import defaultdict, OrderedDict
import openpyxl

HERE = Path(__file__).resolve().parent
DATA = Path('D:/zkn/济南/数据')
XLSX = Path('D:/xwechat_files/wxid_7henr0i5aaf022_c339/temp/RWTemp/2026-11/'
            '282ea8380783ebe2a554f1b8e390773f/济南11月销售任务表_三档增长_20261103.xlsx')
OUT = HERE.parent / '2026年11月各区域任务执行清单.html'

NOV_DAYS, OCT_DAYS = 30, 31
TIERS = {'老店', '8月新店', '9月新店'}
TOTAL_TARGET = 5364240.00


# ────────────────── 读取 ──────────────────
def dec(p):
    b = Path(p).read_bytes()
    for e in ('utf-8-sig', 'gbk', 'utf-8'):
        try:
            return b.decode(e)
        except Exception:
            pass
    return b.decode('gbk', 'replace')


def num(s):
    try:
        return float(str(s).replace(',', '').strip() or 0)
    except Exception:
        return 0.0


def rdr(fn, key):
    t = dec(DATA / fn)
    raw = [l for l in t.split('\n') if l.strip()]
    hi = next(i for i, l in enumerate(raw[:6]) if key in l and ',' in l)
    return list(csv.DictReader(raw[hi:]))


# 任务表：10月基数 + 档位
ws = openpyxl.load_workbook(XLSX, data_only=True)['11月任务表']
OCT_SALES, TIER_OF = {}, {}
for r in ws.iter_rows(min_row=4, max_row=ws.max_row, values_only=True):
    name = (r[2] or '').strip()
    tier = (r[3] or '').strip()
    if not name.startswith('济南') or tier not in TIERS:
        continue
    OCT_SALES[name] = float(r[4] or 0)
    TIER_OF[name] = tier

MJ = json.load(open(HERE / 'data' / 'monthly.json', encoding='utf-8'))
DT = MJ['daily_track']
AREA_OF = {s['name']: s['area'] for s in MJ['stores']}
MANAGER = {a['name']: a['manager'] for a in DT['areas']}
AREAS = [a['name'] for a in DT['areas']]


def area_of(n):
    n = (n or '').strip()
    for suf in ('（一）', '（停用）', '（一）（停用）'):
        if n.endswith(suf):
            n = n[:-len(suf)]
    if n in AREA_OF:
        return AREA_OF[n]
    if n + '店' in AREA_OF:
        return AREA_OF[n + '店']
    return None


# 分区品类
def cat_mix(fn):
    d = defaultdict(lambda: defaultdict(float))
    for r in rdr(fn, '二级类别'):
        a = area_of(r.get('门店名称'))
        if a:
            d[a][(r.get('二级类别') or '').strip()] += num(r.get('实收金额'))
    return d


# 分区时段
def hr_mix(fn):
    d = defaultdict(lambda: defaultdict(float))
    for r in rdr(fn, '小时'):
        a = area_of(r.get('门店名称'))
        if not a:
            continue
        try:
            h = int((r.get('小时') or '').replace('时', ''))
        except Exception:
            continue
        d[a][h] += num(r.get('实收金额'))
    return d


# 分区充值
def rc_mix(fn):
    d = defaultdict(float)
    for r in rdr(fn, '到账金额'):
        a = area_of(r.get('门店名称'))
        if a:
            d[a] += num(r.get('到账金额'))
    return d


C11, C10 = cat_mix('2026-11_类别销售分析.csv'), cat_mix('2026-10_类别销售分析.csv')
H11, H10 = hr_mix('2026-11_商品时段销售分析.csv'), hr_mix('2026-10_商品时段销售分析.csv')
RC11, RC10 = rc_mix('2026-11_充值销售汇总.csv'), rc_mix('2026-10_充值销售汇总.csv')

ALL11 = sum(sum(v.values()) for v in C11.values())
ALL10 = sum(sum(v.values()) for v in C10.values())
REGION_CAT11 = defaultdict(float)
for v in C11.values():
    for k, x in v.items():
        REGION_CAT11[k] += x
REGION_P11 = {k: v / ALL11 * 100 for k, v in REGION_CAT11.items()}

CATS = ['酒水饮料', '休闲食品', '乳制品', '洗化百货', '调味干货', '冻品', '方便食品', '米面粮油', '现场热食']
GRP = [('早间 06-08', range(6, 9)), ('上午 09-11', range(9, 12)), ('午间 12-14', range(12, 15)),
       ('下午 15-16', range(15, 17)), ('晚高峰 17-21', range(17, 22)), ('夜间 22-23', range(22, 23))]

elapsed = DT['total']['elapsed']
LEFT = NOV_DAYS - elapsed

# ────────────────── 计算 ──────────────────
A = {}
for an in AREAS:
    row = next(x for x in DT['areas'] if x['name'] == an)
    sts = [s for s in DT['stores'] if s['area'] == an]
    oct_s = sum(OCT_SALES.get(s['name'], 0) for s in sts)
    oct_d = oct_s / OCT_DAYS
    need_d = row['month_target'] / NOV_DAYS
    rest_d = (row['month_target'] - row['cum']) / LEFT

    recs = []
    for s in sts:
        n = s['name']
        o = OCT_SALES.get(n, 0)
        nd = s['month_target'] / NOV_DAYS
        od = o / OCT_DAYS if o else 0
        recs.append(dict(name=n.replace('济南', '').replace('店', ''), tier=TIER_OF.get(n, ''),
                         target=s['month_target'], need_daily=nd, oct_daily=od,
                         delta=nd - od, lift=(nd / od - 1) * 100 if od else 0,
                         cum=s['cum'], rate=s['rate'], gap=s['gap'],
                         rest=(s['month_target'] - s['cum']) / LEFT))
    recs.sort(key=lambda x: -x['delta'])
    guard = [s for s in recs if s['rate'] >= 100]
    attack = [s for s in recs if s['rate'] < 100][:5]   # 攻/守互斥

    t11 = sum(C11[an].values())
    p11 = {c: (C11[an].get(c, 0) / t11 * 100 if t11 else 0) for c in CATS}
    _diff = {c: p11[c] - REGION_P11.get(c, 0) for c in CATS}
    strong = [c for c in sorted(CATS, key=lambda c: -_diff[c]) if _diff[c] >= 0.5][:2]
    weak = [c for c in sorted(CATS, key=lambda c: _diff[c]) if _diff[c] <= -0.5][:2]

    h11 = sum(H11[an].values())
    hrs = []
    for nm, hset in GRP:
        pct = sum(H11[an].get(h, 0) for h in hset) / h11 * 100 if h11 else 0
        p10 = sum(H10[an].get(h, 0) for h in hset) / sum(H10[an].values()) * 100 if sum(H10[an].values()) else 0
        hrs.append(dict(name=nm, pct=pct, pp=pct - p10, target=rest_d * pct / 100))

    A[an] = dict(
        manager=MANAGER[an], n=row['stores'], target=row['month_target'],
        oct=oct_s, need_daily=need_d, oct_daily=oct_d,
        lift_daily=(need_d / oct_d - 1) * 100, lift_month=(row['month_target'] / oct_s - 1) * 100,
        cum=row['cum'], cum_target=row['cum_target'], rate=row['rate'], gap=row['gap'],
        rest_daily=rest_d, rest_lift=(rest_d / oct_d - 1) * 100,
        n9=sum(1 for s in sts if TIER_OF.get(s['name']) == '9月新店'),
        n8=sum(1 for s in sts if TIER_OF.get(s['name']) == '8月新店'),
        attack=attack, guard=guard,
        p11=p11, strong=strong, weak=weak, cat_total=t11,
        hrs=hrs, rc11=RC11[an], rc10=RC10[an],
        rc_daily11=RC11[an] / elapsed, rc_daily10=RC10[an] / OCT_DAYS,
    )

TOT_CUM = sum(v['cum'] for v in A.values())
TOT_GAP = TOT_CUM - TOTAL_TARGET
TOT_REST = (TOTAL_TARGET - TOT_CUM) / LEFT
OCT_ALL = sum(v['oct'] for v in A.values())


def fm(v, d=0):
    return f'{v:,.{d}f}'


def pc(v, d=2):
    return f'{v:.{d}f}%'


def sgn(v, d=0):
    return ('-' if v < 0 else '+') + '¥' + fm(abs(v), d)


def rc(p):
    return 'ok' if p >= 100 else ('warn' if p >= 88 else 'bad')


# ────────────────── HTML ──────────────────
CSS = """
*{box-sizing:border-box}
body{margin:0;background:#f4f6fa;color:#1b2432;
 font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;
 font-size:13px;line-height:1.62;-webkit-print-color-adjust:exact;print-color-adjust:exact}
.page{max-width:1120px;margin:0 auto;padding:30px 34px 60px}
h1{font-size:25px;margin:0 0 6px;letter-spacing:.5px}
h1 em{font-style:normal;color:#1d4ed8}
.sub{color:#5b6b82;font-size:11.5px;line-height:1.8}
.hr{height:3px;background:linear-gradient(90deg,#1d4ed8,#0ea5e9,#e2e8f3);border-radius:2px;margin:16px 0 22px}
h2{font-size:16.5px;margin:30px 0 10px;padding:9px 13px;background:#fff;border-left:5px solid #1d4ed8;
 border-radius:0 8px 8px 0;box-shadow:0 1px 3px rgba(16,32,60,.07)}
h2 span{float:right;font-size:10px;color:#94a3b8;letter-spacing:1.8px;font-weight:400;padding-top:4px}
h3{font-size:13.5px;margin:18px 0 7px;color:#123a7a}
h4{font-size:12.5px;margin:13px 0 5px;color:#334155}
p{margin:7px 0}
.lead{background:#fff;border-radius:8px;padding:10px 13px;color:#3a4a60;box-shadow:0 1px 3px rgba(16,32,60,.06)}
.card{background:#fff;border-radius:10px;padding:14px 16px;margin:12px 0;box-shadow:0 1px 4px rgba(16,32,60,.08)}
.box{border-radius:9px;padding:12px 15px;margin:11px 0;font-size:12.6px}
.box.bad{background:#fef2f2;border-left:4px solid #dc2626}
.box.warn{background:#fffbeb;border-left:4px solid #f59e0b}
.box.ok{background:#f0fdf4;border-left:4px solid #16a34a}
.box.info{background:#eff6ff;border-left:4px solid #2563eb}
.box h3{margin:0 0 6px;color:inherit}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:11px;margin:14px 0}
.kpi{background:#fff;border-radius:10px;padding:12px 14px;box-shadow:0 1px 4px rgba(16,32,60,.08);border-top:3px solid #1d4ed8}
.kpi.bad{border-top-color:#dc2626}.kpi.warn{border-top-color:#f59e0b}.kpi.ok{border-top-color:#16a34a}
.kpi .k{font-size:10.5px;color:#64748b}
.kpi .v{font-size:21px;font-weight:700;margin:2px 0;letter-spacing:-.4px}
.kpi .n{font-size:10.5px;color:#7c8ba1}
table{width:100%;border-collapse:collapse;background:#fff;border-radius:9px;overflow:hidden;
 box-shadow:0 1px 4px rgba(16,32,60,.07);margin:9px 0;font-size:12px}
th{background:#eef3fb;color:#123a7a;font-weight:600;padding:7px 8px;text-align:left;
 border-bottom:2px solid #d8e3f3;font-size:11.5px;white-space:nowrap}
td{padding:6px 8px;border-bottom:1px solid #eff3f9;vertical-align:top}
tr:last-child td{border-bottom:none}
tr.hl{background:#f8fbff}
tr.dn{background:#fffafa}
.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.c{text-align:center}
.dim{color:#8494ab}
.blue{color:#1d4ed8;font-weight:600}
.up{color:#dc2626;font-weight:600}
.down{color:#16a34a;font-weight:600}
.bad{color:#dc2626;font-weight:600}
.warn{color:#d97706;font-weight:600}
.good{color:#16a34a;font-weight:600}
.ok{color:#16a34a;font-weight:600}
.tag{display:inline-block;padding:1px 7px;border-radius:20px;font-size:10.5px;font-weight:600}
.tag.b{background:#fee2e2;color:#b91c1c}
.tag.w{background:#fef3c7;color:#b45309}
.tag.g{background:#dcfce7;color:#15803d}
.tag.n{background:#e2e8f0;color:#475569}
.sec{background:#fff;border-radius:11px;padding:4px 18px 16px;margin:16px 0;
 box-shadow:0 1px 5px rgba(16,32,60,.08);border-top:4px solid #1d4ed8}
.sec.a2{border-top-color:#0891b2}.sec.a3{border-top-color:#0d9488}.sec.a4{border-top-color:#dc2626}
.sech{display:flex;align-items:baseline;gap:10px;padding:12px 0 6px;border-bottom:1px dashed #e2e8f0;margin-bottom:8px}
.sech b{font-size:17px}.sech small{color:#7c8ba1;font-size:11px}
.chk{list-style:none;padding:0;margin:6px 0}
.chk li{position:relative;padding:5px 0 5px 25px;border-bottom:1px dashed #eef2f8;font-size:12.4px}
.chk li:last-child{border-bottom:none}
.chk li:before{content:'';position:absolute;left:0;top:8px;width:13px;height:13px;border:1.6px solid #94a3b8;border-radius:3px}
.chk li b{color:#123a7a}
.two{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.foot{margin-top:26px;padding-top:12px;border-top:1px solid #dde5f0;color:#8494ab;font-size:10.5px;line-height:1.8}
@media print{
 body{background:#fff;font-size:11.4px}
 .page{max-width:none;padding:12px 14px}
 h2{page-break-after:avoid}.sec{page-break-inside:avoid;box-shadow:none;border:1px solid #dbe4f0}
 table{page-break-inside:auto;box-shadow:none;border:1px solid #dbe4f0}
 tr{page-break-inside:avoid}
 .kpis{page-break-inside:avoid}
}
"""

H = []
Ap = H.append
Ap('<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">')
Ap('<title>济南区域 2026年11月 各区域任务执行清单</title>')
Ap(f'<style>{CSS}</style></head><body><div class="page">')

# 封面
Ap('<h1>济南区域 · 2026 年 11 月 <em>各区域任务执行清单</em></h1>')
Ap('<div class="sub">')
Ap(f'周期 <b>2026-11-01 ~ 11-30</b>（<b>30 天</b>）　·　31 家门店 · 四区　·　'
   f'数据截至 <b>11-02</b>（已过 {elapsed} 天 / 剩余 {LEFT} 天）　·　营收流水口径（不看毛利）')
Ap('<br>用途：下发给四位区域经理，按「区域 → 门店 → 品类 → 时段 → 客流客单 → 充值」逐项执行并验收')
Ap('</div><div class="hr"></div>')

# ── 一、先对齐三个数 ──
Ap('<h2>一、先对齐三个数：为什么"只涨 9%"其实要"干 +12.65%"<span>CALIBER</span></h2>')
Ap('<div class="kpis">')
Ap(f'<div class="kpi"><div class="k">11 月基础任务</div><div class="v">¥{fm(TOTAL_TARGET/10000,1)}万</div>'
   f'<div class="n">日均 ¥{fm(TOTAL_TARGET/NOV_DAYS)}（÷30 天）</div></div>')
Ap(f'<div class="kpi warn"><div class="k">vs 10 月实际（月额）</div><div class="v">+{pc(TOTAL_TARGET/OCT_ALL*100-100)}</div>'
   f'<div class="n">10 月 ¥{fm(OCT_ALL/10000,1)}万</div></div>')
Ap(f'<div class="kpi bad"><div class="k">vs 10 月实际（<u>日均</u>）</div><div class="v">+{pc((TOTAL_TARGET/NOV_DAYS)/(OCT_ALL/OCT_DAYS)*100-100)}</div>'
   f'<div class="n">10 月日均 ¥{fm(OCT_ALL/OCT_DAYS)}</div></div>')
Ap(f'<div class="kpi bad"><div class="k">前 2 天达成</div><div class="v">{pc(TOT_CUM/TOTAL_TARGET*100)}</div>'
   f'<div class="n">累计 ¥{fm(TOT_CUM)}</div></div>')
Ap('</div>')

Ap(f'''<div class="box bad">
<b>这是本月最容易被忽略的一件事：10 月 31 天、11 月 30 天。任务总额只比 10 月实际高
{pc(TOTAL_TARGET/OCT_ALL*100-100)}，但日均要求提高了 <u>{pc((TOTAL_TARGET/NOV_DAYS)/(OCT_ALL/OCT_DAYS)*100-100)}</u>。</b><br>
换句话说：<b>11 月每一天都要比 10 月的平均一天多卖 ¥{fm(TOTAL_TARGET/NOV_DAYS-OCT_ALL/OCT_DAYS)}</b>，
少一天不是"少卖一天"，而是"每一天都要更用力"。<b>下达任务时请按日均说，不要只报总额涨幅，否则门店会低估难度。</b>
</div>''')

Ap('<h3>1.1 前三天的进度（真实起点）</h3>')
Ap('<table><thead><tr><th>项</th><th class="n">金额</th><th>说明</th></tr></thead><tbody>')
Ap(f'<tr><td>已过 {elapsed} 天累计</td><td class="n blue">¥{fm(TOT_CUM)}</td>'
   f'<td class="dim">11/1 周日 ¥175,461 + 11/2 周一 ¥135,699</td></tr>')
Ap(f'<tr><td>按日均应达（{elapsed} 天）</td><td class="n dim">¥{fm(TOTAL_TARGET/NOV_DAYS*elapsed)}</td>'
   f'<td class="dim">¥{fm(TOTAL_TARGET/NOV_DAYS)} × {elapsed}</td></tr>')
Ap(f'<tr class="hl"><td><b>进度差</b></td><td class="n bad"><b>{sgn(TOT_GAP)}</b></td>'
   f'<td>达成率 <b>{pc(TOT_CUM/(TOTAL_TARGET/NOV_DAYS*elapsed)*100)}</b>，落后时间进度 '
   f'{pc((TOTAL_TARGET/NOV_DAYS*elapsed-TOT_CUM)/(TOTAL_TARGET/NOV_DAYS*elapsed)*100)}</td></tr>')
Ap(f'<tr><td><b>剩余 {LEFT} 天日均需达</b></td><td class="n blue"><b>¥{fm(TOT_REST)}</b></td>'
   f'<td>比 10 月日均 ¥{fm(OCT_ALL/OCT_DAYS)} 需提升 <b class="bad">'
   f'{pc(TOT_REST/(OCT_ALL/OCT_DAYS)*100-100)}</b></td></tr>')
Ap('</tbody></table>')
Ap(f'<p class="dim" style="font-size:11px">注：11/1 是周日、11/2 是周一，两天含一个周末高点；'
   f'随着工作日增多，日均会自然下移，<b>不要用前两天日均去推全月</b>，以「剩余日均需达」为准。</p>')

# ── 二、四区总表 ──
Ap('<h2>二、四区总表：谁的压力最大<span>OVERVIEW</span></h2>')
Ap('<table><thead><tr><th>区域</th><th class="c">经理</th><th class="n">店数</th>'
   '<th class="n">月任务</th><th class="n">任务日均</th><th class="n">10月日均</th>'
   '<th class="n">日均需增</th><th class="n">前2天</th><th class="n">达成</th>'
   '<th class="n">缺口</th><th class="n">剩余日均需达</th><th class="n">较10月需增</th></tr></thead><tbody>')
for an in AREAS:
    v = A[an]
    Ap(f'<tr><td><b>{an}</b></td><td class="c dim">{v["manager"]}</td><td class="n">{v["n"]}</td>'
       f'<td class="n">¥{fm(v["target"])}</td><td class="n">¥{fm(v["need_daily"])}</td>'
       f'<td class="n dim">¥{fm(v["oct_daily"])}</td>'
       f'<td class="n {"bad" if v["lift_daily"]>13 else "warn"}">+{pc(v["lift_daily"])}</td>'
       f'<td class="n">¥{fm(v["cum"])}</td>'
       f'<td class="n {rc(v["rate"])}"><b>{pc(v["rate"])}</b></td>'
       f'<td class="n down">{sgn(v["gap"])}</td>'
       f'<td class="n blue"><b>¥{fm(v["rest_daily"])}</b></td>'
       f'<td class="n bad">+{pc(v["rest_lift"])}</td></tr>')
Ap(f'<tr class="hl"><td><b>合计</b></td><td class="c"></td><td class="n">31</td>'
   f'<td class="n">¥{fm(TOTAL_TARGET)}</td><td class="n">¥{fm(TOTAL_TARGET/NOV_DAYS)}</td>'
   f'<td class="n dim">¥{fm(OCT_ALL/OCT_DAYS)}</td>'
   f'<td class="n warn">+{pc((TOTAL_TARGET/NOV_DAYS)/(OCT_ALL/OCT_DAYS)*100-100)}</td>'
   f'<td class="n">¥{fm(TOT_CUM)}</td>'
   f'<td class="n bad"><b>{pc(TOT_CUM/(TOTAL_TARGET/NOV_DAYS*elapsed)*100)}</b></td>'
   f'<td class="n down">{sgn(TOT_GAP)}</td>'
   f'<td class="n blue"><b>¥{fm(TOT_REST)}</b></td>'
   f'<td class="n bad">+{pc(TOT_REST/(OCT_ALL/OCT_DAYS)*100-100)}</td></tr>')
Ap('</tbody></table>')

_press = sorted(AREAS, key=lambda a: -A[a]['rest_lift'])
Ap(f'''<div class="box warn">
<b>压力排序（按「剩余日均需达 ÷ 10 月日均」）：</b>
{' ＞ '.join(f'{a} <b>+{pc(A[a]["rest_lift"])}</b>' for a in _press)}。<br>
<b>一区压力最大（+{pc(A["一区"]["rest_lift"])}）</b>——它是全区第一大区（¥{fm(A["一区"]["target"])}），
占比 {pc(A["一区"]["target"]/TOTAL_TARGET*100)}，而且前 2 天只做到 {pc(A["一区"]["rate"])}；<br>
<b>四区次之（+{pc(A["四区"]["rest_lift"])}）</b>——虽然它是 10 月完成率最高的区（97.73%），
但 11 月任务加了 9.53%，加上前 2 天只有 {pc(A["四区"]["rate"])}，压力并不小。
</div>''')

# ── 三、分区执行清单 ──
Ap('<h2>三、分区执行清单（按人下发）<span>BY AREA</span></h2>')
Ap('<p class="lead">每个区按 6 个维度拆：<b>① 任务缺口 ② 门店名单 ③ 品类 ④ 时段 ⑤ 客流×客单 ⑥ 充值</b>，'
   '最后附本周打勾动作。<b>红色=必攻，黄色=需盯，绿色=守住。</b></p>')

for idx, an in enumerate(AREAS, 2):
    v = A[an]
    Ap(f'<div class="sec a{idx}">')
    Ap(f'<div class="sech"><b>{an} · {v["manager"]}</b>'
       f'<small>{v["n"]} 家门店（9月新店 {v["n9"]} / 8月新店 {v["n8"]}）｜'
       f'月任务 ¥{fm(v["target"])}｜前 2 天 {pc(v["rate"])}｜缺口 {sgn(v["gap"])}</small></div>')

    # ① 任务缺口
    Ap('<h3>① 任务缺口：每天要多卖多少</h3>')
    Ap('<table><thead><tr><th>口径</th><th class="n">数值</th><th>含义</th></tr></thead><tbody>')
    Ap(f'<tr><td>月任务</td><td class="n blue">¥{fm(v["target"])}</td>'
       f'<td class="dim">10 月实际 ¥{fm(v["oct"])}，月额需增 <b>+{pc(v["lift_month"])}</b></td></tr>')
    Ap(f'<tr><td>任务日均（÷30）</td><td class="n">¥{fm(v["need_daily"])}</td>'
       f'<td class="dim">10 月日均 ¥{fm(v["oct_daily"])} → <b class="bad">需 +{pc(v["lift_daily"])}</b></td></tr>')
    Ap(f'<tr class="hl"><td><b>剩余 {LEFT} 天日均需达</b></td><td class="n bad"><b>¥{fm(v["rest_daily"])}</b></td>'
       f'<td>已落后 {sgn(v["gap"])}，后续要补回来 → <b class="bad">比 10 月日均 +{pc(v["rest_lift"])}</b></td></tr>')
    Ap(f'<tr><td>已完成 / 应达</td><td class="n">{pc(v["rate"])}</td>'
       f'<td class="dim">累计 ¥{fm(v["cum"])} / 应达 ¥{fm(v["cum_target"])}</td></tr>')
    Ap('</tbody></table>')

    # ② 门店名单
    Ap('<h3>② 门店名单：谁必攻、谁守住</h3>')
    if v['attack']:
        Ap(f'<p style="font-size:12px">按「任务日均 − 10 月日均」排序，<b>前 {len(v["attack"])} 家是本区必须加量的门店</b>'
           f'（合计要加 ¥{fm(sum(s["delta"] for s in v["attack"]))}/天）。</p>')
    else:
        Ap('<p style="font-size:12px">本区全部门店前 2 天均已超前，重点是<b>守住不回落</b>。</p>')
    Ap('<table><thead><tr><th class="c">档</th><th>门店</th><th class="c">批次</th>'
       '<th class="n">月任务</th><th class="n">需日均</th><th class="n">10月日均</th>'
       '<th class="n">每天要加</th><th class="n">需增</th><th class="n">前2天达成</th><th class="n">剩余需日均</th></tr></thead><tbody>')
    for s in v['attack']:
        cls = 'bad' if s['lift'] > 15 else ('warn' if s['lift'] > 11 else '')
        Ap(f'<tr><td class="c"><span class="tag b">攻</span></td><td><b>{s["name"]}</b></td>'
           f'<td class="c dim" style="font-size:10.5px">{s["tier"]}</td>'
           f'<td class="n">¥{fm(s["target"])}</td><td class="n">¥{fm(s["need_daily"])}</td>'
           f'<td class="n dim">¥{fm(s["oct_daily"])}</td>'
           f'<td class="n up"><b>{sgn(s["delta"])}</b></td>'
           f'<td class="n {cls}">+{pc(s["lift"],1)}</td>'
           f'<td class="n {rc(s["rate"])}">{pc(s["rate"])}</td>'
           f'<td class="n blue">¥{fm(s["rest"])}</td></tr>')
    if v['guard']:
        Ap('<tr><td colspan="10" class="dim c" style="font-size:10.5px">— 以下门店前 2 天已超前，本月任务是「守住」 —</td></tr>')
        for s in v['guard']:
            Ap(f'<tr class="hl"><td class="c"><span class="tag g">守</span></td><td><b>{s["name"]}</b></td>'
               f'<td class="c dim" style="font-size:10.5px">{s["tier"]}</td>'
               f'<td class="n">¥{fm(s["target"])}</td><td class="n">¥{fm(s["need_daily"])}</td>'
               f'<td class="n dim">¥{fm(s["oct_daily"])}</td>'
               f'<td class="n dim">{sgn(s["delta"])}</td>'
               f'<td class="n dim">+{pc(s["lift"],1)}</td>'
               f'<td class="n ok">{pc(s["rate"])}</td>'
               f'<td class="n blue">¥{fm(s["rest"])}</td></tr>')
    Ap('</tbody></table>')

    # ③ 品类
    Ap('<h3>③ 品类动作：本区结构特点决定主推方向</h3>')
    Ap('<table><thead><tr><th>品类</th><th class="n">本区 11月占比</th><th class="n">全区占比</th>'
       '<th class="n">相对强弱</th><th class="n">本区 2 天实收</th><th>动作</th></tr></thead><tbody>')
    _order = sorted(CATS, key=lambda c: -(v['p11'][c] - REGION_P11.get(c, 0)))
    for c in CATS:
        diff = v['p11'][c] - REGION_P11.get(c, 0)
        if diff >= 0.5:
            act, tag = '主力品类，<b>占位与库存优先保障</b>', '<span class="tag g">强项</span>'
        elif diff <= -0.5:
            act, tag = '低于全区，<b>查陈列面/是否断货</b>', '<span class="tag w">弱项</span>'
        else:
            act, tag = '维持', '<span class="tag n">—</span>'
        Ap(f'<tr><td>{c}</td><td class="n">{pc(v["p11"][c])}</td>'
           f'<td class="n dim">{pc(REGION_P11.get(c,0))}</td>'
           f'<td class="n {"up" if diff>0 else "down"}">{diff:+.2f}pp</td>'
           f'<td class="n">¥{fm(v["cat_total"]*v["p11"][c]/100)}</td>'
           f'<td class="c" style="font-size:11px">{tag} <span class="dim">{act}</span></td></tr>')
    Ap('</tbody></table>')
    _sp = '、'.join(f'<b>{c}</b>' for c in v['strong']) or '无（结构基本与全区一致）'
    _wp = '、'.join(f'<b>{c}</b>' for c in v['weak']) or '无（无明显短板）'
    Ap(f'<p class="dim" style="font-size:11px">结构强项（高于全区 ≥0.5pp）：{_sp}，是天然主推；'
       f'结构短板（低于全区 ≥0.5pp）：{_wp}，优先查「是不是缺货/陈列被挤」。'
       f'（11 月仅 2 天样本，品类占比受周末结构影响，方向参考为主）</p>')

    # ④ 时段
    Ap('<h3>④ 时段动作：把缺口摊到小时</h3>')
    Ap(f'<p style="font-size:12px">按本区时段结构，把「剩余日均需达 ¥{fm(v["rest_daily"])}」拆到各时段，'
       f'下面每个数字就是<b>该时段每天要做到的金额</b>。</p>')
    Ap('<table><thead><tr><th>时段组</th><th class="n">本区占比</th><th class="n">较10月</th>'
       '<th class="n">该时段日均目标</th><th>动作</th></tr></thead><tbody>')
    _act = {'早间 06-08': '早餐/牛奶组合；<b>7 点前完成补货</b>',
            '上午 09-11': '纸品蛋品主推位常驻，19.9 纸带动线深处',
            '午间 12-14': '主食+饮料组合，提客单',
            '下午 15-16': '社区团购/社群接龙截单点',
            '晚高峰 17-21': '<b>收银全开、热食不断货、店长在场</b>',
            '夜间 22-23': '留 1 人，不提前闭店'}
    for h in v['hrs']:
        Ap(f'<tr><td><b>{h["name"]}</b></td><td class="n">{pc(h["pct"],1)}</td>'
           f'<td class="n {"up" if h["pp"]>0 else "down"}">{h["pp"]:+.1f}pp</td>'
           f'<td class="n blue">¥{fm(h["target"])}</td>'
           f'<td style="font-size:11px">{_act.get(h["name"],"")}</td></tr>')
    Ap('</tbody></table>')

    # ⑤ 客流×客单
    Ap('<h3>⑤ 客流 × 客单：两条路走哪条</h3>')
    Ap(f'''<div class="box info">
本区剩余日均需达 <b>¥{fm(v["rest_daily"])}</b>，比 10 月日均 <b>+{pc(v["rest_lift"])}</b>。三条可选路径（选 1–2 条，不要都压）：<br>
· <b>纯客流</b>：订单量需 <b>+{pc(v["rest_lift"])}</b>（按 10 月客单价不变算）；<br>
· <b>纯客单</b>：客单价需 <b>+{pc(v["rest_lift"])}</b>（靠酒水/乳品/纸品高单价品类拉）；<br>
· <b>组合（推荐）</b>：客流 +{pc(v["rest_lift"]/2)}、客单 +{pc(v["rest_lift"]/2)}，
压力分散一半，<b>且客单提升要靠品类结构而不是直接涨价</b>——10 月客单已经跌了 2.23%，
再硬提价只会加速掉客流。
</div>''')

    # ⑥ 充值
    Ap('<h3>⑥ 充值 / 会员：这是唯一能主动造的钱</h3>')
    _rcg = (v['rc_daily11'] / v['rc_daily10'] - 1) * 100 if v['rc_daily10'] else 0
    Ap(f'<table><thead><tr><th>项</th><th class="n">本区</th><th>说明</th></tr></thead><tbody>')
    Ap(f'<tr><td>11/1–2 充值到账</td><td class="n blue">¥{fm(v["rc11"])}</td>'
       f'<td class="dim">日均 ¥{fm(v["rc_daily11"])}</td></tr>')
    Ap(f'<tr><td>10 月日均</td><td class="n dim">¥{fm(v["rc_daily10"])}</td>'
       f'<td class="dim">环比 <b class="{"good" if _rcg>0 else "bad"}">{_rcg:+.1f}%</b></td></tr>')
    Ap(f'<tr class="hl"><td><b>本月充值目标（建议）</b></td><td class="n blue"><b>¥{fm(v["rc_daily11"]*LEFT)}</b></td>'
       f'<td class="dim">按当前日均 × 剩余 {LEFT} 天；<b>充值不计入销售任务，但能提前锁定现金流</b></td></tr>')
    Ap('</tbody></table>')

    # ⑦ 本周动作
    Ap('<h3>⑦ 本周打勾动作（11/3–11/9）</h3>')
    Ap('<ul class="chk">')
    s0 = v['attack'][0]
    Ap(f'<li><b>{s0["name"]} 一对一诊断</b>：目标日均 ¥{fm(s0["need_daily"])}（现 ¥{fm(s0["oct_daily"])}，'
       f'要加 {sgn(s0["delta"])}/天）——现场看陈列、库存、人流 3 次（早/午/晚各 1 次）</li>')
    if len(v['attack']) > 1:
        s1 = v['attack'][1]
        Ap(f'<li><b>{s1["name"]} 加量方案</b>：需日均 ¥{fm(s1["need_daily"])}（要加 {sgn(s1["delta"])}/天），'
           f'本周至少落地 1 个具体动作（堆头/秒杀/团购）</li>')
    if v['strong']:
        Ap(f'<li><b>{"、".join(v["strong"])} 主推位确认</b>：本区强项，确保排面不减、不断货</li>')
    if v['weak']:
        Ap(f'<li><b>{"、".join(v["weak"])} 断货/陈列排查</b>：占比低于全区，先确认是"卖不动"还是"没货卖"</li>')
    Ap(f'<li><b>早间 06–08 时段专项</b>：目标 ¥{fm(next(h["target"] for h in v["hrs"] if h["name"]=="早间 06-08"))}/天，'
       f'确认 7 点前补货完成、早餐组合到位</li>')
    Ap(f'<li><b>晚高峰 17–21 时段保障</b>：目标 ¥{fm(next(h["target"] for h in v["hrs"] if h["name"]=="晚高峰 17-21"))}/天，'
       f'收银全开、热食不断档</li>')
    Ap(f'<li><b>充值推动</b>：本周充值不低于 ¥{fm(v["rc_daily11"]*7)}（按日均 ¥{fm(v["rc_daily11"])} × 7 天）</li>')
    Ap(f'<li><b>周复盘</b>：11/10 上午提交本区「7 天实收 / 达成率 / 缺口变化 / 下周补法」一页纸</li>')
    Ap('</ul>')
    Ap('</div>')

# ── 四、全区共性 ──
Ap('<h2>四、全区共性动作（四区都要做，不因区域不同而变）<span>COMMON</span></h2>')
Ap('<div class="card"><ul class="chk">')
Ap('<li><b>19.9 元纸品价格带不断货</b>——10 月最大的单一失血点是纸品 SKU 换血（云冈 3kg 退出，'
   '新 SKU 只承接 25.8% 的量，净损 ¥173,823，占 10 月跌幅 40%）。11 月必须保证 19.9 价格带有货、有排面</li>')
Ap('<li><b>乳制品优先排查</b>——10 月乳制品占比 -1.50pp、特仑苏 -43.5%，是客单价下滑的主因之一；'
   '乳品是"断货即丢失销售"的品类，查冷柜位与库存</li>')
Ap('<li><b>早间 6–11 时是真正的漏斗</b>——10 月早间 -22.82%、上午 -16.77%，而晚高峰只 -9.12%。'
   '过去"主抓晚高峰"的思路要改：<b>白天才是增量</b></li>')
Ap('<li><b>酒水饮料不要按「跌」处理</b>——11 月占比虽然较 10 月降 4–5pp，那是国庆饮料高峰退潮+天气转凉，'
   '属于季节性；<b>酒类（汾酒等）实际在涨</b>，不要一刀切砍酒水排面</li>')
Ap('<li><b>冬令品类要上位</b>——调味干货 +54.9%、米面粮油 +44.8%（11/1-2 vs 10/1-2），'
   '天冷囤货结构已经切换，<b>这几类的排面要扩，别沿用 10 月陈列图</b></li>')
Ap('<li><b>任务按日均下达，不按总额</b>——本月总额只涨 9.02%，但日均要涨 12.65%，'
   '门店容易低估；<b>所有日报/周报都报"日均达成率"</b></li>')
Ap('<li><b>五份报表连着导</b>——本次客单与其他三表差 ¥3,300（1.06%），原因是导出时点差 4 小时；'
   '今后同一批一次导完，避免日报与品类口径打架</li>')
Ap('<li><b>新店（9月/8月开业 6 家）单独跟</b>——任务增幅最高（+18%/+12%），'
   '其中袁柳、阳光佳园、泰悦、锦绣泉城这 4 家任务增量最大，是全区增量的主要来源</li>')
Ap('</ul></div>')

# ── 五、周度节奏 ──
Ap('<h2>五、周度节奏与验收标准<span>CADENCE</span></h2>')
Ap('<table><thead><tr><th>时间</th><th>动作</th><th>验收标准</th></tr></thead><tbody>')
Ap('<tr><td><b>每周一 09:00</b></td><td>区域经理报本周「日均需达 / 上周实际 / 缺口变化」</td>'
   '<td>缺口不得比上周扩大</td></tr>')
Ap('<tr><td><b>每日 18:00</b></td><td>店长报当日进度（累计占月任务 %）</td>'
   '<td>日均达成 ≥ 95%，连续 2 天 <90% 触发区经理驻店</td></tr>')
Ap('<tr><td><b>每周三</b></td><td>品类结构复盘（重点看调味/粮油/乳品/纸品）</td>'
   '<td>强项品类占比不下滑；弱项品类查明是否缺货</td></tr>')
Ap('<tr><td><b>每周五</b></td><td>周末备货与排班（周六是周内最高峰）</td>'
   '<td>周六前完成补货，晚高峰收银全开</td></tr>')
Ap('<tr><td><b>11/15 中点</b></td><td>月中校准会：按前 15 天日均推全月落点</td>'
   '<td>若推演 <95%，立即启动「差之毫厘」门店专项</td></tr>')
Ap('<tr><td><b>11/25</b></td><td>月末冲刺排期（最后 5 天）</td>'
   '<td>锁定主推单品、堆头、社群档期</td></tr>')
Ap('</tbody></table>')

# ── 六、口径说明 ──
Ap('<h2>六、口径与说明<span>NOTES</span></h2>')
Ap('<ul style="font-size:11.8px;color:#3a4a60">')
Ap(f'<li><b>任务口径</b>：11 月基础任务 ¥{fm(TOTAL_TARGET,2)}，三档增长法（基数=各店 10 月实收）——'
   f'9 月开业 3 家 +18.00%、8 月开业 3 家 +12.00%、开业>3 个月 25 家 +7.5054%；'
   f'冲刺任务 ¥5,525,167.20（= 基础×1.03）。日均 = 月度 ÷ <b>30 天</b>。</li>')
Ap(f'<li><b>「日均需增」的两层含义</b>：① 任务日均 vs 10 月日均 = <b>+12.65%</b>（任务本身的要求）；'
   f'② 剩余日均需达 vs 10 月日均 = <b>+{pc(TOT_REST/(OCT_ALL/OCT_DAYS)*100-100)}</b>（把前 2 天缺口补回来后的要求）。'
   f'两个都要说，门店容易只听到第一个。</li>')
Ap('<li><b>数据窗口</b>：销售实收取自 11/1–11/2（2 天）；品类/时段结构对比用 10 月全月做基期，'
   '仅作方向参考（2 天样本含周末结构偏差）。</li>')
Ap('<li><b>门店名</b>：以 11 月任务表写法为准（不带「（一）」后缀；梁王新城带「店」字），'
   'ERP 导出的变体已在转换环节归一。</li>')
Ap('<li><b>充值</b>：不计入销售任务口径，单独跟踪；「本月充值目标（建议）」是按当前日均外推的参考值，'
   '不是公司下达指标。</li>')
Ap('</ul>')

Ap(f'<div class="foot">数据源：D:/zkn/济南/数据/2026-11_*.csv、2026-10_*.csv　·　'
   f'任务：D:/zkn/济南/任务配置/targets.json（11月）<br>'
   f'脚本：jinan-dashboard/area_exec_checklist.py　·　生成：{dt.datetime.now().strftime("%Y-%m-%d %H:%M")}</div>')
Ap('</div></body></html>')

OUT.write_text('\n'.join(H), encoding='utf-8')
print(f'✅ {OUT.name}  {len("".join(H)):,} 字符')
for an in AREAS:
    v = A[an]
    print(f'  {an} {v["manager"]}: 任务 ¥{fm(v["target"])} 前2天 {pc(v["rate"])} '
          f'缺口 {sgn(v["gap"])} 剩余日均 ¥{fm(v["rest_daily"])} (+{pc(v["rest_lift"])})')
