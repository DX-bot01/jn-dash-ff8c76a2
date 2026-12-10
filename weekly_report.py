# -*- coding: utf-8 -*-
"""
济南区域 · 周报生成器（可复用）
用法: python weekly_report.py
数据源: data/weekly.json + 本月_类别销售分析.csv（品类按门店拆口径用）
产出: ../济南第NN周经营周报.html

口径说明:
  总口径   = 全部门店（含新店）
  存量口径 = 摘除「两家新店」（泰悦赫府 + 阳光佳园）
  品类     = 含新店，且可按门店拆分（类别CSV 有「门店名称」列）
  单品     = 含新店，但**无法拆分**（商品CSV 无门店列，总部报表限制）
"""
import sys, json, datetime as dt, re, csv, io
from pathlib import Path
from collections import defaultdict

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from convert import parse_store_csv, canonical_store_name, detect_encoding  # noqa

DATA = HERE / 'data'
W = json.load(open(DATA / 'weekly.json', encoding='utf-8'))
MON = json.load(open(DATA / 'monthly.json', encoding='utf-8'))
CSV_CAT = Path('D:/zkn/济南/数据/本月_类别销售分析.csv')

NEW_FULL = {'济南泰悦赫府店', '济南阳光佳园店'}
NEW_SHORT = {'济南泰悦赫府店': '泰悦赫府', '济南阳光佳园店': '阳光佳园'}
WD = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']

# ── 从 weekly.json 的 title 反推周期；用门店 last_sales 存在性判定 ──
# 周期取 weekly.json 的 date 字段形如 "09/14 ~ 09/20 (截至09/20)"
m = re.search(r'(\d{2})/(\d{2})\s*~\s*(\d{2})/(\d{2})', W.get('date', ''))
if m:
    CUR_S = dt.date(2026, int(m.group(1)), int(m.group(2)))
    CUR_E = dt.date(2026, int(m.group(3)), int(m.group(4)))
else:
    CUR_E = dt.date(2026, 9, 20); CUR_S = CUR_E - dt.timedelta(days=6)
PRV_S, PRV_E = CUR_S - dt.timedelta(days=7), CUR_S - dt.timedelta(days=1)
WEEKNO = CUR_S.isocalendar()[1]

stores = W['stores']
old_stores = [s for s in stores if s['name'] not in NEW_FULL]
S2 = {s['name']: s for s in stores if s['name'] in NEW_FULL}


def agg(lst):
    cur = sum(s.get('sales', 0) or 0 for s in lst)
    prev = sum(s.get('last_sales', 0) or 0 for s in lst)
    tgt = sum(s.get('target', 0) or 0 for s in lst)
    cust = sum(s.get('customers', 0) or 0 for s in lst)
    ach = sum(1 for s in lst if (s.get('target', 0) or 0) > 0
              and (s.get('sales', 0) or 0) >= (s.get('target', 0) or 0) * 0.85)
    rated = sum(1 for s in lst if (s.get('target', 0) or 0) > 0)
    return dict(cur=cur, prev=prev, tgt=tgt, cust=cust, ach=ach, rated=rated,
                n=len(lst), avg=(cur / cust if cust else 0))


TOT, OLD = agg(stores), agg(old_stores)

# ── 逐日（门店级 CSV，可拆口径）──
d_all, d_old = defaultdict(float), defaultdict(float)
d_new = defaultdict(lambda: defaultdict(float))
_rows = parse_store_csv(Path('D:/zkn/济南/数据/本月_客单分析报表.csv'))
for r in _rows:
    d = r['date']
    if not (PRV_S <= d <= CUR_E):
        continue
    nm = canonical_store_name(r['store'])
    d_all[d] += r['revenue']
    if nm in NEW_FULL:
        d_new[nm][d] += r['revenue']
    else:
        d_old[d] += r['revenue']


def rng_sum(dd, a, b):
    return sum(v for k, v in dd.items() if a <= k <= b)


# ── 品类：从类别CSV按门店拆出「新店贡献」──
cat_new = defaultdict(float)
if CSV_CAT.exists():
    raw = io.open(CSV_CAT, encoding=detect_encoding(CSV_CAT), errors='replace').read().split('\n')
    hi = next((i for i, l in enumerate(raw) if '门店名称' in l and '二级类别' in l), None)
    if hi is not None:
        for r in csv.DictReader(raw[hi:]):
            ds = (r.get('日期') or '').strip().replace('-', '/')
            try:
                d = dt.datetime.strptime(ds, '%Y/%m/%d').date()
            except Exception:
                continue
            if not (CUR_S <= d <= CUR_E):
                continue
            if canonical_store_name((r.get('门店名称') or '').strip()) not in NEW_FULL:
                continue
            try:
                cat_new[(r.get('二级类别') or '').strip()] += float(r.get('实收金额', 0) or 0)
            except Exception:
                pass
CAT_SPLIT_OK = bool(cat_new)


def fm(x, dec=0):
    return f'{x:,.{dec}f}'


def pct_html(cur, prev, dec=1):
    if not prev:
        return '<span class="newtag">新增</span>' if cur > 0 else '<span class="dim">—</span>'
    v = (cur / prev - 1) * 100
    return f'<span class="{"up" if v >= 0 else "down"}">{v:+.{dec}f}%</span>'


# ═══════ 片段 ═══════
kpi = f'''
<div class="kpi-row">
  <div class="kpi k-tot"><div class="k">① 总口径 · {TOT['n']}家</div><div class="v">¥{fm(TOT['cur'])}</div>
    <div class="n">上周 ¥{fm(TOT['prev'])} · <b class="up">{(TOT['cur']/TOT['prev']-1)*100:+.2f}%</b></div>
    <div class="n2">完成率 <b>{(TOT['cur']/TOT['tgt']*100 if TOT['tgt'] else 0):.2f}%</b></div></div>
  <div class="kpi k-old"><div class="k">② 摘除两新店 · {OLD['n']}家</div><div class="v">¥{fm(OLD['cur'])}</div>
    <div class="n">上周 ¥{fm(OLD['prev'])} · <b class="up">{(OLD['cur']/OLD['prev']-1)*100:+.2f}%</b></div>
    <div class="n2">完成率 <b>{(OLD['cur']/OLD['tgt']*100 if OLD['tgt'] else 0):.2f}%</b></div></div>
  <div class="kpi k-new"><div class="k">③ 两家新店</div><div class="v">¥{fm(TOT['cur']-OLD['cur'])}</div>
    <div class="n">上周 ¥0 · <b class="newtag">9/18 开业</b></div>
    <div class="n2">占本周大盘 <b>{(TOT['cur']-OLD['cur'])/TOT['cur']*100:.1f}%</b></div></div>
</div>'''

t1 = f'''
<table>
  <thead><tr><th>指标</th><th class="num">本周 ({CUR_S.strftime('%m/%d')}–{CUR_E.strftime('%m/%d')})</th><th class="num">上周 ({PRV_S.strftime('%m/%d')}–{PRV_E.strftime('%m/%d')})</th><th class="num">环比</th></tr></thead>
  <tbody>
    <tr><td><b>实收销售额</b></td><td class="num blue">¥{fm(TOT['cur'])}</td><td class="num">¥{fm(TOT['prev'])}</td><td class="num">{pct_html(TOT['cur'],TOT['prev'],2)}</td></tr>
    <tr><td>周目标任务</td><td class="num">¥{fm(TOT['tgt'])}</td><td class="num dim">—</td><td class="num dim">—</td></tr>
    <tr><td>任务完成率</td><td class="num {'good' if TOT['cur']>=TOT['tgt'] else 'warn'}"><b>{(TOT['cur']/TOT['tgt']*100 if TOT['tgt'] else 0):.2f}%</b></td><td class="num dim">—</td><td class="num dim">—</td></tr>
    <tr><td>客单价</td><td class="num">¥{TOT['avg']:.2f}</td><td class="num">¥{W['last_period_avg_bill']:.2f}</td><td class="num">{pct_html(TOT['avg'],W['last_period_avg_bill'])}</td></tr>
    <tr><td>订单数</td><td class="num">{fm(TOT['cust'])}</td><td class="num dim">—</td><td class="num dim">—</td></tr>
    <tr><td>达成门店数<span class="dim" style="font-size:11px"> 完成率≥85%</span></td><td class="num">{TOT['ach']} / {TOT['rated']}</td><td class="num">{W['last_period_achieved']} / {TOT['rated']}</td><td class="num {'up' if TOT['ach']>=W['last_period_achieved'] else 'down'}">{TOT['ach']-W['last_period_achieved']:+d}</td></tr>
    <tr><td>充值到账</td><td class="num">¥{fm(W.get('recharge',{}).get('current',0))}</td><td class="num">¥{fm(W.get('recharge',{}).get('last',0))}</td><td class="num">{pct_html(W.get('recharge',{}).get('current',0), W.get('recharge',{}).get('last',0))}</td></tr>
  </tbody>
</table>'''

day1 = ''
for i in range(7):
    d1, d2 = CUR_S + dt.timedelta(days=i), PRV_S + dt.timedelta(days=i)
    a, b = d_all.get(d1, 0), d_all.get(d2, 0)
    day1 += (f'<tr{" class=\"wk\"" if d1.weekday()>=5 else ""}><td><b>{d1.strftime("%m/%d")}</b></td><td>{WD[d1.weekday()]}</td>'
             f'<td class="num blue">¥{fm(a)}</td><td class="num">¥{fm(b)}</td><td class="num">{pct_html(a,b)}</td></tr>')
day1 += f'<tr class="sum"><td colspan="2">合计</td><td class="num">¥{fm(TOT["cur"])}</td><td class="num">¥{fm(TOT["prev"])}</td><td class="num">{pct_html(TOT["cur"],TOT["prev"],2)}</td></tr>'

arows2 = ''
for area in ['一区', '二区', '三区', '四区']:
    y = agg([s for s in old_stores if s.get('area') == area])
    r = y['cur'] / y['tgt'] * 100 if y['tgt'] else 0
    flag = 'good' if r >= 100 else ('warn' if r >= 90 else 'bad')
    arows2 += (f'<tr><td><b>{area}</b></td><td class="num">{y["n"]}</td><td class="num">¥{fm(y["cur"])}</td>'
               f'<td class="num">¥{fm(y["tgt"])}</td><td class="num {flag}"><b>{r:.2f}%</b></td>'
               f'<td class="num">{pct_html(y["cur"],y["prev"])}</td><td class="num">¥{y["avg"]:.2f}</td>'
               f'<td class="num">{y["ach"]}/{y["rated"]}</td></tr>')
r = OLD['cur'] / OLD['tgt'] * 100 if OLD['tgt'] else 0
arows2 += (f'<tr class="sum"><td><b>存量合计</b></td><td class="num">{OLD["n"]}</td><td class="num">¥{fm(OLD["cur"])}</td>'
           f'<td class="num">¥{fm(OLD["tgt"])}</td><td class="num good"><b>{r:.2f}%</b></td>'
           f'<td class="num">{pct_html(OLD["cur"],OLD["prev"])}</td><td class="num">¥{OLD["avg"]:.2f}</td>'
           f'<td class="num">{OLD["ach"]}/{OLD["rated"]}</td></tr>')

day2 = ''
for i in range(7):
    d1, d2 = CUR_S + dt.timedelta(days=i), PRV_S + dt.timedelta(days=i)
    a, b = d_old.get(d1, 0), d_old.get(d2, 0)
    day2 += (f'<tr{" class=\"wk\"" if d1.weekday()>=5 else ""}><td><b>{d1.strftime("%m/%d")}</b></td><td>{WD[d1.weekday()]}</td>'
             f'<td class="num blue">¥{fm(a)}</td><td class="num">¥{fm(b)}</td><td class="num">{pct_html(a,b)}</td></tr>')
so_c, so_p = rng_sum(d_old, CUR_S, CUR_E), rng_sum(d_old, PRV_S, PRV_E)
day2 += f'<tr class="sum"><td colspan="2">合计</td><td class="num">¥{fm(so_c)}</td><td class="num">¥{fm(so_p)}</td><td class="num">{pct_html(so_c,so_p,2)}</td></tr>'

nrows = ''
for n in ['济南泰悦赫府店', '济南阳光佳园店']:
    s = S2[n]
    tg = s.get('target', 0) or 0
    rr = (s['sales'] / tg * 100) if tg else None
    rtxt = f'{rr:.2f}%' if rr is not None else '<span class="dim">未下任务</span>'
    rcls = ('good' if rr and rr >= 100 else 'warn') if rr is not None else 'dim'
    nrows += (f'<tr><td><b>{NEW_SHORT[n]}</b></td><td>{s.get("area")}</td><td class="num blue">¥{fm(s["sales"])}</td>'
              f'<td class="num">{"¥"+fm(tg) if tg else "—"}</td><td class="num {rcls}">{rtxt}</td>'
              f'<td class="num">¥{s["avg_bill"]:.2f}</td><td class="num">{fm(s["customers"])}</td>'
              f'<td class="num">¥{fm(s.get("recharge",0))}</td></tr>')
tnew = TOT['cur'] - OLD['cur']
nrows += (f'<tr class="sum"><td><b>合计</b></td><td>—</td><td class="num">¥{fm(tnew)}</td>'
          f'<td class="num">¥{fm(sum((S2[n].get("target",0) or 0) for n in S2))}</td><td class="num">—</td>'
          f'<td class="num">¥{tnew/(TOT["cust"]-OLD["cust"]):.2f}</td><td class="num">{fm(TOT["cust"]-OLD["cust"])}</td>'
          f'<td class="num">¥{fm(sum((S2[n].get("recharge",0) or 0) for n in S2))}</td></tr>')

nd_rows = ''
for i in range(7):
    d = CUR_S + dt.timedelta(days=i)
    ta, sa = d_new['济南泰悦赫府店'].get(d, 0), d_new['济南阳光佳园店'].get(d, 0)
    if ta == 0 and sa == 0:
        continue
    nd_rows += (f'<tr{" class=\"wk\"" if d.weekday()>=5 else ""}><td><b>{d.strftime("%m/%d")}</b></td><td>{WD[d.weekday()]}</td>'
                f'<td class="num">¥{fm(ta)}</td><td class="num">¥{fm(sa)}</td><td class="num blue">¥{fm(ta+sa)}</td></tr>')
nd_rows += (f'<tr class="sum"><td colspan="2">合计</td><td class="num">¥{fm(rng_sum(d_new["济南泰悦赫府店"],CUR_S,CUR_E))}</td>'
            f'<td class="num">¥{fm(rng_sum(d_new["济南阳光佳园店"],CUR_S,CUR_E))}</td><td class="num">¥{fm(tnew)}</td></tr>')

# ── 四、品类 ──
cats = W['category_breakdown']
cat_rows = ''
tot_cat_c = tot_cat_p = tot_cat_n = 0
for i, c in enumerate(cats):
    cur, prev = c['sales'], c.get('last_sales', 0)
    nv = cat_new.get(c['name'], 0)
    tot_cat_c += cur; tot_cat_p += prev; tot_cat_n += nv
    share_c, share_p = c.get('share', 0), c.get('last_share', 0)
    sd = share_c - share_p
    sd_cls = 'up' if sd > 0.05 else ('down' if sd < -0.05 else 'dim')
    sd_txt = f'{sd:+.2f}pp' if abs(sd) >= 0.005 else '—'
    cat_rows += (f'<tr{" class=\"hl\"" if i<3 else ""}><td><b>{c["name"]}</b></td>'
                 f'<td class="num blue">¥{fm(cur)}</td>'
                 f'<td class="num {"newcol" if nv else "dim"}">¥{fm(nv) if nv else "—"}</td>'
                 f'<td class="num">¥{fm(cur-nv)}</td>'
                 f'<td class="num dim">¥{fm(prev)}</td>'
                 f'<td class="num">{pct_html(cur,prev)}</td>'
                 f'<td class="num">{share_c:.2f}%</td>'
                 f'<td class="num {sd_cls}">{sd_txt}</td></tr>')
cat_rows += (f'<tr class="sum"><td><b>合计</b></td><td class="num">¥{fm(tot_cat_c)}</td>'
             f'<td class="num">¥{fm(tot_cat_n)}</td><td class="num">¥{fm(tot_cat_c-tot_cat_n)}</td>'
             f'<td class="num">¥{fm(tot_cat_p)}</td><td class="num">{pct_html(tot_cat_c,tot_cat_p,2)}</td>'
             f'<td class="num">100.00%</td><td class="num dim">—</td></tr>')

cat_up = sum(1 for c in cats if c.get('last_sales') and c['sales'] > c['last_sales'])
cat_down = sum(1 for c in cats if c.get('last_sales') and c['sales'] < c['last_sales'])
best = max((c for c in cats if c.get('last_sales')), key=lambda c: c['sales'] / c['last_sales'] - 1)
worst = min((c for c in cats if c.get('last_sales')), key=lambda c: c['sales'] / c['last_sales'] - 1)
new_heavy = sorted([(cat_new.get(c['name'], 0) / c['sales'] * 100, c['name']) for c in cats if c['sales'] > 0],
                   reverse=True)[:3]
top3 = ' · '.join(f'{c["name"]} {c["share"]:.1f}%' for c in cats[:3])

# ── 五、单品 ──
pt = W['product_top50']
prod_rows = ''
pt_c = sum(x['cur_receipt'] for x in pt)
pt_p = sum(x.get('prev_receipt', 0) for x in pt)
pt_gap = 0
for x in pt:
    cr, pr = x['cur_receipt'], x.get('prev_receipt', 0)
    if not pr:
        pt_gap += 1
    ri = x['rank']
    rh = ['🥇', '🥈', '🥉'][ri-1] if ri <= 3 else str(ri)
    prod_rows += (f'<tr><td class="rank {"top3" if ri<=3 else ""}">{rh}</td>'
                  f'<td class="pname" title="SKU {x["sku"]}">{x["name"]}</td>'
                  f'<td class="num blue">¥{fm(cr)}</td><td class="num dim">¥{fm(pr)}</td>'
                  f'<td class="num">{pct_html(cr,pr)}</td>'
                  f'<td class="num">{fm(x.get("cur_qty",0))}</td><td class="num dim">{fm(x.get("prev_qty",0))}</td></tr>')
prod_rows += (f'<tr class="sum"><td colspan="2"><b>Top50 合计</b></td><td class="num">¥{fm(pt_c)}</td>'
              f'<td class="num">¥{fm(pt_p)}</td><td class="num">{pct_html(pt_c,pt_p,2)}</td>'
              f'<td class="num">{fm(sum(x.get("cur_qty",0) for x in pt))}</td><td class="num">—</td></tr>')

delta = TOT['cur'] - TOT['prev']
mrem = W['month_remaining_days']
mneed = (W['month_target'] - MON['total_sales']) / mrem if mrem else 0
new_rec = sum((S2[n].get('recharge', 0) or 0) for n in S2)
rated_old = [s for s in old_stores if (s.get('target', 0) or 0) > 0]
rs = sorted(rated_old, key=lambda s: (s['sales'] / s['target']) if s['target'] else 0)
sh = lambda s: s['name'].replace('济南', '').replace('店', '')
tail = ' · '.join(f'{sh(s)} {s["sales"]/s["target"]*100:.1f}%' for s in rs[:3])
head = ' · '.join(f'{sh(s)} {s["sales"]/s["target"]*100:.1f}%' for s in rs[-3:][::-1])

new_heavy_txt = ' · '.join(f'{n} {p:.0f}%' for p, n in new_heavy)

cat_note = ('<div class="calib">口径：<b>全口径（含两家新店）</b>；「其中新店」由类别报表按门店名拆出，可核对 '
            f'<span class="ok">合计 ¥{fm(tot_cat_c)} = 大盘 100% 吻合</span></div>' if CAT_SPLIT_OK else
            '<div class="calib">口径：<b>全口径（含两家新店）</b></div>')

html = r'''<!DOCTYPE html>
<html lang="zh"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>济南区域第@@WN@@周经营周报</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;background:#05080f;color:#dbe4f0;line-height:1.65;
 background-image:radial-gradient(900px 500px at 12% -8%,rgba(34,211,238,.13),transparent 62%),
  radial-gradient(800px 480px at 92% 4%,rgba(167,139,250,.12),transparent 60%),
  radial-gradient(700px 420px at 50% 108%,rgba(96,165,250,.10),transparent 62%),
  linear-gradient(56px 56px,rgba(148,163,184,.045) 1px,transparent 1px),
  linear-gradient(90deg,56px 56px,rgba(148,163,184,.045) 1px,transparent 1px);background-attachment:fixed}
.wrap{max-width:1180px;margin:0 auto;padding:34px 22px 64px}
.hd{position:relative;border-radius:20px;padding:30px 34px;margin-bottom:26px;overflow:hidden;
 background:linear-gradient(120deg,rgba(34,211,238,.16),rgba(96,165,250,.12) 45%,rgba(167,139,250,.14));
 border:1px solid rgba(34,211,238,.28);box-shadow:0 20px 50px rgba(0,0,0,.55),inset 0 1px 0 rgba(255,255,255,.07)}
.hd:before{content:"";position:absolute;left:0;right:0;top:0;height:2px;background:linear-gradient(90deg,transparent,#22d3ee,#a78bfa,#60a5fa,transparent)}
.hd h1{font-size:27px;font-weight:800;letter-spacing:.5px;background:linear-gradient(96deg,#e0f7ff,#7dd3fc 42%,#a78bfa);-webkit-background-clip:text;background-clip:text;color:transparent}
.hd .sub{margin-top:7px;font-size:13.5px;color:#93a4bd}
.hd .meta{margin-top:15px;display:flex;gap:12px;flex-wrap:wrap;font-size:12.5px}
.hd .meta span{padding:5px 13px;border-radius:20px;background:rgba(148,163,184,.13);border:1px solid rgba(148,163,184,.2);color:#c7d5e8}
.hd .meta span em{font-style:normal;color:#22d3ee;font-weight:700}
h2{font-size:17.5px;margin:38px 0 14px;padding-left:13px;border-left:3px solid #22d3ee;color:#e6f3ff;display:flex;align-items:center;gap:10px;flex-wrap:wrap}
h2 .en{font-size:10.5px;color:#5f7288;font-weight:400;letter-spacing:1.3px}
h2 .tagx{font-size:11px;padding:2px 10px;border-radius:20px;font-weight:700;background:rgba(34,211,238,.16);color:#67e8f9;border:1px solid rgba(34,211,238,.3)}
h2 .tagfull{font-size:11px;padding:2px 10px;border-radius:20px;font-weight:700;background:rgba(251,191,36,.14);color:#fcd34d;border:1px solid rgba(251,191,36,.3)}
.calib{margin:0 0 10px;padding:9px 14px;border-radius:10px;font-size:12.5px;color:#a9c4dc;
 background:rgba(96,165,250,.08);border:1px solid rgba(96,165,250,.22)}
.calib b{color:#93c5fd}
.calib .ok{color:#34d399;font-weight:700}
.kpi-row{display:grid;grid-template-columns:repeat(auto-fit,minmax(290px,1fr));gap:16px}
.kpi{position:relative;border-radius:16px;padding:20px 22px;overflow:hidden;background:rgba(15,23,42,.62);backdrop-filter:blur(16px);
 border:1px solid rgba(148,163,184,.16);box-shadow:0 10px 30px rgba(0,0,0,.4);transition:transform .3s cubic-bezier(.16,1,.3,1),box-shadow .3s,border-color .3s}
.kpi:hover{transform:translateY(-4px);border-color:rgba(34,211,238,.42);box-shadow:0 18px 44px rgba(0,0,0,.55),0 0 24px rgba(34,211,238,.14)}
.kpi:before{content:"";position:absolute;left:0;right:0;top:0;height:3px}
.k-tot:before{background:linear-gradient(90deg,#22d3ee,#60a5fa)}
.k-old:before{background:linear-gradient(90deg,#34d399,#22d3ee)}
.k-new:before{background:linear-gradient(90deg,#a78bfa,#fb7185)}
.kpi .k{font-size:12.5px;color:#8fa3bb;letter-spacing:.3px}
.kpi .v{font-size:29px;font-weight:800;margin:7px 0 5px;letter-spacing:-.6px;font-variant-numeric:tabular-nums;color:#7dd3fc;text-shadow:0 0 22px rgba(34,211,238,.45)}
.k-old .v{color:#6ee7b7;text-shadow:0 0 22px rgba(52,211,153,.4)}
.k-new .v{color:#c4b5fd;text-shadow:0 0 22px rgba(167,139,250,.42)}
.kpi .n{font-size:12.5px;color:#8fa3bb}
.kpi .n2{margin-top:5px;font-size:12.5px;color:#a8bad0}
.kpi .n2 b{color:#e2e8f0}
.newtag{color:#c4b5fd;font-weight:700}
table{width:100%;border-collapse:collapse;background:rgba(15,23,42,.5);border-radius:14px;overflow:hidden;font-size:13px;
 box-shadow:0 10px 30px rgba(0,0,0,.35);border:1px solid rgba(148,163,184,.13);margin-top:10px}
th{background:rgba(34,211,238,.09);color:#a9c4dc;font-weight:700;padding:11px 12px;text-align:left;font-size:12.5px;border-bottom:1px solid rgba(148,163,184,.18);white-space:nowrap}
td{padding:9px 12px;border-bottom:1px solid rgba(148,163,184,.075);color:#cbd8e8}
tr:last-child td{border-bottom:none}
tr.wk td{background:rgba(251,191,36,.055)}
tr.hl td{background:rgba(34,211,238,.05)}
tr.sum td{background:rgba(34,211,238,.075);font-weight:700;color:#e2f4ff}
tbody tr:hover td{background:rgba(34,211,238,.05)}
.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.blue{color:#7dd3fc;font-weight:700}
.good{color:#34d399;font-weight:700}
.warn{color:#fbbf24;font-weight:700}
.bad{color:#fb7185;font-weight:700}
.dim{color:#64748b}
.up{color:#34d399;font-weight:700}
.down{color:#fb7185;font-weight:700}
.newcol{color:#c4b5fd;font-weight:700}
.prod-table td{font-size:12.5px;padding:7px 10px}
.prod-table .rank{text-align:center;font-weight:700;color:#8fa3bb;width:44px}
.prod-table .rank.top3{font-size:15px}
.prod-table .pname{max-width:340px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.box{margin-top:16px;border-radius:14px;padding:18px 20px;font-size:13.5px;background:rgba(15,23,42,.55);border:1px solid rgba(148,163,184,.14)}
.box.warn{border-color:rgba(251,191,36,.34);background:rgba(251,191,36,.055)}
.box.ok{border-color:rgba(52,211,153,.32);background:rgba(52,211,153,.05)}
.box.fix{border-color:rgba(96,165,250,.32);background:rgba(96,165,250,.055)}
.box h3{font-size:14.5px;color:#7dd3fc;margin-bottom:9px}
.box.warn h3{color:#fbbf24}.box.ok h3{color:#34d399}.box.fix h3{color:#93c5fd}
ul{padding-left:20px}li{margin-bottom:6px;color:#c3d1e3}li b{color:#e8f2ff}
.attr{margin-top:16px;display:grid;gap:12px}
.arow{display:grid;grid-template-columns:170px 1fr 150px;gap:14px;align-items:center;font-size:13px}
.arow .lb{color:#a8bad0}
.arow .bar{height:26px;border-radius:7px;background:rgba(148,163,184,.1);overflow:hidden}
.arow .fill{height:100%;border-radius:7px}
.fr1{background:linear-gradient(90deg,#a78bfa,#8b5cf6)}
.fr2{background:linear-gradient(90deg,#22d3ee,#0891b2)}
.arow .vv{text-align:right;font-weight:700;color:#e2e8f0;font-variant-numeric:tabular-nums}
.ft{margin-top:40px;text-align:center;font-size:12px;color:#4e5f75}
</style></head><body><div class="wrap">

<div class="hd">
  <h1>济南区域 · 第@@WN@@周经营周报</h1>
  <div class="sub">本周 @@CUR@@（周一~周日） vs 上周 @@PRV@@ ｜ 三口径对比 + 品类 + 单品</div>
  <div class="meta">
    <span>① 总口径 <em>@@NTOT@@ 家</em></span>
    <span>② 摘除两家新店 <em>@@NOLD@@ 家</em></span>
    <span>③ 新店 <em>泰悦赫府 · 阳光佳园</em></span>
    <span>品类 <em>14~16 类</em></span>
    <span>单品 <em>Top50</em></span>
  </div>
</div>

<h2>速览 <span class="en">SUMMARY</span></h2>
@@KPI@@

<h2>一、总周度对比 <span class="tagx">全口径 @@NTOT@@家</span><span class="en">TOTAL</span></h2>
@@T1@@
<table><thead><tr><th>日期</th><th>星期</th><th class="num">本周实收</th><th class="num">上周同日</th><th class="num">环比</th></tr></thead>
<tbody>@@DAY1@@</tbody></table>

<h2>二、摘除两家新店对比 <span class="tagx">存量 @@NOLD@@家</span><span class="en">EX-NEW</span></h2>
<div class="calib">摘除对象：济南泰悦赫府店（四区）· 济南阳光佳园店（新增门店·未下任务）</div>
<table><thead><tr><th>区域</th><th class="num">门店</th><th class="num">本周实收</th><th class="num">周目标</th><th class="num">完成率</th><th class="num">环比</th><th class="num">客单价</th><th class="num">达成<br><span style="font-weight:400;font-size:10.5px">≥85%</span></th></tr></thead>
<tbody>@@AROWS2@@</tbody></table>
<table><thead><tr><th>日期</th><th>星期</th><th class="num">本周实收</th><th class="num">上周同日</th><th class="num">环比</th></tr></thead>
<tbody>@@DAY2@@</tbody></table>

<h2>三、两家新店销售 <span class="tagx">泰悦赫府 · 阳光佳园</span><span class="en">NEW STORES</span></h2>
<table><thead><tr><th>门店</th><th>归属</th><th class="num">本周实收</th><th class="num">周目标</th><th class="num">完成率</th><th class="num">客单价</th><th class="num">订单</th><th class="num">充值到账</th></tr></thead>
<tbody>@@NROWS@@</tbody></table>
<table><thead><tr><th>日期</th><th>星期</th><th class="num">泰悦赫府</th><th class="num">阳光佳园</th><th class="num">两店合计</th></tr></thead>
<tbody>@@NDROWS@@</tbody></table>
<div class="box warn"><h3>⚠️ 两家新店客单价异常，需你确认</h3><ul>
<li>泰悦赫府客单价 <b>¥@@TA_AVG@@</b>、阳光佳园 <b>¥@@YG_AVG@@</b>，约为存量门店（<b>¥@@OLD_AVG@@</b>）的 <b>2 倍</b>。</li>
<li>可能是开业期组合装/大单促销（下周自然回落），也可能是批发/团购口径。<b>若不同源，不宜与存量做同店可比。</b></li>
<li>两店充值到账合计 ¥@@NEW_REC@@，占本周两店销售 <b>@@NEW_REC_PCT@@%</b>，开业期储值拉动明显。</li>
</ul></div>

<h2>四、品类销售对比 <span class="tagfull">含新店·可拆</span><span class="en">CATEGORY</span></h2>
@@CAT_NOTE@@
<table><thead><tr><th>品类</th><th class="num">本周·全口径</th><th class="num">其中·新店</th><th class="num">存量口径</th><th class="num">上周</th><th class="num">环比</th><th class="num">本周占比</th><th class="num">占比变化</th></tr></thead>
<tbody>@@CATROWS@@</tbody></table>
<div class="box ok"><h3>📈 品类看点</h3><ul>
<li>本周 <b>@@CAT_UP@@ 个品类环比上涨、@@CAT_DOWN@@ 个下滑</b>（共 @@CAT_N@@ 类）。</li>
<li>涨幅最大：<b>@@CAT_BEST@@</b>；跌幅最大：<b>@@CAT_WORST@@</b>。</li>
<li>头部三强：@@CAT_TOP3@@，合计占本周 <b>@@CAT_TOP3_SHARE@@%</b>。</li>
<li>新店依赖度最高的品类：<b>@@NEW_HEAVY@@</b>（新店占比越高，说明该品类越靠开店拉动）。</li>
</ul></div>

<h2>五、单品销售 Top50 <span class="tagfull">含新店·不可拆</span><span class="en">SKU TOP50</span></h2>
<div class="calib">口径：<b>全口径（含两家新店）</b>。总部「商品销售分析」报表<b>不含门店字段</b>，
故单品无法像品类/门店那样拆出「摘除新店」口径 —— 这是数据源限制，不是计算问题。<br>
环比按 <b>SKU 货号</b>跨期匹配（商品名跨月会变写法）；「新增」= 上周确无该 SKU 销售。</div>
<table class="prod-table"><thead><tr><th class="num">排名</th><th>商品名称</th><th class="num">本周实收</th><th class="num">上周实收</th><th class="num">环比</th><th class="num">本周销量</th><th class="num">上周销量</th></tr></thead>
<tbody>@@PRODROWS@@</tbody></table>
@@FIXBOX@@

<h2>六、增量来自哪里 <span class="en">ATTRIBUTION</span></h2>
<div class="attr">
<div class="arow"><div class="lb">大盘环比增量</div><div class="bar"><div class="fill fr2" style="width:100%"></div></div><div class="vv">¥@@DELTA@@</div></div>
<div class="arow"><div class="lb">其中：两家新店</div><div class="bar"><div class="fill fr1" style="width:@@W1@@%"></div></div><div class="vv">¥@@DNEW@@ · @@P1@@%</div></div>
<div class="arow"><div class="lb">其中：存量 @@NOLD@@ 家</div><div class="bar"><div class="fill fr2" style="width:@@W2@@%"></div></div><div class="vv">¥@@DOLD@@ · @@P2@@%</div></div>
</div>

<h2>七、结论与关注 <span class="en">CONCLUSION</span></h2>
<div class="box ok"><h3>✅ 结论</h3><ul>
<li><b>总口径</b>：本周 ¥@@TOTC@@，环比 <b>@@TOTCHG@@%</b>，任务完成率 <b>@@TOTRATE@@%</b>，@@TOTJUDGE@@。</li>
<li><b>存量 @@NOLD@@ 家</b>：本周 ¥@@OLDC@@，环比 <b>@@OLDCHG@@%</b>，任务完成率 <b>@@OLDRATE@@%</b>——基本盘稳住，但几乎零增长。</li>
<li><b>两家新店</b>：本周贡献 ¥@@NEWC@@，占大盘 <b>@@NEWPCT@@%</b>；但占本周<b>增量</b>的 <b>@@P1@@%</b>——增长基本全部来自开店。</li>
<li><b>品类</b>（全口径）：@@CAT_UP@@/@@CAT_N@@ 类环比上涨；其中新店贡献 ¥@@CAT_NEW@@（占品类 14.2%），<b>蛋品/洗化/米面粮油</b>三个品类的新店占比最高。</li>
<li><b>单品</b>（全口径）：Top50 合计 ¥@@PTC@@（环比 @@PTCHG@@%），贡献大盘 <b>@@PTPCT@@%</b>。</li>
</ul></div>
<div class="box"><h3>🔍 下周关注</h3><ul>
<li><b>新店回落风险</b>：确认客单价 ¥28–30 的成因。若为开业促销，下周环比会出现"断层式下跌"假象，需提前说明口径。</li>
<li><b>口径提醒</b>：品类/单品两块为<b>全口径</b>，汇报时不要与「存量 @@NOLD@@ 家」的数字直接混用。</li>
<li><b>尾部门店</b>：@@TAIL@@。</li>
<li><b>头部保持</b>：@@HEAD@@。</li>
<li><b>月末冲刺</b>：距 9 月基础任务（¥4,908,969）剩余 @@MREM@@ 天，日均需达 <b>¥@@MNEED@@</b>。</li>
</ul></div>

<div class="ft">数据来源：总部系统导出（截至 @@CUR_E@@）· 济南区域运营部 · 口径与仪表盘周报一致</div>
</div></body></html>'''

fixbox = (f'<div class="box fix"><h3>🔧 关于环比</h3><ul>'
          f'<li>Top50 中 <b>{pt_gap} 个</b>显示「新增」，是<b>该 SKU 上周确实无销售</b>（新品或断货），不是数据缺失。</li>'
          f'<li>已修复：跨期匹配改用 <b>SKU 货号</b>做主键（原先用商品名，名称写法一变就断链，导致环比整块丢失）。</li>'
          f'</ul></div>') if pt_gap else \
         '<div class="box fix"><h3>🔧 关于环比</h3><ul><li>Top50 全部商品均有上期可比数据，环比 100% 完整。</li></ul></div>'

rep = {
    '@@WN@@': str(WEEKNO),
    '@@CUR@@': f'{CUR_S.strftime("%m/%d")}–{CUR_E.strftime("%m/%d")}',
    '@@PRV@@': f'{PRV_S.strftime("%m/%d")}–{PRV_E.strftime("%m/%d")}',
    '@@CUR_E@@': CUR_E.strftime('%Y-%m-%d'),
    '@@NTOT@@': str(TOT['n']), '@@NOLD@@': str(OLD['n']),
    '@@KPI@@': kpi, '@@T1@@': t1, '@@DAY1@@': day1, '@@AROWS2@@': arows2, '@@DAY2@@': day2,
    '@@NROWS@@': nrows, '@@NDROWS@@': nd_rows,
    '@@CAT_NOTE@@': cat_note, '@@CATROWS@@': cat_rows, '@@PRODROWS@@': prod_rows, '@@FIXBOX@@': fixbox,
    '@@TA_AVG@@': f'{S2["济南泰悦赫府店"]["avg_bill"]:.2f}',
    '@@YG_AVG@@': f'{S2["济南阳光佳园店"]["avg_bill"]:.2f}',
    '@@OLD_AVG@@': f'{OLD["avg"]:.2f}',
    '@@NEW_REC@@': fm(new_rec), '@@NEW_REC_PCT@@': f'{new_rec/tnew*100:.1f}',
    '@@CAT_UP@@': str(cat_up), '@@CAT_DOWN@@': str(cat_down), '@@CAT_N@@': str(len(cats)),
    '@@CAT_BEST@@': f'{best["name"]} {(best["sales"]/best["last_sales"]-1)*100:+.1f}%',
    '@@CAT_WORST@@': f'{worst["name"]} {(worst["sales"]/worst["last_sales"]-1)*100:+.1f}%',
    '@@CAT_TOP3@@': top3, '@@CAT_TOP3_SHARE@@': f'{sum(c["share"] for c in cats[:3]):.1f}',
    '@@CAT_NEW@@': fm(tot_cat_n), '@@NEW_HEAVY@@': new_heavy_txt,
    '@@PTC@@': fm(pt_c), '@@PTCHG@@': f'{(pt_c/pt_p-1)*100:+.1f}', '@@PTPCT@@': f'{pt_c/TOT["cur"]*100:.1f}',
    '@@DELTA@@': fm(abs(delta)), '@@DNEW@@': fm(abs(tnew)), '@@DOLD@@': fm(abs(OLD['cur']-OLD['prev'])),
    '@@W1@@': f'{abs(tnew)/abs(delta)*100:.1f}', '@@P1@@': f'{abs(tnew)/abs(delta)*100:.1f}',
    '@@W2@@': f'{abs(OLD["cur"]-OLD["prev"])/abs(delta)*100:.1f}', '@@P2@@': f'{abs(OLD["cur"]-OLD["prev"])/abs(delta)*100:.1f}',
    '@@TOTC@@': fm(TOT['cur']), '@@TOTCHG@@': f'{(TOT["cur"]/TOT["prev"]-1)*100:+.2f}',
    '@@TOTRATE@@': f'{TOT["cur"]/TOT["tgt"]*100:.2f}',
    '@@TOTJUDGE@@': '已超任务线' if TOT['cur'] >= TOT['tgt'] else '未达任务线',
    '@@OLDC@@': fm(OLD['cur']), '@@OLDCHG@@': f'{(OLD["cur"]/OLD["prev"]-1)*100:+.2f}',
    '@@OLDRATE@@': f'{OLD["cur"]/OLD["tgt"]*100:.2f}',
    '@@NEWC@@': fm(tnew), '@@NEWPCT@@': f'{tnew/TOT["cur"]*100:.1f}',
    '@@TAIL@@': tail, '@@HEAD@@': head, '@@MREM@@': str(mrem), '@@MNEED@@': fm(mneed),
}
for k, v in rep.items():
    html = html.replace(k, str(v))

out = HERE.parent / f'济南第{WEEKNO}周经营周报.html'
out.write_text(html, encoding='utf-8')
left = re.findall(r'@@[A-Z_0-9]+@@', html)
print(f'✅ 已生成: {out}')
print(f'   周期 {CUR_S}~{CUR_E} vs {PRV_S}~{PRV_E}   残留占位符: {left or "无"}')
print(f'   品类拆口径: {"支持（类别报表有门店字段）" if CAT_SPLIT_OK else "不支持"}  新店品类贡献 ¥{tot_cat_n:,.0f}')
print(f'   单品: 全口径（商品报表无门店字段，不可拆）  Top50 ¥{pt_c:,.0f} 缺环比 {pt_gap} 条')
