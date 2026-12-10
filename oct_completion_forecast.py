# -*- coding: utf-8 -*-
"""
济南 10 月完成度预测报告（截至 2026-10-18）
用法: python oct_completion_forecast.py
数据源: data/monthly.json（convert.py 生成）
产出:   ../2026年10月完成度预测报告.html
"""
import json, datetime as dt
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / 'data' / 'monthly.json'
OUT = HERE.parent / '2026年10月完成度预测报告.html'

TGT = 5240769.00          # 10月基础任务
SPR = 5397992.06          # 10月冲刺任务（基础×1.03）
MONTH_DAYS = 31
CUTOFF = dt.date(2026, 10, 18)
WD = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']

# ── 补货因子（2026-10-19 到货）──────────────────────────────
# 洗化百货 = 纸品所在大类；蛋品 = 鸡蛋所在大类
REFILL = {
    '洗化百货': {'rate': 0.70, 'note': '19.9 元六斤纸到货，按恢复至上月同期 70% 计（价格带下移，其余纸品单价更高）'},
    '蛋品':     {'rate': 0.90, 'note': '鸡蛋到货，高频刚需，按恢复至上月同期 90% 计'},
}

m = json.load(open(DATA, encoding='utf-8'))
cur = m['total_sales']
prev = m['last_period_sales']
dr = m['daily_revenue']
labels, daily = dr['labels'], dr['cur']
elapsed = len(daily)
left_days = MONTH_DAYS - elapsed

# ── 星期结构（本期实测）──
by_wd = {w: [] for w in range(7)}
for i, lb in enumerate(labels):
    d = dt.date(2026, int(('10' if '/' in lb else '10')), int(lb.split('/')[-1]))
    by_wd[d.weekday()].append(daily[i])
wd_avg = {w: (sum(v) / len(v) if v else 0) for w, v in by_wd.items()}

# 剩余日期分布
rem_dates = [CUTOFF + dt.timedelta(days=i) for i in range(1, left_days + 1)]
rem_cnt = {w: 0 for w in range(7)}
for d in rem_dates:
    rem_cnt[d.weekday()] += 1

cur_daily = cur / elapsed
last7 = sum(daily[-7:]) / 7

# ── 缺货损失与回补 ──
cat = {c['name']: c for c in m['category_breakdown']}
refill_daily = 0.0
refill_rows = []
for name, cfg in REFILL.items():
    c = cat.get(name)
    if not c:
        continue
    short_total = (c['last_sales'] or 0) - c['sales']          # 正数=少卖
    per_day = short_total / elapsed if short_total > 0 else 0
    back = per_day * cfg['rate']
    refill_daily += back
    refill_rows.append({
        'name': name, 'cur': c['sales'], 'prev': c['last_sales'] or 0,
        'short': short_total, 'per_day': per_day, 'rate': cfg['rate'],
        'back': back, 'note': cfg['note'],
        'qty_chg': c.get('qty_chg'), 'price_chg': c.get('price_chg'),
    })

# ── 情景 ──
A_rem = sum(wd_avg[w] * rem_cnt[w] for w in range(7))   # 保守：按星期结构
B_rem = last7 * left_days                               # 中性：近7天日均
C_rem = B_rem + refill_daily * left_days                # 补货（加权回补）
D_rem = B_rem + sum((r['per_day'] for r in refill_rows)) * left_days  # 满血

SC = [
    ('A 保守', '按本期星期结构外推（剩余 13 天周一占 2 天、周日仅 1 天）', A_rem, '低'),
    ('B 中性', '按近 7 天（10/12–10/18）日均外推', B_rem, '中'),
    ('C 补货', '中性 + 纸/蛋按加权比例回补', C_rem, '较高'),
    ('D 满血', '中性 + 纸/蛋完全恢复至上月同期', D_rem, '上限'),
]

# ── 分区 ──
dtk = m['daily_track']
areas = []
for a in dtk['areas']:
    if a['name'] not in ('一区', '二区', '三区', '四区'):
        continue
    need = (a['month_target'] - a['cum']) / left_days
    now = a['cum'] / elapsed if elapsed else 0
    areas.append({**a, 'need_daily': need, 'now_daily': now,
                  'lift': (need / now - 1) * 100 if now else 0,
                  'left_amt': a['month_target'] - a['cum']})

# ── 门店 ──
stores = [s for s in dtk['stores'] if (s.get('month_target') or 0) > 0]
stores.sort(key=lambda s: s['gap'])
top8 = stores[:8]
top8_gap = sum(s['gap'] for s in top8)
total_gap = dtk['total']['gap']


def fm(x, d=0):
    return f'{x:,.{d}f}'


def pct(x, d=2):
    return f'{x:.{d}f}%'


def cls(v):        # 涨红跌绿
    return 'up' if v >= 0 else 'down'


# ── 组装 HTML ──
def scen_rows():
    out = []
    for name, desc, rem, lvl in SC:
        tot = cur + rem
        rb = tot / TGT * 100
        rs = tot / SPR * 100
        gap = TGT - tot
        c = 'ok' if rb >= 100 else ('warn' if rb >= 95 else 'bad')
        out.append(f'''<tr>
      <td><b>{name}</b><div class="sub">{desc}</div></td>
      <td class="r">{fm(rem)}</td>
      <td class="r"><b>{fm(tot)}</b></td>
      <td class="r"><span class="tag {c}">{pct(rb)}</span></td>
      <td class="r"><span class="tag {'ok' if rs>=100 else 'warn' if rs>=93 else 'bad'}">{pct(rs)}</span></td>
      <td class="r {'down' if gap>0 else 'up'}">{('−¥'+fm(gap)) if gap>0 else ('+¥'+fm(-gap))}</td>
    </tr>''')
    return '\n'.join(out)


def area_rows():
    out = []
    for a in areas:
        c = 'ok' if a['rate'] >= 100 else ('warn' if a['rate'] >= 95 else 'bad')
        out.append(f'''<tr>
      <td><b>{a['name']}</b><div class="sub">{a.get('manager','')} · {a['stores']} 家</div></td>
      <td class="r">{fm(a['cum'])}</td>
      <td class="r">{fm(a['month_target'])}</td>
      <td class="r"><span class="tag {c}">{pct(a['rate'])}</span></td>
      <td class="r down">−¥{fm(-a['gap'])}</td>
      <td class="r">{fm(a['now_daily'])}</td>
      <td class="r"><b>{fm(a['need_daily'])}</b></td>
      <td class="r"><span class="tag {'bad' if a['lift']>=15 else 'warn' if a['lift']>=8 else 'ok'}">+{a['lift']:.1f}%</span></td>
    </tr>''')
    return '\n'.join(out)


def store_rows():
    out = []
    for i, s in enumerate(top8, 1):
        out.append(f'''<tr>
      <td class="r dim">{i}</td>
      <td><b>{s['name'].replace('济南','')}</b></td>
      <td class="dim">{s['area']}</td>
      <td class="r down">−¥{fm(-s['gap'])}</td>
      <td class="r dim">{(s['gap']/total_gap*100):.1f}%</td>
      <td class="r">{pct(s['rate'])}</td>
      <td class="r">{fm(s['month_target'])}</td>
    </tr>''')
    return '\n'.join(out)


def refill_rows_html():
    out = []
    for r in refill_rows:
        out.append(f'''<tr>
      <td><b>{r['name']}</b><div class="sub">{r['note']}</div></td>
      <td class="r">{fm(r['prev'])}</td>
      <td class="r">{fm(r['cur'])}</td>
      <td class="r down">−{fm(r['short'])}</td>
      <td class="r">{'—' if r['qty_chg'] is None else f"{r['qty_chg']:+.1f}%"}</td>
      <td class="r">{'—' if r['price_chg'] is None else f"{r['price_chg']:+.1f}%"}</td>
      <td class="r">{fm(r['per_day'])}</td>
      <td class="r">{r['rate']*100:.0f}%</td>
      <td class="r up">+{fm(r['back'])}</td>
    </tr>''')
    return '\n'.join(out)


sc = SC
sc_a = cur + sc[0][2]
sc_b = cur + sc[1][2]
sc_c = cur + sc[2][2]
sc_d = cur + sc[3][2]
need_daily = (TGT - cur) / left_days
need_daily_s = (SPR - cur) / left_days
short_after_c = TGT - sc_c

# 二区剔除一次性大单后的真实达成率（狮子张 10/14–15 两笔）
bulk_total = sum(x['excess'] for x in (m.get('bulk_orders') or []))
a2 = areas[1]
a2_real_rate = (a2['cum'] - bulk_total) / a2['cum_target'] * 100

# 换算：缺口相当于多少提 19.9 元六斤纸
paper_price = 19.9
short_paper_packs = short_after_c / paper_price
paper_hist_daily = (cat.get('洗化百货', {}).get('last_sales') or 0) / elapsed / paper_price

html = f'''<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>济南区域 2026年10月 完成度预测报告</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:#05080f;color:#dbe4f0;font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;
  font-size:14px;line-height:1.65;padding:32px 20px 60px;background-image:
  radial-gradient(circle at 15% 0%,rgba(34,211,238,.10),transparent 45%),
  radial-gradient(circle at 85% 8%,rgba(167,139,250,.08),transparent 40%);}}
.wrap{{max-width:1180px;margin:0 auto}}
h1{{font-size:26px;font-weight:700;letter-spacing:.5px;margin-bottom:6px}}
h1 em{{font-style:normal;color:#22d3ee}}
.meta{{color:#7c8aa3;font-size:12.5px;margin-bottom:26px}}
h2{{font-size:17px;font-weight:700;margin:34px 0 14px;padding-left:12px;border-left:3px solid #22d3ee}}
h2 span{{font-size:12px;font-weight:400;color:#7c8aa3;margin-left:8px}}
.card{{background:rgba(15,23,42,.62);border:1px solid rgba(148,163,184,.14);border-radius:14px;padding:18px 20px;margin-bottom:16px}}
.verdict{{border-left:4px solid #fb7185;background:linear-gradient(90deg,rgba(251,113,133,.10),rgba(15,23,42,.62))}}
.verdict .big{{font-size:22px;font-weight:700;margin:6px 0 10px}}
.grid4{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}}
.grid2{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}
@media(max-width:860px){{.grid4{{grid-template-columns:repeat(2,1fr)}}.grid2{{grid-template-columns:1fr}}}}
.kpi{{background:rgba(15,23,42,.62);border:1px solid rgba(148,163,184,.14);border-radius:12px;padding:14px 16px}}
.kpi .k{{font-size:11.5px;color:#7c8aa3;margin-bottom:6px}}
.kpi .v{{font-size:20px;font-weight:700;font-variant-numeric:tabular-nums}}
.kpi .s{{font-size:11.5px;color:#7c8aa3;margin-top:4px}}
table{{width:100%;border-collapse:collapse}}
th{{font-size:11.5px;color:#7c8aa3;font-weight:500;text-align:left;padding:9px 10px;border-bottom:1px solid rgba(148,163,184,.28);white-space:nowrap}}
td{{font-size:13px;padding:9px 10px;border-bottom:1px solid rgba(148,163,184,.10);vertical-align:top}}
.r{{text-align:right;font-variant-numeric:tabular-nums}}
.dim{{color:#7c8aa3}}
.sub{{font-size:11px;color:#7c8aa3;line-height:1.5;margin-top:2px}}
.up{{color:#fb7185}}.down{{color:#34d399}}
.tag{{display:inline-block;padding:2px 9px;border-radius:20px;font-size:12px;font-weight:700}}
.tag.ok{{background:rgba(52,211,153,.14);color:#34d399}}
.tag.warn{{background:rgba(251,191,36,.15);color:#fbbf24}}
.tag.bad{{background:rgba(251,113,133,.15);color:#fb7185}}
.brk{{display:flex;height:18px;border-radius:6px;overflow:hidden;margin:10px 0 6px;background:rgba(148,163,184,.12)}}
.brk i{{display:block;height:100%}}
.brk-lb{{display:flex;justify-content:space-between;font-size:11.5px;color:#7c8aa3}}
ul{{margin:8px 0 0 18px}} li{{margin-bottom:7px;font-size:13px}}
.hl{{color:#22d3ee;font-weight:700}}
.note{{font-size:11.5px;color:#7c8aa3;margin-top:10px;line-height:1.6}}
.bar{{position:relative;height:10px;border-radius:5px;background:rgba(148,163,184,.14);min-width:60px}}
.bar i{{position:absolute;left:0;top:0;bottom:0;border-radius:5px}}
.ft{{margin-top:36px;padding-top:14px;border-top:1px solid rgba(148,163,184,.14);font-size:11.5px;color:#64748b}}
@media print{{body{{background:#fff;color:#111;padding:0}}h1,h2,.hl{{color:#1F3864}}
  .card,.kpi{{background:#f8fafc;border-color:#cbd5e1}}th,td{{border-color:#cbd5e1}}
  .tag{{border:1px solid #94a3b8}}.verdict{{background:#fff5f5}}}}
</style></head><body><div class="wrap">

<h1>济南区域 · 2026年10月 <em>完成度预测报告</em></h1>
<div class="meta">数据截至 <b>2026-10-18</b>（{elapsed} 天 / 全月 {MONTH_DAYS} 天）　·　剩余 <b>{left_days}</b> 天　·　口径：全口径 <b>31</b> 家门店 · 营收流水（不看毛利）</div>

<div class="card verdict">
  <div class="k" style="font-size:12px;color:#fb7185">核心结论 · 先说结果</div>
  <div class="big">按现有销售节奏，10 月基础任务完不成：最可能落在 {pct(sc_c/TGT*100)}，上限 {pct(sc_d/TGT*100)}</div>
  <div>补货是<b>确定性利好但不是解药</b>。按加权回补（纸 70% / 蛋 90%）测算，全月预计 <b>¥{fm(sc_c)}</b>，
  完成率 <b class="down">{pct(sc_c/TGT*100)}</b>，缺口 <b class="down">¥{fm(short_after_c)}</b>；
  即使纸蛋<b>完全恢复</b>上月同期，上限也只有 <b>{pct(sc_d/TGT*100)}</b>（仍差 ¥{fm(TGT-sc_d)}）。</div>
  <div class="note">判定：<span class="tag bad">基础不达标</span>　剩余 {left_days} 天日均需达 <b>¥{fm(need_daily)}</b>（冲刺 ¥{fm(need_daily_s)}），
  近 7 天实际日均仅 <b>¥{fm(last7)}</b>，需提升 <b class="down">{(need_daily/last7-1)*100:.2f}%</b>。
  合理解读区间：<b>{pct(sc_a/TGT*100)} – {pct(sc_d/TGT*100)}</b>，中枢 <b>{pct(sc_c/TGT*100)}</b>。</div>
</div>

<h2>一、当前进度 <span>时间过半，金额没跟上</span></h2>
<div class="grid4">
  <div class="kpi"><div class="k">累计实收（1–18 日）</div><div class="v">¥{fm(cur)}</div><div class="s">同比上月同期 <span class="down">{((cur/prev-1)*100):+.2f}%</span>（¥{fm(prev)}）</div></div>
  <div class="kpi"><div class="k">金额进度</div><div class="v">{pct(cur/TGT*100)}</div><div class="s">基础任务 ¥{fm(TGT)}</div></div>
  <div class="kpi"><div class="k">时间进度</div><div class="v">{pct(elapsed/MONTH_DAYS*100)}</div><div class="s">已过 {elapsed} / {MONTH_DAYS} 天</div></div>
  <div class="kpi"><div class="k">进度差</div><div class="v down">{(cur/TGT - elapsed/MONTH_DAYS)*100:+.2f}pp</div><div class="s">金额进度 − 时间进度</div></div>
</div>
<div class="card" style="margin-top:12px">
  <div class="brk">
    <i style="width:{cur/TGT*100:.2f}%;background:linear-gradient(90deg,#0ea5e9,#22d3ee)"></i>
    <i style="width:{max(0,100-cur/TGT*100):.2f}%;background:rgba(148,163,184,.18)"></i>
  </div>
  <div class="brk-lb"><span>已完成 ¥{fm(cur)}（{pct(cur/TGT*100)}）</span><span>还差 ¥{fm(TGT-cur)}</span></div>
  <div class="note">时间已走 {pct(elapsed/MONTH_DAYS*100)}，金额只到 {pct(cur/TGT*100)}，落后 <b>{(elapsed/MONTH_DAYS - cur/TGT)*100:.2f}pp</b>。
  换算成金额：按时间进度应达 <b>¥{fm(TGT*elapsed/MONTH_DAYS)}</b>，实际少了 <b class="down">¥{fm(TGT*elapsed/MONTH_DAYS - cur)}</b>。</div>
</div>

<h2>二、补货专项：纸和蛋回来能救多少 <span>这是本期最关键的两个变量</span></h2>
<div class="card">
  <table>
    <thead><tr><th>品类</th><th class="r">上月同期</th><th class="r">本期</th><th class="r">少卖</th><th class="r">销量变化</th><th class="r">单价变化</th><th class="r">日均损失</th><th class="r">回补假设</th><th class="r">日均回补</th></tr></thead>
    <tbody>{refill_rows_html()}</tbody>
  </table>
  <div class="note">两个品类的销量都是两位数下滑、单价基本持平或随之下移 —— 这是<b>典型缺货特征</b>（有需求、无货卖），不是卖不动。合计日均损失 <b class="down">¥{fm(sum(r['per_day'] for r in refill_rows))}</b>，约等于大盘日均的 {sum(r['per_day'] for r in refill_rows)/last7*100:.2f}%。</div>
</div>
<div class="card" style="border-color:rgba(251,191,36,.35);background:rgba(251,191,36,.05)">
  <b style="color:#fbbf24">⚠️ 必须说清楚的三个判断</b>
  <ul>
    <li><b>19.9 元六斤纸是引流价，不是利润品。</b>单提实收 19.9 元，要靠它撑起 ¥200,000 需要卖 <b>{fm(short_after_c/paper_price)} 提</b>（剩余 13 天日均 <b>{fm(short_after_c/paper_price/left_days)} 提</b>）。参照上月同期纸类日均约 {fm(paper_hist_daily)} 提/天，这等于要求纸的销量<b>翻近一倍</b>——不现实。</li>
    <li><b>纸的真实价值在连带。</b>它的正确用法是拉进店（客流），再用蛋/乳品/酒水把这些客流变现。若只盯纸的销售额，会把引流品做成亏损品。</li>
    <li><b>鸡蛋恢复会比纸快。</b>鸡蛋是高频刚需、决策成本低，到货即转化；纸品类还存在"家里还有存货"的延迟，且价格带下移会拉低单提实收。</li>
  </ul>
</div>

<h2>三、四档情景预测 <span>同一组数据，四种假设</span></h2>
<div class="card">
  <table>
    <thead><tr><th>情景</th><th class="r">剩余 {left_days} 天预计</th><th class="r">全月预计</th><th class="r">基础完成率</th><th class="r">冲刺完成率</th><th class="r">距基础任务</th></tr></thead>
    <tbody>{scen_rows()}</tbody>
  </table>
  <div class="note">其余三个情景之间的差距（保守 → 满血）只有 <b>¥{fm(sc_d - sc_a)}</b>，说明<b>补货能改善、但改不了结果</b>。
  真正决定成败的是"日均水平"本身，而不是某一个品类回不回来。</div>
</div>

<h2>四、缺口长在哪 <span>分区 + 门店双击定位</span></h2>
<div class="card">
  <table>
    <thead><tr><th>区域</th><th class="r">累计</th><th class="r">月目标</th><th class="r">累计达成率</th><th class="r">当前缺口</th><th class="r">当前日均</th><th class="r">剩余日均需达</th><th class="r">需提升</th></tr></thead>
    <tbody>{area_rows()}</tbody>
  </table>
  <div class="note">一区缺口 <b class="down">¥{fm(-areas[0]['gap'])}</b>，占全区总缺口的 <b>{(-areas[0]['gap']/(-total_gap)*100):.1f}%</b>；且一区需把日均拉高 <b>+{areas[0]['lift']:.1f}%</b>，
  是四区里难度最大的。二区账面达成率最高（{pct(areas[1]['rate'])}），但含 <b>狮子张</b> 一次性大单 ¥{fm(bulk_total)}；
  剔除后约 <b>{pct(a2_real_rate)}</b>，与其他区并无本质差别。</div>
</div>

<div class="card">
  <div style="font-size:13px;margin-bottom:8px"><b>门店缺口 Top8</b>　<span class="dim">合计 −¥{fm(-top8_gap)}，占总缺口 {pct(top8_gap/total_gap*100,1)}</span></div>
  <table>
    <thead><tr><th class="r">#</th><th>门店</th><th>区</th><th class="r">累计缺口</th><th class="r">占比</th><th class="r">累计达成率</th><th class="r">月目标</th></tr></thead>
    <tbody>{store_rows()}</tbody>
  </table>
  <div class="note">抓这 8 家可消化 {pct(top8_gap/total_gap*100,1)} 的缺口。<b>31 家里只有 8 家达到时间进度</b>，23 家落后——说明不是个别门店的问题，是大盘普遍偏慢。</div>
</div>

<h2>五、要补上还差什么 <span>把差额变成可执行动作</span></h2>
<div class="card">
  <div style="margin-bottom:10px">按「C 补货」情景，全月预计 <b>¥{fm(sc_c)}</b>，距基础任务还差 <b class="down">¥{fm(short_after_c)}</b>，
  折成剩余 {left_days} 天需额外日均 <b class="down">¥{fm(short_after_c/left_days)}</b>（在补货基础上再提 <b>{(short_after_c/left_days)/last7*100:.1f}%</b>）。</div>
  <ul>
    <li><b>① 先保纸和蛋的动销，别断二次。</b>纸做端架+堆头，鸡蛋做"买赠/早市特价"，目标是 3 天内把日均拉回缺货前水平。这两项是确定性最高的 <b class="hl">+¥{fm(refill_daily)}/天</b>，务必拿满。</li>
    <li><b>② 一区单独加码。</b>一区占缺口 {(-areas[0]['gap']/(-total_gap)*100):.0f}%，需要日均 +{areas[0]['lift']:.0f}%。建议对<b>袁柳小区、白马南路、阳光佳园</b>三家（合计缺口 ¥{fm(-(top8[0]['gap']+top8[1]['gap']+top8[2]['gap']))}）做单店专项，其余 6 家维持现有节奏。</li>
    <li><b>③ 补米面粮油 + 冻品的量。</b>这两个品类合计少卖 ¥{fm((cat.get('米面粮油',{}).get('last_sales',0)-cat.get('米面粮油',{}).get('sales',0))+(cat.get('冻品',{}).get('last_sales',0)-cat.get('冻品',{}).get('sales',0)))}，
    且都是<b>量跌</b>为主（米面粮油 −11.3%、冻品 −43.0%）——属于有需求但没卖出去，排查缺货/陈列/价格带，比开新活动更快见效。</li>
    <li><b>④ 守住客单价，别用降价换量。</b>本期客单价 ¥{m['avg_bill']:.2f}（+{((m['avg_bill']/m['last_period_avg_bill']-1)*100):.2f}%）是唯一正贡献项（<b class="up">+¥22,306</b>）。
    若为了冲量重启深度折扣，会把这部分收益吐回去。</li>
  </ul>
  <div class="note">底线判断：<b>若纸蛋回补到位 + 一区专项见效</b>，10 月落点约 <b>96%–97%</b>；<b>若只靠自然恢复</b>，约 <b>94.6%–94.8%</b>。
  冲刺任务（¥{fm(SPR)}）需要日均 ¥{fm(need_daily_s)}，超出当前能力 {(need_daily_s/last7-1)*100:.1f}%，本月不建议作为承诺口径。</div>
</div>

<div class="ft">
  数据来源：总部 ERP「客单/类别/商品/充值/时段」五表（2026-10-01 至 10-18，五表实收合计一致 ¥{fm(cur,2)}）· 任务口径：10月基础 ¥{fm(TGT)} / 冲刺 ¥{fm(SPR)}（基础×1.03）<br>
  口径说明：销售额均指<b>实收流水</b>，不考虑毛利率；门店范围 31 家（阳光佳园已并入一区）。
  情景测算中的"星期结构""近 7 天日均"均取自本期实测，未做节假日修正。· 济南区域运营部
</div>

</div></body></html>'''

OUT.write_text(html, encoding='utf-8')
print(f'✅ 已生成: {OUT}')
print(f'   累计 ¥{cur:,.2f} / 基础 ¥{TGT:,.0f} = {cur/TGT*100:.2f}%  时间进度 {elapsed/MONTH_DAYS*100:.2f}%')
print(f'   剩余日均需达 ¥{need_daily:,.0f}（当前近7天 ¥{last7:,.0f}，需 +{(need_daily/last7-1)*100:.2f}%）')
print(f'   补货回补 ¥{refill_daily:,.0f}/天（纸 {refill_rows[0]["back"]:,.0f} + 蛋 {refill_rows[1]["back"]:,.0f}）' if len(refill_rows) > 1 else '')
for n, _, r, _x in SC:
    print(f'   {n}: 全月 ¥{cur+r:,.0f} = {sc and (cur+r)/TGT*100:.2f}%')
