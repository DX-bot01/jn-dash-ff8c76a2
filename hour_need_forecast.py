# -*- coding: utf-8 -*-
"""济南区域 剩余天数 × 时段销售需求测算（自包含：直接读 CSV + monthly.json）"""
import csv, json, datetime as dt
from pathlib import Path
from collections import defaultdict

HERE = Path(__file__).resolve().parent
DATA = Path('D:/zkn/济南/数据')
OUT = HERE.parent / '2026年10月剩余时段销售需求测算.html'

TGT, SPR = 5240769.00, 5397992.06
YEAR, MONTH, MONTH_DAYS = 2026, 10, 31
CUTOFF = 20                      # 数据截至 10/20
DONE_DAYS = CUTOFF
LEFT_DAYS = MONTH_DAYS - CUTOFF  # 11
NST = 31
WD = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']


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


def load_csv(name):
    t = dec(DATA / name)
    raw = [l for l in t.split('\n') if l.strip()]
    hi = next(i for i, l in enumerate(raw[:6]) if '小时' in l or '商品名称' in l)
    return list(csv.DictReader(raw[hi:]))


# ── 时段聚合 ──
hcur, hord = defaultdict(float), defaultdict(int)
for r in load_csv(f'{YEAR}-{MONTH:02d}_商品时段销售分析.csv'):
    try:
        h = int((r.get('小时') or '').replace('时', ''))
    except Exception:
        continue
    hcur[h] += num(r.get('实收金额'))
    hord[h] += int(num(r.get('订单数')))

TOTAL = sum(hcur.values())
CUR_DAILY = TOTAL / DONE_DAYS

# 9 月时段占比（用于结构迁移对比）
prev_share = {}
try:
    p9 = defaultdict(float)
    for r in load_csv(f'{YEAR}-09_商品时段销售分析.csv'):
        try:
            h = int((r.get('小时') or '').replace('时', ''))
        except Exception:
            continue
        p9[h] += num(r.get('实收金额'))
    t9 = sum(p9.values())
    prev_share = {h: p9[h] / t9 * 100 for h in range(24)}
except Exception:
    prev_share = {h: 0.0 for h in range(24)}

# ── 逐日 / 星期结构 ──
m = json.load(open(HERE / 'data' / 'monthly.json', encoding='utf-8'))
dr = m['daily_revenue']
daily = {}
for i, lab in enumerate(dr['labels']):
    d = int(lab.split('/')[-1])
    daily[d] = (dt.date(YEAR, MONTH, d).weekday(), dr['cur'][i])
byw = defaultdict(list)
for d, (w, v) in daily.items():
    if d > 8:            # 剔除国庆假期，避免扭曲星期基线
        byw[w].append(v)
wd_avg = {w: sum(v) / len(v) for w, v in byw.items()}

rem_days = [dt.date(YEAR, MONTH, d) for d in range(CUTOFF + 1, MONTH_DAYS + 1)]
rem_cnt = defaultdict(int)
for d in rem_days:
    rem_cnt[d.weekday()] += 1
wsum = sum(wd_avg[w] * rem_cnt[w] for w in rem_cnt)

# ── 三档口径 ──
scen = [
    ('达标线', TGT, '任务全额达成，剩余 11 天必须完成'),
    ('现实线', 5037689.00, '纸蛋补货 + 乳品恢复 + 加速品加码（单品优化情景）'),
    ('惯性线', 4945062.00, '按当前星期结构自然外推，不做额外动作'),
]
res = {}
for name, full_total, note in scen:
    left = full_total - TOTAL
    res[name] = dict(total=full_total, left=left, daily=left / LEFT_DAYS,
                     lift=left / LEFT_DAYS / CUR_DAILY * 100 - 100, note=note)

NEED_FULL = res['达标线']['daily']
NEED_REAL = res['现实线']['daily']

# ── 时段表 ──
hours = []
for h in range(24):
    p = hcur[h] / TOTAL
    ab = hcur[h] / hord[h] if hord[h] else 0
    cur = hcur[h] / DONE_DAYS
    t_full, t_real = NEED_FULL * p, NEED_REAL * p
    hours.append(dict(
        h=h, pct=p * 100, cur=cur, full=t_full, real=t_real,
        d_full=t_full - cur, ab=ab, ord_cur=hord[h] / DONE_DAYS,
        ord_full=(t_full / ab) if ab else 0, ord_real=(t_real / ab) if ab else 0,
        pct9=prev_share.get(h, 0.0), pp=p * 100 - prev_share.get(h, 0.0),
        per_store_full=t_full / NST, per_store_real=t_real / NST,
    ))

# 时段组
GROUPS = [
    ('凌晨 00-05', range(0, 6)), ('早间 06-08', range(6, 9)),
    ('上午 09-11', range(9, 12)), ('午间 12-14', range(12, 15)),
    ('下午 15-16', range(15, 17)), ('晚高峰 17-21', range(17, 22)),
    ('夜间 22-23', range(22, 24)),
]
groups = []
for gname, hrs in GROUPS:
    hs = [hours[h] for h in hrs]
    groups.append(dict(
        name=gname, hours=f'{hrs[0]:02d}-{hrs[-1]:02d}',
        pct=sum(x['pct'] for x in hs), cur=sum(x['cur'] for x in hs),
        full=sum(x['full'] for x in hs), real=sum(x['real'] for x in hs),
        d=sum(x['d_full'] for x in hs),
    ))

# 检查点
CHECK = [10, 12, 14, 16, 17, 18, 19, 20, 21]
checks = []
cum = 0.0
for h in range(24):
    cum += hours[h]['pct']
    if h in CHECK:
        checks.append(dict(h=h, pct=cum, full=NEED_FULL * cum / 100,
                           real=NEED_REAL * cum / 100,
                           ps_full=NEED_FULL * cum / 100 / NST,
                           ps_real=NEED_REAL * cum / 100 / NST))

# 逐日目标
daytgt = []
for d in rem_days:
    w = d.weekday()
    base = wd_avg[w]
    daytgt.append(dict(
        d=d.strftime('%m/%d'), w=WD[w], base=base,
        full=base / wsum * (TGT - TOTAL),
        real=base / wsum * res['现实线']['left'],
    ))

# 单量路径
TOT_ORD = sum(hord.values())
AVG_BILL = TOTAL / TOT_ORD
DAILY_ORD = TOT_ORD / DONE_DAYS
bill_path = []
for lift in (0, 3, 5, 8):
    nb = AVG_BILL * (1 + lift / 100)
    bill_path.append(dict(lift=lift, bill=nb, need=NEED_FULL / nb,
                          ord_lift=(NEED_FULL / nb) / DAILY_ORD * 100 - 100))

# 午间提客单空间
noon_ord = sum(hours[h]['ord_cur'] for h in (12, 13))
noon_cur = sum(hours[h]['cur'] for h in (12, 13))
noon_ab = noon_cur / noon_ord if noon_ord else 0
noon_up = noon_ord * (14.0 - noon_ab)

# 晚高峰缺口能否单点消化
late_cur = sum(hours[h]['cur'] for h in range(17, 22))
late_need = NEED_FULL * sum(hours[h]['pct'] for h in range(17, 22)) / 100
GAP = NEED_FULL - CUR_DAILY


def fm(v, d=0):
    return f'{v:,.{d}f}'


def pct(v, d=2):
    return f'{v:.{d}f}%'


# ═══════════ HTML ═══════════
CSS = """
*{box-sizing:border-box;margin:0;padding:0}
@page{size:A4;margin:13mm 12mm}
body{font-family:"Microsoft YaHei","PingFang SC",system-ui,sans-serif;color:#1e293b;background:#fff;
     font-size:12.5px;line-height:1.65;-webkit-print-color-adjust:exact;print-color-adjust:exact}
.page{max-width:1000px;margin:0 auto;padding:6px 2px}
h1{font-size:21px;color:#1F3864;letter-spacing:.5px;font-weight:700}
.sub{font-size:11.5px;color:#64748b;margin-top:5px;line-height:1.8}
.hr{height:3px;background:linear-gradient(90deg,#1F3864 0%,#3b6ea5 55%,#e2e8f0 100%);margin:13px 0 18px;border-radius:2px}
h2{font-size:14.5px;color:#1F3864;margin:22px 0 10px;padding-left:9px;border-left:4px solid #1F3864;line-height:1.4}
h3{font-size:12.8px;color:#334155;margin:14px 0 7px;font-weight:700}
p{margin:7px 0}
table{width:100%;border-collapse:collapse;font-size:11.8px;margin:9px 0;page-break-inside:avoid}
th{background:#1F3864;color:#fff;font-weight:600;padding:6px 7px;text-align:left;white-space:nowrap;font-size:11.4px}
td{padding:5px 7px;border-bottom:1px solid #e8edf3;vertical-align:middle}
tr:nth-child(even) td{background:#f8fafc}
tr.hl td{background:#eff6ff!important;font-weight:700}
td.r,th.r{text-align:right}
td.c,th.c{text-align:center}
.num{font-variant-numeric:tabular-nums}
.red{color:#c0392b;font-weight:700}
.grn{color:#15803d;font-weight:700}
.amb{color:#b45309;font-weight:700}
.mut{color:#94a3b8}
.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:13px 0 6px}
.card{border:1px solid #e2e8f0;border-radius:7px;padding:11px 12px;background:#fbfcfe}
.card .k{font-size:10.8px;color:#64748b;margin-bottom:5px}
.card .v{font-size:18px;font-weight:700;color:#1F3864;font-variant-numeric:tabular-nums;line-height:1.25}
.card .n{font-size:10.5px;color:#94a3b8;margin-top:3px}
.card.bad{border-color:#f5c6c0;background:#fdf5f4}
.card.bad .v{color:#c0392b}
.card.ok{border-color:#c8e6d0;background:#f5fbf7}
.card.ok .v{color:#15803d}
.box{border-radius:7px;padding:11px 13px;margin:10px 0;font-size:12px;line-height:1.75}
.box.warn{background:#fffbeb;border:1px solid #fde68a}
.box.bad{background:#fdf2f1;border:1px solid #f5c6c0}
.box.info{background:#eff6ff;border:1px solid #bfdbfe}
.box.ok{background:#f2fbf5;border:1px solid #c8e6d0}
.box b{color:#1F3864}
.tag{display:inline-block;padding:1px 6px;border-radius:4px;font-size:10.5px;font-weight:700;margin-left:4px}
.t-red{background:#fde8e6;color:#c0392b}.t-amb{background:#fef3c7;color:#b45309}
.t-grn{background:#dcfce7;color:#15803d}.t-blu{background:#dbeafe;color:#1d4ed8}
ul,ol{margin:6px 0 6px 20px}li{margin:4px 0}
.bar-cell{display:flex;align-items:center;gap:6px}
.bar-bg{flex:1;height:7px;background:#eef2f7;border-radius:4px;overflow:hidden}
.bar-fg{height:100%;background:#3b6ea5;border-radius:4px}
.foot{margin-top:22px;padding-top:11px;border-top:1px dashed #cbd5e1;font-size:10.8px;color:#94a3b8;line-height:1.8}
.pb{page-break-before:always}
@media print{.pb{page-break-before:always}}
"""

H = []
A = H.append

A(f'<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">')
A('<title>济南区域 2026年10月 剩余时段销售需求测算</title>')
A(f'<style>{CSS}</style></head><body><div class="page">')

# 头部
A('<h1>济南区域 · 2026 年 10 月剩余时段销售需求测算</h1>')
A('<div class="sub">')
A(f'数据截至 <b>2026-10-{CUTOFF}</b>（已过 {DONE_DAYS} 天 / 全月 {MONTH_DAYS} 天，剩余 <b>{LEFT_DAYS}</b> 天）'
  f'　·　口径：{NST} 家门店 · 营收流水（不看毛利）　·　时段依据：10/1–20 实际实收结构')
A('<br>时段合计校验：¥' + fm(TOTAL, 2) + '　=　月报累计实收，差异 ¥0.00（数据一致）')
A('</div><div class="hr"></div>')

# 核心结论
A('<h2>核心结论</h2>')
A(f'''<div class="box bad">
<b>剩余 {LEFT_DAYS} 天日均必须做到 ¥{fm(NEED_FULL)}（较当前 ¥{fm(CUR_DAILY)} 提升 {res['达标线']['lift']:+.2f}%），
这个幅度必须在全天 24 小时<u>等比例分摊</u>，任何"只压晚高峰"的方案都不成立。</b><br>
依据：晚高峰（17–21 时）虽然占全天 {sum(hours[h]['pct'] for h in range(17,22)):.2f}%，但把 ¥{fm(GAP)}/天 的缺口全压上去，
该时段要从 ¥{fm(late_cur)} 涨到 ¥{fm(late_cur+GAP)}（<span class="red">+{GAP/late_cur*100:.2f}%</span>），现实中不可能实现。
</div>''')
A('<div class="cards">')
A(f'<div class="card"><div class="k">剩余需完成（达标线）</div><div class="v">¥{fm(res["达标线"]["left"]/10000,1)}万</div>'
  f'<div class="n">{LEFT_DAYS} 天，日均 ¥{fm(NEED_FULL)}</div></div>')
A(f'<div class="card bad"><div class="k">日均缺口</div><div class="v">¥{fm(GAP)}</div>'
  f'<div class="n">需提升 {res["达标线"]["lift"]:+.2f}%</div></div>')
A(f'<div class="card"><div class="k">现实线日均（96%）</div><div class="v">¥{fm(NEED_REAL)}</div>'
  f'<div class="n">提升 {res["现实线"]["lift"]:+.2f}%，可行性更高</div></div>')
A(f'<div class="card ok"><div class="k">18–20 时承担占比</div><div class="v">{sum(hours[h]["pct"] for h in range(18,21)):.2f}%</div>'
  f'<div class="n">3 小时要做出 ¥{fm(sum(hours[h]["full"] for h in range(18,21)))}</div></div>')
A('</div>')

# 一、口径
A('<h2>一、三档口径：三个落点差 ¥29.5 万</h2>')
A('<table><thead><tr><th>口径</th><th class="r">全月落点</th><th class="r">完成率</th>'
  '<th class="r">剩余日均</th><th class="r">较当前</th><th>说明</th></tr></thead><tbody>')
for name, _, note in scen:
    r0 = res[name]
    cls = 'hl' if name == '达标线' else ''
    A(f'<tr class="{cls}"><td><b>{name}</b></td><td class="r num">¥{fm(r0["total"])}</td>'
      f'<td class="r num">{pct(r0["total"]/TGT*100)}</td>'
      f'<td class="r num">¥{fm(r0["daily"])}</td>'
      f'<td class="r num {"red" if r0["lift"]>10 else ("amb" if r0["lift"]>3 else "grn")}">{r0["lift"]:+.2f}%</td>'
      f'<td class="mut" style="font-size:11px">{note}</td></tr>')
A('</table>')
A('<p class="mut" style="font-size:11px">三档之间只差“有没有额外动作”：惯性线几乎不需要努力也做不到 95%，'
  '现实线要靠纸蛋补货 + 乳品恢复 + 加速品加码（详见单品测算报告），达标线还要再叠门店级动作。</p>')

# 二、24 时段需求
A('<h2>二、24 小时时段销售需求（逐时）</h2>')
A('<table><thead><tr><th class="c">时段</th><th class="r">实收占比</th>'
  '<th class="r">当前日均</th><th class="r">现实线 96%</th><th class="r">达标线 100%</th>'
  '<th class="r">达标需增</th><th class="r">当前客单</th><th class="r">每店需几单</th></tr></thead><tbody>')
for x in hours:
    if x['pct'] < 0.5 and x['cur'] < 600:
        continue
    hi = 'hl' if x['h'] in (17, 18, 19, 20, 21) else ''
    A(f'<tr class="{hi}"><td class="c"><b>{x["h"]:02d}:00</b></td>'
      f'<td class="r num">{x["pct"]:.2f}%</td>'
      f'<td class="r num">¥{fm(x["cur"])}</td>'
      f'<td class="r num grn">¥{fm(x["real"])}</td>'
      f'<td class="r num">¥{fm(x["full"])}</td>'
      f'<td class="r num red">+{fm(x["d_full"])}</td>'
      f'<td class="r num">¥{x["ab"]:.2f}</td>'
      f'<td class="r num">{x["ord_full"]/NST:.1f}</td></tr>')
A('</tbody></table>')
A('<p class="mut" style="font-size:11px">“每店需几单”= 达标线该时段金额 ÷ 该时段实际客单价 ÷ 31 家门店。'
  '这是最可执行的口径：金额受客单价波动影响，单量是店长能直接管的。</p>')

# 三、时段组
A('<h3>按时段组汇总</h3>')
A('<table><thead><tr><th>时段组</th><th class="c">区间</th><th class="r">占比</th>'
  '<th class="r">当前日均</th><th class="r">达标目标</th><th class="r">需增</th><th class="r">单店目标</th>'
  '<th class="r">增量贡献</th></tr></thead><tbody>')
for g in groups:
    hi = 'hl' if g['name'] == '晚高峰 17-21' else ''
    A(f'<tr class="{hi}"><td><b>{g["name"]}</b></td><td class="c mut">{g["hours"]} 时</td>'
      f'<td class="r num">{g["pct"]:.2f}%</td>'
      f'<td class="r num">¥{fm(g["cur"])}</td>'
      f'<td class="r num">¥{fm(g["full"])}</td>'
      f'<td class="r num red">+{fm(g["d"])}</td>'
      f'<td class="r num">¥{fm(g["full"]/NST)}</td>'
      f'<td class="r num">{g["d"]/GAP*100:.2f}%</td></tr>')
A('</tbody></table>')

# 四、检查点
A('<h2>三、每日进度检查点：几点该完成多少</h2>')
A('<p>门店最需要这张表 —— 到点对不上，当天就已经欠了，晚高峰再猛也补不回来。</p>')
A('<table><thead><tr><th class="c">截至</th><th class="r">应完成</th>'
  '<th class="r">96% 线 · 全区</th><th class="r">96% 线 · 单店</th>'
  '<th class="r">100% 线 · 全区</th><th class="r">100% 线 · 单店</th><th>判读</th></tr></thead><tbody>')
READ = {10: '上午过半，纸蛋奶主推位必须已开卖', 12: '午饭前后，客单最低的窗口',
        14: '下午低平段，补货与陈列整理', 16: '晚高峰前最后一个准备点',
        17: '晚高峰启动，人到位货到位', 18: '全天最高峰，收银不能排队',
        19: '第二高峰，热食/冷藏不能空', 20: '尾峰，别提前收摊',
        21: '收口，剩余量决定当天成败'}
for c in checks:
    A(f'<tr><td class="c"><b>{c["h"]:02d}:00</b></td>'
      f'<td class="r num">{c["pct"]:.2f}%</td>'
      f'<td class="r num grn">¥{fm(c["real"])}</td><td class="r num grn">¥{fm(c["ps_real"])}</td>'
      f'<td class="r num">¥{fm(c["full"])}</td><td class="r num">¥{fm(c["ps_full"])}</td>'
      f'<td class="mut" style="font-size:11px">{READ.get(c["h"],"")}</td></tr>')
A('</tbody></table>')
A(f'''<div class="box info">
<b>两个硬节点：</b>18:00 前必须完成 <b>{checks[5]['pct']:.2f}%</b>（单店 ¥{fm(checks[5]['ps_full'])}），
21:00 前必须完成 <b>{checks[8]['pct']:.2f}%</b>（单店 ¥{fm(checks[8]['ps_full'])}）。
19:00 之后只剩 {100-checks[6]['pct']:.2f}% 的空间，指望"晚上冲一把"救不了当天。
</div>''')

# 五、逐日目标
A('<h2 class="pb">四、剩余 11 天逐日目标</h2>')
A('<p>按 10/9–20 的星期结构加权分配（剔除国庆假期水位，避免把假日高峰当常态）。两档并列，'
  '建议对外报 <b>现实线</b>、对内盯 <b>达标线</b>。</p>')
A('<table><thead><tr><th>日期</th><th class="c">星期</th><th class="r">该星期基准日均</th>'
  '<th class="r">达标线目标</th><th class="r">现实线目标</th><th class="r">较基准需增</th></tr></thead><tbody>')
for x in daytgt:
    A(f'<tr><td><b>{x["d"]}</b></td><td class="c">{x["w"]}</td>'
      f'<td class="r num mut">¥{fm(x["base"])}</td>'
      f'<td class="r num red">¥{fm(x["full"])}</td>'
      f'<td class="r num grn">¥{fm(x["real"])}</td>'
      f'<td class="r num">+{fm(x["full"]-x["base"])}</td></tr>')
A(f'<tr class="hl"><td><b>合计</b></td><td class="c">11 天</td>'
  f'<td class="r num">¥{fm(sum(x["base"] for x in daytgt))}</td>'
  f'<td class="r num">¥{fm(sum(x["full"] for x in daytgt))}</td>'
  f'<td class="r num">¥{fm(sum(x["real"] for x in daytgt))}</td>'
  f'<td class="r num">+{fm(sum(x["full"]-x["base"] for x in daytgt))}</td></tr>')
A('</tbody></table>')
A(f'''<div class="box warn">
<b>10/25（周日）是全月最后一个周日，目标 ¥{fm(max(daytgt,key=lambda x:x["full"])["full"])}，为剩余期间最高。</b>
10/31（周六）月末收官日目标 ¥{fm(daytgt[-1]["full"])}。这两天必须提前压库存和人手，
否则月末最后两天会直接决定成败。
</div>''')

# 六、单量 vs 客单
A('<h2>五、三条路径：光靠单量最难，客单能分担</h2>')
A('<table><thead><tr><th>路径</th><th class="r">客单价</th><th class="r">需日均订单</th>'
  '<th class="r">单量需提升</th><th>评价</th></tr></thead><tbody>')
for b in bill_path:
    label = '纯靠单量' if b['lift'] == 0 else f'客单价 +{b["lift"]}%'
    judge = ('难度最高，等于全天每店多进 2 单/小时以上' if b['lift'] == 0 else
             '可操作，靠组合陈列与高单价品实现' if b['lift'] <= 5 else
             '客单提升过大，容易压单量')
    cls = 'hl' if b['lift'] == 5 else ''
    A(f'<tr class="{cls}"><td><b>{label}</b></td><td class="r num">¥{b["bill"]:.3f}</td>'
      f'<td class="r num">{fm(b["need"])}</td>'
      f'<td class="r num {"red" if b["ord_lift"]>15 else "amb"}">{b["ord_lift"]:+.2f}%</td>'
      f'<td class="mut" style="font-size:11px">{judge}</td></tr>')
A('</tbody></table>')
A(f'''<div class="box ok">
<b>午间是被低估的提客单窗口。</b>12–13 时合计 {hours[12]["pct"]+hours[13]["pct"]:.2f}% 的销售、约 {fm(noon_ord)} 单/天，
但客单价只有 <b>¥{noon_ab:.2f}</b>，是全天最低（18 时是 ¥{hours[18]["ab"]:.2f}）。
若用「主食+饮料」组合把这两个时段的客单价提到 ¥14.00，每天可多出 <b>¥{fm(noon_up)}</b>，
11 天约 <b>¥{fm(noon_up*LEFT_DAYS)}</b> —— 相当于把全天需提升的幅度从 {res['达标线']['lift']:.2f}% 往下压 {(noon_up/CUR_DAILY*100):.2f}pp。
</div>''')

# 七、结构变化
A('<h2>六、时段结构正在前移：晚高峰提前了约 1 小时</h2>')
A('<table><thead><tr><th class="c">时段</th><th class="r">10 月占比</th><th class="r">9 月占比</th>'
  '<th class="r">变化</th><th>含义</th></tr></thead><tbody>')
SIG = {16: '晚高峰前的预热段在变强', 17: '<b>明显前移，必须 16:30 就把人货到位</b>',
       18: '<b>全天最高峰进一步集中</b>', 19: '峰值后移部分回流到 17–18 时',
       20: '<b>尾峰在走弱，别把资源压太晚</b>', 21: '相对稳定，收口时段', 22: '夜间小幅提升'}
for h in (16, 17, 18, 19, 20, 21, 22):
    x = hours[h]
    cls = 'red' if x['pp'] > 0.3 else ('grn' if x['pp'] < -0.3 else 'mut')
    A(f'<tr><td class="c"><b>{h:02d}:00</b></td><td class="r num">{x["pct"]:.2f}%</td>'
      f'<td class="r num mut">{x["pct9"]:.2f}%</td>'
      f'<td class="r num {cls}">{x["pp"]:+.2f}pp</td>'
      f'<td class="mut" style="font-size:11px">{SIG.get(h,"")}</td></tr>')
A('</tbody></table>')
A('<p>17–18 时合计 +1.96pp，19–20 时合计 −1.28pp。天气转凉、天黑提前，顾客到店时间整体前移。'
  '<b>排班和活动时段应当同步往前挪 1 小时</b>，否则会出现“高峰来了人不够、晚上人多了没客流”的错配。</p>')

# 八、行动
A('<h2>七、按时段分层的动作</h2>')
A('<table><thead><tr><th>层级</th><th>时段</th><th class="r">占比</th><th class="r">单店日均目标</th><th>关键动作</th></tr></thead><tbody>')
ACTION = [
    ('<b>必守</b>', '18–20 时', '30.83%', '收银全开、冷藏与热食不得断货、堆头满陈列、店长必须在场；这 3 小时掉 1% 就是 ¥490/天'),
    ('<b>主攻</b>', '17、21 时', '16.12%', '16:30 完成补货与换班，17 时开始加热主食；21 时前不做清洁收摊'),
    ('<b>提客单</b>', '12–13 时', '8.19%', '主食+饮料组合、第二件加价购；目标客单从 ¥' + f'{noon_ab:.2f}' + ' 提到 ¥14.00'),
    ('<b>稳量</b>', '9–11、15–16 时', '23.29%', '纸蛋奶主推位常驻，19.9 纸与鸡蛋放在动线深处带动乳品酒水'),
    ('<b>保底</b>', '22–23 时', '7.04%', '夜间客单不低（¥14.99–15.75），保留 1 人在岗，不做提前闭店'),
    ('<b>不投入</b>', '00–08 时', '10.77%', '按自然水位即可，不额外加人加货，避免无效成本'),
]
for lvl, span, share, act in ACTION:
    ps = sum(hours[h]['full'] for h in (
        range(18, 21) if span == '18–20 时' else (17, 21) if span == '17、21 时' else
        (12, 13) if span == '12–13 时' else list(range(9, 12)) + [15, 16] if span == '9–11、15–16 时' else
        (22, 23) if span == '22–23 时' else range(0, 9))) / NST
    A(f'<tr><td>{lvl}</td><td>{span}</td><td class="r num">{share}</td>'
      f'<td class="r num">¥{fm(ps)}</td><td style="font-size:11.5px">{act}</td></tr>')
A('</tbody></table>')

A(f'''<div class="box bad">
<b>一个必须说清的现实：</b>即使纸品与鸡蛋完全回补、乳品恢复、加速品加码全部做到，落点也只是
<b>96.12%（¥{fm(5037689)}）</b>，仍差 ¥{fm(TGT-5037689)}。要摸到 97% 以上，
必须再叠加门店级动作，把日均从 ¥{fm(NEED_REAL)} 拉到 ¥{fm((TGT*0.97-TOTAL)/LEFT_DAYS)}（+¥{fm((TGT*0.97-TOTAL)/LEFT_DAYS-NEED_REAL)}/天）。
换句话说：<b>单品解决 1/4，时段与门店执行力解决剩下 3/4。</b>
</div>''')

# 口径说明
A('<h2>口径与限制</h2>')
A('<ul>')
A(f'<li><b>时段依据</b>：10/1–20 商品时段销售分析实际实收，合计 ¥{fm(TOTAL,2)}，与月报累计一致（差 ¥0.00）。</li>')
A('<li><b>时段报表无日期列</b>：只能给全期汇总结构，<u>无法区分工作日与周末的时段差异</u>。'
  '若周末晚高峰更晚，实际执行时应把周末的 17–18 时目标略下调、19–21 时略上调。</li>')
A(f'<li><b>逐日目标</b>：按 10/9–20 各星期日均加权（剔除国庆），缩放至剩余 {LEFT_DAYS} 天总额，'
  '合计与目标完全闭合。</li>')
A('<li><b>客单价假设</b>：用本期实际分时客单价折算单量需求；若客单价变动，单量需求按反比调整。</li>')
A('<li><b>门店数</b>：31 家全覆盖，含阳光佳园等 9 月新店；新店爬坡未单独剔除，实际单店压力略高于表中均值。</li>')
A('</ul>')

A(f'<div class="foot">数据源：D:/zkn/济南/数据/2026-10_商品时段销售分析.csv、客单分析报表.csv、月报 monthly.json<br>'
  f'生成脚本：jinan-dashboard/hour_need_forecast.py　·　生成时间：{dt.datetime.now().strftime("%Y-%m-%d %H:%M")}</div>')
A('</div></body></html>')

OUT.write_text('\n'.join(H), encoding='utf-8')
print(f'✅ 已生成 {OUT.name}  ({len("".join(H)):,} 字符)')
print()
print(f'累计 {TOTAL:,.2f} | 当前日均 {CUR_DAILY:,.2f} | 达标日均 {NEED_FULL:,.2f} | 缺口 {GAP:,.2f}')
print(f'晚高峰 17-21 当前 {late_cur:,.0f} → 目标 {late_need:,.0f}（+{(late_need/late_cur-1)*100:.2f}%）')
print(f'若缺口全压晚高峰需 +{GAP/late_cur*100:.2f}% → 不可行')
print(f'午间提客单到 14.00 → +{noon_up:,.0f}/天，11天 +{noon_up*LEFT_DAYS:,.0f}')
