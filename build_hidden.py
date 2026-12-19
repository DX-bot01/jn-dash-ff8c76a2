# -*- coding: utf-8 -*-
"""
个人任务跟踪（内部版）生成器
—— 基于 L 自己背的总任务口径，与门店任务口径并行对照
用法：python build_hidden.py
依赖：data/monthly.json 的 daily_track（由 convert.py 生成）
输出：工作区根目录 `YYYY年M月个人任务跟踪（内部）.html`
"""
import json, io, os, datetime

# ============ 配置 ============
MY_TARGET = 4948241.00          # 个人负责的总任务（12月：门店口径 ¥5,248,241 − 固定扣减 ¥300,000，同11月推导逻辑）
BASE = os.environ.get('ZKN_PROJ_ROOT') or r'C:/Users/L/WorkBuddy/2026-06-16-11-02-47'
DASH = os.path.join(BASE, 'jinan-dashboard') if not os.environ.get('ZKN_PROJ_ROOT') else BASE

M = json.load(io.open(os.path.join(DASH, 'data/monthly.json'), encoding='utf-8'))
TRACK = M.get('daily_track') or {}
# 任务配置自动取月份最新的 targets-YYYY-MM.json（换月不用改代码）
import glob as _glob
_TASK_DIR = os.environ.get('ZKN_TASK_DIR') or r'D:/zkn/济南/任务配置'
_tg_cands = sorted(_glob.glob(os.path.join(_TASK_DIR, 'targets-2*-*.json')))
_tg_path = _tg_cands[-1] if _tg_cands else os.path.join(_TASK_DIR, 'targets.json')
TGT_JSON = json.load(io.open(_tg_path, encoding='utf-8'))

# ============ 基础量 ============
MONTH = TRACK.get('month') or M.get('date', '')[:7]
DAYS = int(TRACK.get('month_days') or 30)
LABELS = TRACK.get('labels') or []
ELAPSED = int(TRACK.get('elapsed_days') or len(LABELS))
STORE_TARGET = sum(float(v.get('target') or 0) for v in TGT_JSON.get('stores', {}).values())   # 门店合计任务（各店 target 之和，不受全盘总任务覆盖影响）
STORE_SPRINT = sum(float(v.get('sprint') or 0) for v in TGT_JSON.get('stores', {}).values())

# 逐日合计
DAILY = []
for i in range(ELAPSED):
    s = 0.0
    for a in TRACK.get('areas', []):
        d = a.get('daily') or []
        if i < len(d):
            s += float(d[i] or 0)
    DAILY.append(round(s, 2))

CUM = round(sum(DAILY), 2)

# ============ 我的口径 ============
MY_DAY = MY_TARGET / DAYS
MY_SHOULD = MY_DAY * ELAPSED
MY_RATE = CUM / MY_TARGET * 100
MY_PRAG = CUM / MY_SHOULD * 100 if MY_SHOULD else 0
MY_GAP = MY_TARGET - CUM
MY_REMAIN = DAYS - ELAPSED
MY_NEED = MY_GAP / MY_REMAIN if MY_REMAIN > 0 else MY_GAP
MY_CUR_DAY = CUM / ELAPSED if ELAPSED else 0
IS_CLOSED = MY_REMAIN <= 0          # 月度已收官：不再按剩余天倒推

# 门店口径
ST_DAY = STORE_TARGET / DAYS
ST_SHOULD = ST_DAY * ELAPSED
ST_RATE = CUM / STORE_TARGET * 100
ST_PRAG = CUM / ST_SHOULD * 100 if ST_SHOULD else 0
ST_GAP = STORE_TARGET - CUM
ST_NEED = ST_GAP / MY_REMAIN if MY_REMAIN > 0 else ST_GAP

# 预测
FORECAST = MY_CUR_DAY * DAYS
FORECAST_RATE = FORECAST / MY_TARGET * 100
REC3 = sum(DAILY[-3:]) / min(3, len(DAILY)) if DAILY else 0
FORECAST3 = REC3 * DAYS
FORECAST3_RATE = FORECAST3 / MY_TARGET * 100

# 分区（按门店任务占比等比缩放）
AREAS = []
for a in TRACK.get('areas', []):
    st = float(a.get('month_target') or 0)
    my = MY_TARGET * st / STORE_TARGET if STORE_TARGET else 0
    d = a.get('daily') or []
    cum = sum(float(x or 0) for x in d)
    el = len(d)
    should = my / DAYS * el
    AREAS.append(dict(
        name=a.get('name'), mgr=a.get('manager'), n=int(a.get('stores') or 0),
        store_t=st, my_t=my, cum=cum, elapsed=el,
        rate=cum / my * 100 if my else 0,
        prag=cum / should * 100 if should else 0,
        gap=my - cum,
        need=(my - cum) / (DAYS - el) if DAYS > el else (my - cum),
    ))

# 节点检查
NODES = [(10, '上旬收口'), (15, '中旬过半'), (20, '关键生死线'), (25, '最后一周'), (27, '冲刺窗口')]

# ============ 工具 ============
def fm(v, d=0):
    if v is None: return '—'
    return format(round(v, d), ',.%df' % d)

def pct(v, d=2):
    if v is None: return '—'
    return ('%.' + str(d) + 'f%%') % v

def sgn(v, d=2):
    if v is None: return '—'
    return ('%+.' + str(d) + 'f%%') % v

def cls(v, good=100, warn=95):
    return 'g' if v >= good else ('a' if v >= warn else 'r')

def day_label(d):
    """第 d 天对应的真实日期"""
    try:
        y, m = int(MONTH[:4]), int(MONTH[5:7])
        return '%d/%02d' % (m, d)
    except Exception:
        return 'D%d' % d

def bar(v, cap=100):
    return min(max(v, 0), cap)

# ============ 生成 HTML ============
month_cn = '%s年%d月' % (MONTH[:4], int(MONTH[5:7])) if MONTH else '本期'

rows_day = []
acc = 0.0
for i, v in enumerate(DAILY):
    acc += v
    should = MY_DAY * (i + 1)
    rate = acc / should * 100 if should else 0
    prev = DAILY[i - 1] if i > 0 else None
    dod = (v / prev - 1) * 100 if prev else None
    rows_day.append(
        '<tr><td class="mono">%s</td><td class="n">%s</td>'
        '<td class="n %s">%s</td><td class="n">%s</td>'
        '<td class="n dim">%s</td><td class="n %s">%s</td></tr>' % (
            LABELS[i] if i < len(LABELS) else 'D%d' % (i + 1),
            fm(v), 'g' if (dod or 0) >= 0 else 'r', sgn(dod) if dod is not None else '—',
            fm(acc), fm(should), cls(rate), pct(rate, 1)))

rows_node = []
for d, note in NODES:
    tgt = MY_TARGET / DAYS * d
    if d == ELAPSED:
        st_tag = '<span class="pill a">今天</span>'
    elif d < ELAPSED:
        st_tag = '<span class="pill g">已过</span>'
    else:
        st_tag = '<span class="pill dim">未到</span>'
    gap_now = tgt - CUM
    need_d = max(d - ELAPSED, 1) if d > ELAPSED else 0
    rows_node.append(
        '<tr><td>%d 天<span class="dim">·%s</span></td><td class="mono dim">%s</td>'
        '<td class="n">%s</td><td class="n">%s</td>'
        '<td class="n %s">%s</td><td class="n %s">%s</td><td class="n">%s</td><td>%s</td></tr>' % (
            d, note, day_label(d),
            pct(d / DAYS * 100, 1), fm(tgt),
            ('r' if gap_now > 0 else 'g'), fm(gap_now) if gap_now > 0 else '已达成',
            ('r' if need_d and (gap_now / need_d) > MY_DAY * 1.2 else ('a' if need_d else 'dim')),
            fm(gap_now / need_d) if need_d and gap_now > 0 else '—',
            need_d if need_d else '—',
            st_tag))

rows_area = []
for a in AREAS:
    rows_area.append(
        '<tr><td><b>%s</b> <span class="dim">%s</span></td><td class="n dim">%d</td>'
        '<td class="n">%s</td><td class="n">%s</td><td class="n %s">%s</td>'
        '<td class="n %s">%s</td><td class="n">%s</td></tr>' % (
            a['name'], a['mgr'], a['n'], fm(a['my_t']), fm(a['cum']),
            cls(a['rate']), pct(a['rate'], 1),
            cls(a['prag']), pct(a['prag'], 1), fm(a['need'])))

html = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>@@title@@ · 个人任务跟踪（内部）</title>
<style>
:root{
  --bg:#0b0f17; --card:#121926; --card2:#0f1622; --line:#1f2a3a; --line2:#182231;
  --ink:#e6edf6; --ink2:#a9b6c9; --dim:#6b7d94;
  --red:#ff6b5e; --grn:#3fd07a; --amb:#f0b429; --blu:#5aa9ff;
}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--bg);color:var(--ink);
  font-family:"Microsoft YaHei","PingFang SC",system-ui,sans-serif;font-size:13px;line-height:1.6;
  -webkit-font-smoothing:antialiased}
.wrap{max-width:1080px;margin:0 auto;padding:26px 22px 60px}
.head{display:flex;align-items:flex-end;gap:16px;padding-bottom:16px;border-bottom:1px solid var(--line);margin-bottom:18px}
h1{font-size:19px;font-weight:700;letter-spacing:-.3px}
h1 em{font-style:normal;color:var(--blu)}
.sub{font-size:11.5px;color:var(--dim);margin-top:3px}
.head .right{margin-left:auto;text-align:right;font-size:11.5px;color:var(--dim)}
.head .right b{display:block;font-size:14px;color:var(--ink);font-weight:600}

.kpi{display:grid;grid-template-columns:repeat(4,1fr);gap:11px;margin-bottom:16px}
.k{background:var(--card);border:1px solid var(--line);border-radius:7px;padding:14px 15px;position:relative;overflow:hidden}
.k::after{content:'';position:absolute;left:0;top:0;bottom:0;width:2px;background:var(--blu)}
.k.r::after{background:var(--red)} .k.a::after{background:var(--amb)} .k.g::after{background:var(--grn)}
.k .t{font-size:11px;color:var(--dim);letter-spacing:.2px}
.k .v{font-size:23px;font-weight:700;letter-spacing:-.7px;margin:4px 0 2px;font-variant-numeric:tabular-nums}
.k .v.r{color:var(--red)} .k .v.a{color:var(--amb)} .k .v.g{color:var(--grn)} .k .v.b{color:var(--blu)}
.k .s{font-size:11px;color:var(--dim)}
.k .s b{color:var(--ink2);font-weight:600}
.track{height:4px;background:#1a2332;border-radius:2px;margin-top:10px;position:relative;overflow:hidden}
.track i{display:block;height:100%;background:var(--blu);border-radius:2px}
.track i.r{background:var(--red)} .track i.a{background:var(--amb)} .track i.g{background:var(--grn)}
.track u{position:absolute;top:-2px;bottom:-2px;width:1.5px;background:#43546b}

h2{font-size:13.5px;font-weight:700;margin:24px 0 10px;padding-left:9px;border-left:3px solid var(--blu);color:var(--ink)}
h2 span{font-size:11px;color:var(--dim);font-weight:400;margin-left:7px}
.note{font-size:11.5px;color:var(--dim);margin:7px 0 0;line-height:1.65}

table{width:100%;border-collapse:collapse;font-size:12px;background:var(--card);border-radius:6px;overflow:hidden}
th{background:#16202f;color:var(--ink2);font-weight:600;padding:8px 9px;text-align:left;font-size:11px;white-space:nowrap;border-bottom:1px solid var(--line)}
td{padding:7px 9px;border-bottom:1px solid var(--line2)}
tbody tr:last-child td{border-bottom:none}
tbody tr:hover{background:#16202f}
.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.mono{font-variant-numeric:tabular-nums;font-size:11.5px}
.dim{color:var(--dim)}
.r{color:var(--red)} .g{color:var(--grn)} .a{color:var(--amb)} .b{color:var(--blu)}
.pill{display:inline-block;padding:1px 7px;border-radius:9px;font-size:10px;font-weight:600}
.pill.r{background:rgba(255,107,94,.14);color:var(--red)}
.pill.g{background:rgba(63,208,122,.13);color:var(--grn)}
.pill.a{background:rgba(240,180,41,.14);color:var(--amb)}
.pill.dim{background:#1a2332;color:var(--dim)}
.pill.b{background:rgba(90,169,255,.14);color:var(--blu)}

.dual{display:grid;grid-template-columns:1fr 1fr;gap:11px;margin-bottom:6px}
.dual .box{background:var(--card);border:1px solid var(--line);border-radius:7px;padding:14px 15px}
.dual .box.mine{border-color:rgba(90,169,255,.42);background:linear-gradient(160deg,#132033,#121926)}
.dual .box h4{font-size:12px;font-weight:600;color:var(--ink2);margin-bottom:9px;display:flex;align-items:center;gap:7px}
.dual .box h4 .dot{width:6px;height:6px;border-radius:50%;background:var(--dim)}
.dual .box.mine h4 .dot{background:var(--blu)}
.dual .row{display:flex;justify-content:space-between;padding:5px 0;font-size:12px;border-bottom:1px dashed var(--line2)}
.dual .row:last-child{border-bottom:none}
.dual .row span{color:var(--dim)}
.dual .row b{font-variant-numeric:tabular-nums;font-weight:600}

.alert{background:linear-gradient(135deg,rgba(240,180,41,.1),rgba(240,180,41,.03));
  border:1px solid rgba(240,180,41,.3);border-radius:7px;padding:13px 15px;margin:14px 0;font-size:12.5px;color:#f3d18a}
.alert b{color:#ffd76e}
.alert.calm{background:linear-gradient(135deg,rgba(63,208,122,.09),rgba(63,208,122,.02));
  border-color:rgba(63,208,122,.28);color:#8fe0ae}
.alert.calm b{color:#a8f0c2}

.foot{margin-top:30px;padding-top:13px;border-top:1px solid var(--line);font-size:10.8px;color:var(--dim);line-height:1.75}
@media(max-width:860px){.kpi,.dual{grid-template-columns:1fr 1fr}.wrap{padding:18px 14px}}
@media print{
  body{background:#fff;color:#111}
  .wrap{max-width:100%;padding:0}
  .k,.dual .box,table{background:#fafbfd;border-color:#dde3ea}
  th{background:#eef1f6;color:#333}
  td{border-color:#eef1f6} tbody tr:hover{background:transparent}
  .dim{color:#888}.r{color:#c0392b}.g{color:#1e7a4b}.a{color:#b57614}.b{color:#1F3864}
  h1,h2,.k .v{color:#111} .k .v.r{color:#c0392b}.k .v.g{color:#1e7a4b}.k .v.a{color:#b57614}.k .v.b{color:#1F3864}
  .alert{background:#fdf8ec;border-color:#e8d8a8;color:#7a5a10}
  table{page-break-inside:avoid} tr{page-break-inside:avoid}
}
</style></head><body><div class="wrap">

<div class="head">
  <div>
    <h1>个人任务跟踪 · <em>@@month_cn@@</em></h1>
    <div class="sub">内部版 · 不对外 · 基于个人负责的总任务口径 @@my_target@@</div>
  </div>
  <div class="right">
    <span>数据截止</span><b>@@through@@（@@days_elapsed@@ 天）</b>
  </div>
</div>

<div class="kpi">
  <div class="k @@k1cls@@">
    <div class="t">我的完成率</div>
    <div class="v @@k1cls@@">@@my_rate@@</div>
    <div class="s">累计 <b>¥@@cum@@</b> / 任务 ¥@@my_target_short@@</div>
    <div class="track"><i class="@@k1cls@@" style="width:@@b1s@@%%"></i><u style="left:@@b1ts@@%%"></u></div>
  </div>
  <div class="k @@k2cls@@">
    <div class="t">进度达成（含金量指标）</div>
    <div class="v @@k2cls@@">@@my_prag@@</div>
    <div class="s">应达 <b>¥@@my_should@@</b>，实收 ¥@@cum@@</div>
    <div class="track"><i class="@@k2cls@@" style="width:@@b2s@@%%"></i><u style="left:@@b2ts@@%%"></u></div>
  </div>
  <div class="k @@k3cls@@">
    <div class="t">还需完成</div>
    <div class="v @@k3cls@@">¥@@my_gap_short@@</div>
    <div class="s">@@k3sub@@</div>
  </div>
  <div class="k @@k4cls@@">
    <div class="t">@@k4t@@</div>
    <div class="v @@k4cls@@">@@k4v@@</div>
    <div class="s">@@k4sub@@</div>
  </div>
</div>

<h2>两个口径对照<span>同一份业绩，两个任务基数</span></h2>
<div class="dual">
  <div class="box mine">
    <h4><span class="dot"></span>我的口径（个人负责）</h4>
    <div class="row"><span>任务</span><b class="b">¥@@my_target@@</b></div>
    <div class="row"><span>日均需</span><b>¥@@my_day@@</b></div>
    <div class="row"><span>完成率</span><b class="b">@@my_rate@@</b></div>
    <div class="row"><span>进度达成</span><b class="@@k2cls@@">@@my_prag@@</b></div>
    <div class="row"><span>剩余日均需</span><b>¥@@my_need@@</b></div>
  </div>
  <div class="box">
    <h4><span class="dot"></span>门店口径（31 店任务合计）</h4>
    <div class="row"><span>任务</span><b>¥@@store_target@@</b></div>
    <div class="row"><span>日均需</span><b>¥@@store_day@@</b></div>
    <div class="row"><span>完成率</span><b>@@store_rate@@</b></div>
    <div class="row"><span>进度达成</span><b class="@@st_cls@@">@@store_prag@@</b></div>
    <div class="row"><span>剩余日均需</span><b>¥@@store_need@@</b></div>
  </div>
</div>
<p class="note">两个口径的差额 <b>¥@@diff@@</b>（我的任务比门店合计低 @@diff_pct@@）。同一份实际业绩下，<b>我的进度达成 @@my_prag@@，门店口径 @@store_prag@@，差 @@prag_diff_s@@pp</b>——汇报时看哪个口径，结论会差一个量级。</p>

@@alert_html@@

<h2>逐日复盘<span>我的口径应达 vs 实际</span></h2>
<table>
<thead><tr><th>日期</th><th class="n">当日实收</th><th class="n">较前日</th><th class="n">累计</th><th class="n">我的应达</th><th class="n">进度达成</th></tr></thead>
<tbody>@@rows_day@@</tbody>
</table>

<h2>节点检查<span>按我的任务口径算的过关线</span></h2>
<table>
<thead><tr><th>节点</th><th class="mono">日期</th><th class="n">时间进度</th><th class="n">应达累计</th><th class="n">需补</th><th class="n">还需日均</th><th class="n">剩余天</th><th>状态</th></tr></thead>
<tbody>@@rows_node@@</tbody>
</table>

<h2>分区参考<span>按门店任务占比等比折算，仅作抓手参考</span></h2>
<table>
<thead><tr><th>区域 / 负责人</th><th class="n">店</th><th class="n">我的任务（折算）</th><th class="n">累计</th><th class="n">完成率</th><th class="n">进度达成</th><th class="n">@@need_col@@</th></tr></thead>
<tbody>@@rows_area@@</tbody>
</table>
<p class="note">分区数字是按「各区门店任务占比 × 我的总任务」等比折算的<b>参考值</b>，不代表各区实际被考核的额度。门店层面不拆——那是门店任务口径的事。</p>

<div class="foot">
口径说明：<br>
· 我的任务 <b>¥@@my_target@@</b>（个人负责，÷@@days_total@@ 天，日均 ¥@@my_day@@）；门店任务合计 ¥@@store_target@@（冲刺 ¥@@store_sprint@@）。<br>
· 完成率 = 累计 ÷ 任务；<b>进度达成 = 累计 ÷（任务 ÷ @@days_total@@ × 已过天数）</b>，后者才是「有没有跟上节奏」的判据。<br>
· 数据源：ERP 客单分析报表，实际 @@days_elapsed@@ 天（@@through@@）；本页不发布、不上看板，仅内部使用。<br>
· 生成时间 @@gen@@
</div>

</div></body></html>"""

# 预格式化（避免模板里写格式串）
_b1 = bar(MY_RATE); _b1t = bar(ELAPSED / DAYS * 100)
_b2 = bar(MY_PRAG); _b2t = 100.0
_ratio = (MY_NEED / MY_CUR_DAY) if MY_CUR_DAY else 1.0

DATA = dict(
    days_elapsed=str(ELAPSED), days_remain=str(MY_REMAIN), days_total=str(DAYS),
    b1s='%.1f' % _b1, b1ts='%.1f' % _b1t,
    b2s='%.1f' % _b2, b2ts='%.1f' % _b2t,
    ratio_s='%.2f' % _ratio,
    prag_diff_s='%.2f' % (MY_PRAG - ST_PRAG),

    title=month_cn,
    month_cn=month_cn,
    my_target=fm(MY_TARGET, 2),
    my_target_short=fm(MY_TARGET),
    store_target=fm(STORE_TARGET, 2),
    store_sprint=fm(STORE_SPRINT, 2),
    store_day=fm(ST_DAY, 2),
    store_rate=pct(ST_RATE),
    store_prag=pct(ST_PRAG),
    store_need=fm(ST_NEED),
    st_cls=cls(ST_PRAG),
    cum=fm(CUM, 2),
    through=(LABELS[-1].replace('/', '-') if LABELS else '—'),
    elapsed=ELAPSED,
    days=DAYS,
    remain=MY_REMAIN,
    my_rate=pct(MY_RATE),
    my_prag=pct(MY_PRAG),
    my_should=fm(MY_SHOULD, 2),
    my_gap=fm(MY_GAP, 2),
    my_gap_short=fm(MY_GAP),
    my_need=fm(MY_NEED, 2),
    my_day=fm(MY_DAY, 2),
    cur_day=fm(MY_CUR_DAY),
    k1cls=cls(MY_RATE, 100, 95) if False else ('g' if MY_RATE >= DAYS and False else cls(MY_PRAG)),
    k2cls=cls(MY_PRAG),
    k3cls=('g' if MY_GAP <= 0 else ('a' if MY_RATE >= 95 else 'r')) if IS_CLOSED else ('r' if MY_NEED > MY_DAY * 1.15 else ('a' if MY_NEED > MY_DAY else 'g')),
    k3sub=('11 月已收官，缺口 ¥%s（完成率 %s）' % (fm(MY_GAP, 2), pct(MY_RATE))) if IS_CLOSED else ('剩余 <b>%d 天</b>，日均需 <b>¥%s</b>' % (MY_REMAIN, fm(MY_NEED, 2))),
    k4t='收官判定' if IS_CLOSED else '当前日均 vs 需要日均',
    k4v=(pct(MY_RATE)) if IS_CLOSED else ('×%s' % ('%.2f' % (MY_NEED / MY_CUR_DAY if MY_CUR_DAY else 1))),
    k4sub=('实收 ¥%s / 任务 ¥%s' % (fm(CUM), fm(MY_TARGET))) if IS_CLOSED else ('现 <b>¥%s</b> → 需 <b>¥%s</b>' % (fm(MY_CUR_DAY), fm(MY_NEED, 2))),
    k4cls=('g' if MY_RATE >= 100 else ('a' if MY_RATE >= 90 else 'r')) if IS_CLOSED else ('r' if (MY_NEED / MY_CUR_DAY if MY_CUR_DAY else 1) > 1.15 else ('a' if (MY_NEED / MY_CUR_DAY if MY_CUR_DAY else 1) > 1.0 else 'g')),
    diff=fm(STORE_TARGET - MY_TARGET, 2),
    diff_pct=pct((STORE_TARGET - MY_TARGET) / STORE_TARGET * 100, 2) if STORE_TARGET else '—',
    rows_day=''.join(rows_day),
    rows_node=''.join(rows_node),
    rows_area=''.join(rows_area),
    need_col=('缺口' if IS_CLOSED else '剩余日均需'),
    alert_html=(
        '<div class="alert calm">11 月已收官：实收 <b>¥%s</b>，我的任务完成度 <b>%s</b>，缺口 <b>¥%s</b>。'
        '日均 ¥%s（任务日均 ¥%s）。口径说明：¥%s 为 L 个人负责口径，门店任务合计 ¥%s，差额 ¥%s 属设计使然。'
        '下一步：12 月任务建议 ¥4,813,979（日均 ¥155,290），按此重置跟踪。</div>' % (
            fm(CUM, 2), pct(MY_RATE, 2), fm(MY_GAP, 2), fm(MY_CUR_DAY), fm(MY_DAY),
            fm(MY_TARGET), fm(STORE_TARGET), fm(STORE_TARGET - MY_TARGET))
    ) if IS_CLOSED and MY_GAP > 0 else (
        '<div class="alert calm">月度已收官：实收 <b>¥%s</b>，任务完成度 <b>%s</b>，缺口 ¥%s。</div>' % (
            fm(CUM, 2), pct(MY_RATE, 2), fm(max(MY_GAP, 0), 2))
    ) if IS_CLOSED else (
        '<div class="alert">按当前日均 <b>¥%s</b> 线性外推，月末约 <b>¥%s</b>，我的任务完成度 <b>%s</b>，'
        '差 <b>¥%s</b>。近 3 天日均 ¥%s（外推 %s）。<br>'
        '要完成，剩余 %d 天必须做到日均 <b>¥%s</b>，比现在高 <b>%s</b>。</div>' % (
            fm(MY_CUR_DAY), fm(FORECAST), pct(FORECAST_RATE, 1),
            fm(MY_TARGET - FORECAST), fm(REC3), pct(FORECAST3_RATE, 1),
            MY_REMAIN, fm(MY_NEED),
            sgn((MY_NEED / MY_CUR_DAY - 1) * 100, 1) if MY_CUR_DAY else '—')
    ) if FORECAST_RATE < 100 else (
        '<div class="alert calm">按当前日均 <b>¥%s</b> 线性外推，月末约 <b>¥%s</b>，'
        '<b>可以完成我的任务</b>（%s）。保持节奏即可。</div>' % (
            fm(MY_CUR_DAY), fm(FORECAST), pct(FORECAST_RATE, 1))
    ),
    gen=datetime.datetime.now().strftime('%Y-%m-%d %H:%M'),)

for _k, _v in DATA.items():
    html = html.replace("@@" + _k + "@@", str(_v))


out = os.path.join(BASE, '%s个人任务跟踪（内部）.html' % month_cn)
io.open(out, 'w', encoding='utf-8').write(html)
print('✅ 已生成 →', out, '%.1f KB' % (os.path.getsize(out) / 1024))
print()
print('我的任务    ¥%s  (÷%d 天 = 日均 ¥%s)' % (fm(MY_TARGET, 2), DAYS, fm(MY_DAY, 2)))
print('累计        ¥%s  (%d 天)' % (fm(CUM, 2), ELAPSED))
print('完成率      %s   进度达成 %s' % (pct(MY_RATE), pct(MY_PRAG)))
if IS_CLOSED:
    print('收官        缺口 ¥%s（完成率 %s），日均 ¥%s' % (fm(MY_GAP, 2), pct(MY_RATE, 2), fm(MY_CUR_DAY)))
else:
    print('还需        ¥%s   剩余 %d 天日均需 ¥%s' % (fm(MY_GAP, 2), MY_REMAIN, fm(MY_NEED, 2)))
    print('当前日均    ¥%s   → 需提高 %s' % (fm(MY_CUR_DAY), sgn((MY_NEED / MY_CUR_DAY - 1) * 100, 1) if MY_CUR_DAY else '—'))
print('外推月末    ¥%s   我的任务完成度 %s' % (fm(FORECAST), pct(FORECAST_RATE, 1)))
