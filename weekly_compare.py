# -*- coding: utf-8 -*-
"""
济南区域 · 周经营周报（环比）生成器 —— 可复用
用法: python weekly_compare.py [--pair KEY]

数据源: data/weekly.json（顶层=默认周；pairs 内含最近 8 周）
产出:   ../济南第NN周经营周报.html

口径:
  本周   = weekly.json 默认对的本期（周一~周日 完整周）
  上周   = 其前一周
  门店   = 31 家（两周期均在营，同店可比）
  品类   = 占比 + pp 变化 + 占比比值（不受店数影响）
  单品   = 实收 Top50 + 贡献率（单品实收 ÷ 该期全品实收）
  充值   = 到账金额正常环比
  涨跌色 = 涨红 / 跌绿（中国惯例）；达标色 = 红黄绿（红=不达标）
"""
import sys, json, argparse, datetime as dt
from pathlib import Path
from l3_weekly import load_l3, render_l3

HERE = Path(__file__).resolve().parent
DATA = HERE / 'data'

# ── 8-9 月新开门店（仍在爬坡期，单独观察）──
NEW_AUG = {'济南市南全福店': '南全福 8/01', '济南狮子张店': '狮子张 8/07',
           '济南伟东新都店': '伟东新都 8/21', '济南锦绣泉城店': '锦绣泉城 8/28'}
NEW_SEP = {'济南袁柳小区店': '袁柳小区 9/11', '济南泰悦赫府店': '泰悦赫府 9/18',
           '济南阳光佳园店': '阳光佳园 9/18'}
NEW_ALL = dict(list(NEW_AUG.items()) + list(NEW_SEP.items()))

# ══════════════════════════════════════════════════════════════════════
# 周报总目标口径（2026-11-17 用户指定）
#   L 个人负责的月度总目标 = ¥5,064,240.00
#   周度总目标 = 5,064,240 ÷ 当月天数 × 7   （11 月 30 天 → ¥1,181,656.00）
#   ⚠️ 分区目标保持原样（仍按门店任务表拆分）→ 分区合计 ≠ 周度总目标，属设计使然
# 换月只需改这一个常量
# ══════════════════════════════════════════════════════════════════════
MONTH_TARGET = 5064240.00


# ══════════════════════════════════════════════════════════════════════
# ⚡ 逐日客单价异常（单店单日大单）检测 · 2026-11-17 新增
#
# 为什么不能用周度口径：单日大单只占 7 天中的 1 天，周度客单价被稀释。
#   实测 11/10 狮子张单日客单 ¥71.34（该店中位 ¥12.89）= 5.5 倍，
#   但整周客单只有 1.41 倍、周环比 +45.02%（未达 +50%）
#   → 原有周度判据（环比≥50% 且 客单≥1.8倍）两个条件全部漏检。
#
# 判据：单日客单价 ≥ 该店自身「上周+本周全部日」客单价中位数的 2.0 倍
#       且 当日实收 ≥ ¥2,000
# 虚增额 = 当日实收 − 中位客单 × 当日订单
# ══════════════════════════════════════════════════════════════════════
def _load_daily_store(prev_s, cur_e):
    """读客单 CSV → {(门店名,'YYYY-MM-DD'): (实收, 订单)}，覆盖上周+本周"""
    import csv as _csv
    out = {}
    for ym in sorted({prev_s.strftime('%Y-%m'), cur_e.strftime('%Y-%m')}):
        fp = Path('D:/zkn/济南/数据') / f'{ym}_客单分析报表.csv'
        if not fp.exists():
            continue
        raw = None
        for enc in ('gbk', 'utf-8-sig', 'utf-8'):
            try:
                with open(fp, encoding=enc) as f:
                    raw = list(_csv.reader(f))
                break
            except UnicodeDecodeError:
                continue
        if not raw:
            continue
        hi = 0
        for i, r in enumerate(raw[:4]):
            if r and r[0] == '时间':
                hi = i
                break
        hdr = raw[hi]
        for r in raw[hi + 1:]:
            if len(r) < 10 or not r[0]:
                continue
            d = dict(zip(hdr, r))
            try:
                y, mo, dd = [int(x) for x in d['时间'].replace('/', '-').split('-')]
                k = '%04d-%02d-%02d' % (y, mo, dd)
                out[(d['门店名称'], k)] = (float(d['实收金额']), float(d['订单数'] or 0))
            except Exception:
                continue
    return out


def _detect_daily_bulk(cur_s, min_amt=2000.0, mult=2.0):
    """返回命中列表，每条含 w 字段：cur=本周 / prev=上周 / next=本周之后"""
    import statistics as _st
    prev_s = cur_s - dt.timedelta(days=7)
    prev_e = cur_s - dt.timedelta(days=1)
    cur_e = cur_s + dt.timedelta(days=6)

    data = _load_daily_store(prev_s, cur_e)
    if not data:
        return []

    # 每店客单价中位数（用上周+本周全部日，抗单点污染）
    by_store = {}
    for (nm, ds), (amt, od) in data.items():
        if od <= 0 or not (prev_s.isoformat() <= ds <= cur_e.isoformat()):
            continue
        by_store.setdefault(nm, []).append(amt / od)
    med = {nm: _st.median(v) for nm, v in by_store.items() if len(v) >= 5}

    hits = []
    for (nm, ds), (amt, od) in data.items():
        m = med.get(nm)
        if not m or od <= 0 or amt < min_amt:
            continue
        ticket = amt / od
        if ticket < m * mult:
            continue
        if cur_s.isoformat() <= ds <= cur_e.isoformat():
            w = 'cur'
        elif prev_s.isoformat() <= ds <= prev_e.isoformat():
            w = 'prev'
        elif ds > cur_e.isoformat():
            w = 'next'
        else:
            continue
        hits.append(dict(name=short_nm(nm), date=ds, w=w, amt=amt, od=od,
                         ticket=ticket, med=m, ratio=ticket / m, excess=amt - m * od))
    hits.sort(key=lambda x: -x['excess'])
    return hits

WD = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']


def fm(x, dec=0):
    try:
        return f'{float(x):,.{dec}f}'
    except Exception:
        return '—'


def short_nm(nm):
    """门店显示简称：去「济南」前缀与「店」后缀；「济南市南全福店」→「南全福」（L 2026-11-30 指正）。"""
    s = str(nm).replace('济南', '', 1).replace('店', '', 1)
    if s.startswith('市'):
        s = s[1:]
    return s


def load(pair_key=None):
    w = json.load(open(DATA / 'weekly.json', encoding='utf-8'))
    key = pair_key or w.get('default_pair')
    if key not in (w.get('pairs') or {}):
        raise SystemExit(f'未找到周次 {key}；可选: {list((w.get("pairs") or {}).keys())[:8]}')
    p = dict(w['pairs'][key])
    p['_key'] = key
    p['_options'] = w.get('pair_options') or []
    return p


def pct(cur, prev, dec=2):
    """环比文字 + 涨跌色（涨红跌绿）"""
    if not prev:
        return '<span class="nc">新增</span>' if cur else '<span class="dim">—</span>'
    v = (cur / prev - 1) * 100
    cls = 'up' if v >= 0 else 'down'
    return f'<span class="{cls}">{v:+.{dec}f}%</span>'


def rate_cls(r):
    """达标状态色：>=100 绿 / >=90 黄 / <90 红"""
    return 'good' if r >= 100 else ('warn' if r >= 90 else 'bad')


def build(p):
    S = p['stores']
    TOT = S
    cur, prev = p['total_sales'], p['last_period_sales']
    chg = (cur / prev - 1) * 100 if prev else 0
    # 门店口径合计（用于分区表合计之外的地方、达标门店判定）
    tgt_store = sum(s.get('target', 0) or 0 for s in TOT)
    sprint_store = sum(s.get('sprint', 0) or 0 for s in TOT)
    cust = sum(s.get('customers', 0) or 0 for s in TOT)
    last_cust = sum(s.get('last_orders', 0) or 0 for s in TOT)
    avg = p.get('avg_bill', 0) or 0
    last_avg = p.get('last_period_avg_bill', 0) or 0

    # ── 周次 / 周期 ──
    ws = p.get('week_start')
    CUR_S = dt.date.fromisoformat(ws) if ws else dt.date(2026, 10, 5)
    CUR_E = CUR_S + dt.timedelta(days=6)
    PRV_S, PRV_E = CUR_S - dt.timedelta(days=7), CUR_S - dt.timedelta(days=1)
    WN = CUR_S.isocalendar()[1]

    # ═══════ 总目标按「个人负责口径」· 2026-11-17 用户要求 ═══════
    # L 个人负责的月度总目标 = ¥5,064,240；周目标 = ÷当月天数 ×7（11 月 30 天 → ¥1,181,656）
    # 分区表目标**保持不变**（仍按门店任务表拆分，分区经理对门店任务负责）
    import calendar as _cal
    _dim = _cal.monthrange(CUR_S.year, CUR_S.month)[1]
    tgt = MONTH_TARGET / _dim * 7
    sprint = tgt * 1.03
    rate = cur / tgt * 100 if tgt else 0
    ach = sum(1 for s in TOT if (s.get('target') or 0) > 0 and s['sales'] >= (s.get('target') or 0) * 0.85)
    rated = sum(1 for s in TOT if (s.get('target') or 0) > 0)

    dv = p.get('daily_revenue') or {}
    dc, dp = dv.get('cur') or [], dv.get('prev') or []

    # ═══════ 速览 KPI ═══════
    kpi = f'''
<div class="kpi-row">
  <div class="kpi k-tot"><div class="k">① 本周实收 · {len(S)}家</div><div class="v">¥{fm(cur)}</div>
    <div class="n">上周 ¥{fm(prev)} · <b class="{'up' if chg>=0 else 'down'}">{chg:+.2f}%</b></div>
    <div class="n2">日均 <b>¥{fm(cur/7)}</b>（上周 ¥{fm(prev/7)}）</div></div>
  <div class="kpi k-old"><div class="k">② 任务完成率</div><div class="v {rate_cls(rate)}">{rate:.2f}%</div>
    <div class="n">周目标 ¥{fm(tgt)}（个人口径）</div>
    <div class="n2">缺口 <b>¥{fm(max(tgt-cur,0))}</b>{'　🟢 已超线' if cur>=tgt else ''}</div></div>
  <div class="kpi k-new"><div class="k">③ 客单价</div><div class="v">¥{avg:.2f}</div>
    <div class="n">上周 ¥{last_avg:.2f} · {pct(avg,last_avg)}</div>
    <div class="n2">订单 {fm(cust)} 单（上周 {fm(last_cust)}）</div></div>
  <div class="kpi k-acc"><div class="k">④ 达成门店</div><div class="v">{ach}<span class="sm">/{rated}</span></div>
    <div class="n">完成率 ≥85% 计入</div>
    <div class="n2">上周 <b>{p.get('last_period_achieved',0)}</b> 家</div></div>
</div>'''

    # ═══════ 一、周度总对比 ═══════
    t1 = f'''
<table>
  <thead><tr><th>指标</th><th class="num">本周 ({CUR_S.strftime('%m/%d')}–{CUR_E.strftime('%m/%d')})</th>
  <th class="num">上周 ({PRV_S.strftime('%m/%d')}–{PRV_E.strftime('%m/%d')})</th><th class="num">环比</th></tr></thead>
  <tbody>
    <tr><td><b>实收销售额</b></td><td class="num blue">¥{fm(cur)}</td><td class="num">¥{fm(prev)}</td><td class="num">{pct(cur,prev)}</td></tr>
    <tr><td>周目标（个人口径）</td><td class="num">¥{fm(tgt)}</td><td class="num dim">—</td><td class="num dim">—</td></tr>
    <tr><td>冲刺目标（×1.03）</td><td class="num">¥{fm(sprint)}</td><td class="num dim">—</td><td class="num dim">—</td></tr>
    <tr><td>任务完成率</td><td class="num {rate_cls(rate)}"><b>{rate:.2f}%</b></td><td class="num dim">—</td><td class="num dim">—</td></tr>
    <tr><td>日均实收</td><td class="num">¥{fm(cur/7)}</td><td class="num">¥{fm(prev/7)}</td><td class="num">{pct(cur/7,prev/7)}</td></tr>
    <tr><td>客单价</td><td class="num">¥{avg:.2f}</td><td class="num">¥{last_avg:.2f}</td><td class="num">{pct(avg,last_avg)}</td></tr>
    <tr><td>订单数</td><td class="num">{fm(cust)}</td><td class="num">{fm(last_cust) if last_cust else '—'}</td><td class="num">{pct(cust,last_cust) if last_cust else '<span class="dim">—</span>'}</td></tr>
    <tr><td>充值到账</td><td class="num">¥{fm((p.get('recharge') or {}).get('current'))}</td><td class="num">¥{fm((p.get('recharge') or {}).get('last'))}</td><td class="num">{pct((p.get('recharge') or {}).get('current',0),(p.get('recharge') or {}).get('last',0))}</td></tr>
  </tbody>
</table>'''

    mx = max(list(dc) + list(dp) + [1])
    day_rows = ''
    for i in range(7):
        d1, d2 = CUR_S + dt.timedelta(days=i), PRV_S + dt.timedelta(days=i)
        a = dc[i] if i < len(dc) else 0
        b = dp[i] if i < len(dp) else 0
        wk = ' class="wk"' if d1.weekday() >= 5 else ''
        day_rows += (f'<tr{wk}><td><b>{d1.strftime("%m/%d")}</b></td><td>{WD[d1.weekday()]}</td>'
                     f'<td class="num blue">¥{fm(a)}</td><td class="num">¥{fm(b)}</td><td class="num">{pct(a,b,1)}</td>'
                     f'<td class="bar-cell"><div class="mb"><div class="mf" style="width:{a/mx*100:.1f}%"></div></div></td></tr>')
    day_rows += (f'<tr class="sum"><td colspan="2">合计</td><td class="num">¥{fm(sum(dc))}</td>'
                 f'<td class="num">¥{fm(sum(dp))}</td><td class="num">{pct(sum(dc),sum(dp))}</td><td></td></tr>')

    # ═══════ 二、分区域 ═══════
    ar = ''
    for a in p.get('areas') or []:
        y, t2 = a['sales'], a.get('last_sales') or 0
        r = y / a['target'] * 100 if a.get('target') else 0
        ar += (f'<tr><td><b>{a["name"]}</b> <span class="dim">{a.get("manager") or ""}</span></td>'
               f'<td class="num">{a.get("active_stores") or a.get("stores")}</td>'
               f'<td class="num blue">¥{fm(y)}</td><td class="num">¥{fm(a.get("target"))}</td>'
               f'<td class="num {rate_cls(r)}"><b>{r:.2f}%</b></td>'
               f'<td class="num">¥{fm(t2)}</td><td class="num">{pct(y,t2)}</td>'
               f'<td class="num">¥{fm(y/7)}</td></tr>')
    ar += (f'<tr class="sum"><td><b>合计</b></td><td class="num">{len(S)}</td><td class="num">¥{fm(cur)}</td>'
           f'<td class="num">¥{fm(tgt)}</td><td class="num {rate_cls(rate)}"><b>{rate:.2f}%</b></td>'
           f'<td class="num">¥{fm(prev)}</td><td class="num">{pct(cur,prev)}</td><td class="num">¥{fm(cur/7)}</td></tr>')

    # ═══════ 三、门店环比排名 ═══════
    ranked = [s for s in S if (s.get('last_sales') or 0) > 0]
    ranked.sort(key=lambda s: s['sales'] / s['last_sales'] - 1, reverse=True)
    top, bot = ranked[:8], ranked[-8:][::-1]

    def srow(s, i):
        g = (s['sales'] / s['last_sales'] - 1) * 100
        r = s['sales'] / s['target'] * 100 if s.get('target') else 0
        return (f'<tr><td class="rk">{i}</td><td><b>{short_nm(s["name"])}</b></td>'
                f'<td class="dim">{s.get("area") or ""}</td>'
                f'<td class="num blue">¥{fm(s["sales"])}</td><td class="num dim">¥{fm(s["last_sales"])}</td>'
                f'<td class="num"><span class="{"up" if g>=0 else "down"}">{g:+.1f}%</span></td>'
                f'<td class="num">{fm(s["sales"]-s["last_sales"])}</td>'
                f'<td class="num {rate_cls(r)}">{r:.1f}%</td>'
                f'<td class="num">¥{s.get("avg_bill",0):.2f}</td></tr>')

    top_rows = ''.join(srow(s, i + 1) for i, s in enumerate(top))
    bot_rows = ''.join(srow(s, i + 1) for i, s in enumerate(bot))
    up_n = sum(1 for s in ranked if s['sales'] > s['last_sales'])
    down_n = len(ranked) - up_n

    # ═══════ 四、8-9 月新店 ═══════
    nrows = ''
    ncur = nprev = 0
    for nm, tag in NEW_ALL.items():
        s = next((x for x in S if x['name'] == nm), None)
        if not s:
            continue
        ncur += s['sales']; nprev += (s.get('last_sales') or 0)
        r = s['sales'] / s['target'] * 100 if s.get('target') else 0
        nrows += (f'<tr><td><b>{short_nm(nm)}</b></td>'
                  f'<td class="dim">{tag}</td><td class="dim">{s.get("area") or ""}</td>'
                  f'<td class="num blue">¥{fm(s["sales"])}</td><td class="num dim">¥{fm(s.get("last_sales"))}</td>'
                  f'<td class="num">{pct(s["sales"], s.get("last_sales"), 1)}</td>'
                  f'<td class="num {rate_cls(r)}">{r:.1f}%</td>'
                  f'<td class="num">¥{s.get("avg_bill",0):.2f}</td></tr>')
    nrows += (f'<tr class="sum"><td colspan="3"><b>{len(NEW_ALL)} 家合计</b></td><td class="num">¥{fm(ncur)}</td>'
              f'<td class="num">¥{fm(nprev)}</td><td class="num">{pct(ncur,nprev,1)}</td>'
              f'<td class="num dim">—</td><td class="num">—</td></tr>')
    old = [s for s in S if s['name'] not in NEW_ALL]
    ocur = sum(s['sales'] for s in old)
    oprev = sum((s.get('last_sales') or 0) for s in old)

    # ═══════ 五、品类 ═══════
    cats = p.get('category_breakdown') or []
    cr = ''
    tcc = tcp = 0
    for i, c in enumerate(cats):
        y, o = c['sales'], c.get('last_sales', 0) or 0
        tcc += y; tcp += o
        sd = c.get('share_diff', 0) or 0
        sr = c.get('share_ratio')
        sd_cls = 'up' if sd > 0.05 else ('down' if sd < -0.05 else 'dim')
        sd_txt = f'{sd:+.2f}pp' if abs(sd) >= 0.005 else '—'
        cr += (f'<tr{" class=\"hl\"" if i < 3 else ""}><td><b>{c["name"]}</b></td>'
               f'<td class="num blue">¥{fm(y)}</td><td class="num dim">¥{fm(o)}</td>'
               f'<td class="num">{pct(y,o,1)}</td>'
               f'<td class="num">{c.get("share",0):.2f}%</td>'
               f'<td class="num dim">{c.get("last_share",0):.2f}%</td>'
               f'<td class="num {sd_cls}">{sd_txt}</td>'
               f'<td class="num">{("&times;%.3f" % sr) if sr else "—"}</td></tr>')
    tcc_share = tcc / cur * 100 if cur else 0
    cat_note = ''
    if tcc_share < 95:
        cat_note = (f'<div class="calib warnbox">⚠️ <b>品类数据仅覆盖 10/1–10/7</b>'
                    f'（合计 ¥{fm(tcc)}，占本周实收 {tcc_share:.0f}%）；'
                    f'「类别销售分析」CSV 需重新导出至 10/11，否则品类环比失真。</div>')

    # ═══════ 六、单品（Top50 · 贡献率口径与销售看板一致）═══════
    # 贡献率 = 单品实收 ÷ 该期「商品销售明细」全品实收（分母自洽：全品贡献率合计 = 100%）
    pt = (p.get('product_top50') or [])[:50]
    pr = ''
    pc = sum(x['cur_receipt'] for x in pt)
    pp = sum(x.get('prev_receipt', 0) or 0 for x in pt)
    ptc_sum = sum(x.get('cur_contrib', 0) or 0 for x in pt)
    ptp_sum = sum(x.get('prev_contrib', 0) or 0 for x in pt)
    cmax = max([x.get('cur_contrib', 0) or 0 for x in pt] + [0.001])
    for x in pt:
        y, o = x['cur_receipt'], x.get('prev_receipt', 0) or 0
        ri = x['rank']
        rh = ['🥇', '🥈', '🥉'][ri - 1] if ri <= 3 else str(ri)
        cd = x.get('contrib_diff', 0) or 0
        cc = x.get('cur_contrib', 0) or 0
        barw = cc / cmax * 100
        pr += (f'<tr><td class="rk {"top3" if ri<=3 else ""}">{rh}</td>'
               f'<td class="pname" title="SKU {x.get("sku","")}">{x["name"]}</td>'
               f'<td class="num blue">¥{fm(y)}</td><td class="num dim">¥{fm(o)}</td>'
               f'<td class="num">{pct(y,o,1)}</td>'
               f'<td class="num">{x.get("cur_qty",0):,}</td><td class="num dim">{x.get("prev_qty",0):,}</td>'
               f'<td class="num"><div class="cwrap"><span class="cval">{cc:.2f}%</span>'
               f'<span class="cbar"><i style="width:{barw:.1f}%"></i></span></div></td>'
               f'<td class="num dim">{x.get("prev_contrib",0):.2f}%</td>'
               f'<td class="num {"up" if cd>=0 else "down"}">{cd:+.2f}pp</td></tr>')
    pr += (f'<tr class="sum"><td colspan="7"><b>Top50 合计</b>'
           f'<span class="dim" style="font-weight:400">（贡献率分母 = 期内全品实收；全品合计 100%）</span></td>'
           f'<td class="num"><b>{ptc_sum:.2f}%</b></td><td class="num"><b>{ptp_sum:.2f}%</b></td>'
           f'<td class="num"><b>{ptc_sum - ptp_sum:+.2f}pp</b></td></tr>')

    # ═══════ 七、充值单店 ═══════
    rd = [x for x in (p.get('recharge_detail') or []) if (x.get('received') or 0) or (x.get('last_received') or 0)]
    rd.sort(key=lambda x: (x.get('received') or 0) - (x.get('last_received') or 0), reverse=True)
    rc = sum(x.get('received') or 0 for x in rd)
    rp = sum(x.get('last_received') or 0 for x in rd)

    def rrow(x, i):
        y, o = x.get('received') or 0, x.get('last_received') or 0
        g = (y / o - 1) * 100 if o else 0
        return (f'<tr><td class="rk">{i}</td><td><b>{short_nm(x["store"])}</b></td>'
                f'<td class="dim">{x.get("area") or ""}</td>'
                f'<td class="num blue">¥{fm(y)}</td><td class="num dim">¥{fm(o)}</td>'
                f'<td class="num"><span class="{"up" if g>=0 else "down"}">{g:+.1f}%</span></td>'
                f'<td class="num">{fm(y-o)}</td></tr>')

    rtop = ''.join(rrow(x, i + 1) for i, x in enumerate(rd[:8]))
    rbot = ''.join(rrow(x, i + 1) for i, x in enumerate(rd[-8:][::-1]))

    # ═══════ 结论 ═══════
    best = ranked[0]; worst = ranked[-1]
    cbest = max((c for c in cats if c.get('last_sales')), key=lambda c: c['sales'] / c['last_sales'] - 1, default=None)
    cworst = min((c for c in cats if c.get('last_sales')), key=lambda c: c['sales'] / c['last_sales'] - 1, default=None)
    judged = '已超任务线 🟢' if cur >= tgt else f'距任务线还差 ¥{fm(tgt-cur)} 🔴'
    tail3 = ' · '.join(f'{short_nm(s["name"])} {s["sales"]/s["target"]*100:.0f}%'
                       for s in sorted([x for x in S if (x.get('target') or 0) > 0],
                                       key=lambda s: s['sales'] / s['target'])[:3])
    head3 = ' · '.join(f'{short_nm(s["name"])} {s["sales"]/s["target"]*100:.0f}%'
                       for s in sorted([x for x in S if (x.get('target') or 0) > 0],
                                       key=lambda s: s['sales'] / s['target'], reverse=True)[:3])
    concl = ''
    _bhits_all = _detect_daily_bulk(CUR_S)
    _bdict = {(h['name'], h['date']): h for h in _bhits_all}
    _bnames = {h['name'] for h in _bhits_all if h['w'] == 'cur'}

    if cbest and cworst:
        _pool = [c for c in cats if (c.get("last_sales") or 0)]
        _upn = sum(1 for c in _pool if c["sales"] > c["last_sales"])
        concl += f'<li><b>品类</b>：{len(_pool)} 类中环比上涨 <b>{_upn} 类</b>；' \
                 f'涨幅最大 <b>{cbest["name"]}</b>（{(cbest["sales"]/cbest["last_sales"]-1)*100:+.1f}%）、' \
                 f'跌幅最大 <b>{cworst["name"]}</b>（{(cworst["sales"]/cworst["last_sales"]-1)*100:+.1f}%）。</li>'
    _bname = short_nm(best["name"])
    _bcaveat = ''
    if _bname.replace('店', '') and any(_bname.startswith(n.replace('店', '')) or n.startswith(_bname.replace('店', ''))
                                        for n in _bnames):
        _b = [h for h in _bhits_all if h['w'] == 'cur' and
              (h['name'].startswith(_bname.replace('店', '')) or _bname.replace('店', '').startswith(h['name'].replace('店', '')))]
        if _b:
            _bx = _b[0]
            _bcaveat = (f'<br><span style="color:#fca5a5">⚠️ 但要注意：{_bx["name"]} {_bx["date"][5:].replace("-","/")} 单日客单 '
                        f'¥{_bx["ticket"]:.2f}（中位 ¥{_bx["med"]:.2f}，{_bx["ratio"]:.1f} 倍）、虚增 ¥{fm(_bx["excess"])}，'
                        f'剔除这笔后该店实际环比为 '
                        f'{(best["sales"]-_bx["excess"])/best["last_sales"]*100-100:+.1f}%</span>')
    concl += (f'<li><b>门店</b>：{up_n} 家上涨 / {down_n} 家下滑；'
              f'涨幅第一 <b>{_bname}</b>（{(best["sales"]/best["last_sales"]-1)*100:+.1f}%），'
              f'跌幅最大 <b>{short_nm(worst["name"])}</b>（{(worst["sales"]/worst["last_sales"]-1)*100:+.1f}%）。'
              f'{_bcaveat}</li>')
    concl += (f'<li><b>充值到账</b>：¥{fm(rc)}，环比 {pct(rc,rp)}。</li>')
    concl += (f'<li><b>8-9 月新店</b>：{len(NEW_ALL)} 家本周 ¥{fm(ncur)}（占大盘 {ncur/cur*100:.1f}%），'
              f'环比 {pct(ncur,nprev,1)}；28→{len(old)} 家存量店 ¥{fm(ocur)}，环比 {pct(ocur,oprev,1)}。</li>')

    # ═══════ ⚡ 一次性大单 / 异常波动检测（纯数据驱动，不读 CSV）═══════
    # 判据：本周环比 ≥ +50% 且 客单价 ≥ 上周的 1.8 倍 → 疑似单次大宗/团购
    bulk = []
    for x in S:
        o, y = x.get('last_sales') or 0, x.get('sales') or 0
        ab, lab = x.get('avg_bill') or 0, x.get('last_avg_bill') or 0
        if o <= 0 or y <= 0 or lab <= 0:
            continue
        g = y / o - 1
        if g >= 0.5 and ab / lab >= 1.8:
            bulk.append(dict(name=short_nm(x['name']), area=x.get('area') or '',
                             cur=y, prev=o, delta=y - o, ab=ab, lab=lab,
                             ratio=ab / lab, g=g))
    bulk.sort(key=lambda b: -b['delta'])
    bulk_html, avgl = '', ''
    if avg and last_avg:
        adj = (avg / last_avg - 1) * 100
        occ = (cust / last_cust - 1) * 100 if last_cust else 0
        if adj >= 0:
            avgl = (f'¥{avg:.2f}，较上周 ¥{last_avg:.2f} <b>{adj:+.2f}%</b>；'
                    f'同期订单 {fm(cust)} 单（{occ:+.2f}%）——'
                    f'<b>「单量降、客单升」</b>，需确认是高单价品类拉动，还是客流流失后靠大单撑量。')
        else:
            avgl = (f'¥{avg:.2f}，较上周 ¥{last_avg:.2f} <b>{adj:+.2f}%</b>；'
                    f'同期订单 {fm(cust)} 单（{occ:+.2f}%）——低客单占比上升，'
                    f'需排查高单价品类（酒水/乳品）动销。')
    if bulk:
        brows = ''.join(
            f'<tr><td><b>{b["name"]}</b></td><td class="dim">{b["area"]}</td>'
            f'<td class="num blue">¥{fm(b["cur"])}</td><td class="num dim">¥{fm(b["prev"])}</td>'
            f'<td class="num up">{b["g"]*100:+.1f}%</td>'
            f'<td class="num">¥{b["ab"]:.2f}</td><td class="num dim">¥{b["lab"]:.2f}</td>'
            f'<td class="num up">{b["ratio"]:.2f}×</td></tr>' for b in bulk)
        bd = sum(b['delta'] for b in bulk)
        ex = cur - bd
        ex_chg = (ex / prev - 1) * 100 if prev else 0
        if cur > prev:
            share = f'，占大盘环比增量（¥{fm(cur - prev)}）的 <b>{bd / (cur - prev) * 100:.1f}%</b>'
        else:
            share = '——大盘本身已环比下滑，这笔增量<b>掩盖了更深的跌幅</b>'
        bulk_html = (
            '<div class="box bad"><h3>⚡ 一次性大单 / 异常波动提示</h3>'
            '<div class="calib">判据：本周环比 ≥ +50% <b>且</b> 客单价 ≥ 上周的 1.8 倍 → '
            '疑似单次大宗 / 团购，不可持续</div>'
            '<table><thead><tr><th>门店</th><th>区</th><th class="num">本周</th>'
            '<th class="num">上周</th><th class="num">环比</th><th class="num">本周客单</th>'
            '<th class="num">上周客单</th><th class="num">倍数</th></tr></thead>'
            f'<tbody>{brows}</tbody></table>'
            f'<p style="margin-top:10px">上述门店合计增量 <b>¥{fm(bd)}</b>{share}。<br>'
            f'剔除这部分一次性增量后，大盘约 <b>¥{fm(ex)}</b>，环比 <b>{ex_chg:+.2f}%</b>'
            f'（报表口径 {chg:+.2f}%）——'
            + ('<b>真实经营下滑幅度大于报表口径</b>，汇报时务必说明。' if ex_chg < chg else
               '剔除后好于报表口径，属正向结构。')
            + '</p></div>')

    # ═══════ 🔻 反向：上期一次性大单 → 本周「假跌」检测（2026-10-26 新增）═══════
    # 判据：本周环比 ≤ -30% 且 上周客单价 ≥ 本周的 1.8 倍（与 bulk 方向相反）
    # 场景：上周有大宗/团购抬高了基数，本周回归常态 → 报表显示暴跌，实为基数效应
    pb = []
    for x in S:
        o, y = x.get('last_sales') or 0, x.get('sales') or 0
        ab, lab = x.get('avg_bill') or 0, x.get('last_avg_bill') or 0
        ln = x.get('last_orders') or 0
        if o <= 0 or y <= 0 or ab <= 0 or ln <= 0:
            continue
        g = y / o - 1
        if g <= -0.3 and lab / ab >= 1.8:
            # 上周「正常水平」= 上周订单 × 本周客单价（用本期客单作常态基准）
            norm = ln * ab
            pb.append(dict(name=short_nm(x['name']), area=x.get('area') or '',
                           cur=y, prev=o, delta=y - o, ab=ab, lab=lab,
                           ratio=lab / ab, g=g, norm=norm, infl=o - norm,
                           adj_chg=(y / norm - 1) if norm > 0 else 0))
    pb.sort(key=lambda b: -b['infl'])
    prevbulk_html = ''
    if pb:
        grows = ''.join(
            f'<tr><td><b>{b["name"]}</b></td><td class="dim">{b["area"]}</td>'
            f'<td class="num blue">¥{fm(b["cur"])}</td><td class="num dim">¥{fm(b["prev"])}</td>'
            f'<td class="num down">{b["g"]*100:+.1f}%</td>'
            f'<td class="num">¥{b["ab"]:.2f}</td><td class="num dim">¥{b["lab"]:.2f}</td>'
            f'<td class="num down">{b["ratio"]:.2f}×</td>'
            f'<td class="num">¥{fm(b["infl"])}</td>'
            f'<td class="num {"up" if b["adj_chg"]>0 else "down"}">{b["adj_chg"]*100:+.1f}%</td></tr>'
            for b in pb)
        tinfl = sum(b['infl'] for b in pb)
        # 上期基数还原后的大盘环比
        prev_adj = prev - tinfl
        adj_chg = (cur / prev_adj - 1) * 100 if prev_adj > 0 else 0
        prevbulk_html = (
            '<div class="box warn"><h3>🔻 上期一次性大单 → 本周跌幅被放大</h3>'
            '<div class="calib">判据：本周环比 ≤ −30% <b>且</b> 上周客单价 ≥ 本周的 1.8 倍 → '
            '上周疑似有大宗/团购，本周回归常态，跌幅含基数效应</div>'
            '<table><thead><tr><th>门店</th><th>区</th><th class="num">本周</th>'
            '<th class="num">上周</th><th class="num">报表环比</th><th class="num">本周客单</th>'
            '<th class="num">上周客单</th><th class="num">倍数</th>'
            '<th class="num">上周虚增</th><th class="num">还原后环比</th></tr></thead>'
            f'<tbody>{grows}</tbody></table>'
            f'<p style="margin-top:10px">上述门店上周合计虚增约 <b>¥{fm(tinfl)}</b>'
            f'（= 上周实收 − 上周订单×本周客单价）。<br>'
            f'把上期基数还原后，大盘为 <b>¥{fm(prev_adj)}</b>，环比 <b>{adj_chg:+.2f}%</b>'
            f'（报表口径 {chg:+.2f}%）——'
            + ('<b>剔除基数效应后大盘实际是正增长，报表跌幅被大单基数放大</b>，'
               '汇报时应两个口径并列，避免被误读为经营恶化。' if adj_chg > 0 else
               '剔除后仍为负，属真实下滑。')
            + '</p></div>')

    # ═══════ ⚡ 逐日客单价异常（单日大单）区块渲染 ═══════
    # 检测逻辑见模块级 _detect_daily_bulk()；此处只负责渲染。
    DAYBULK = ''
    _cur_hits = [h for h in _bhits_all if h['w'] == 'cur']
    _prv_hits = [h for h in _bhits_all if h['w'] == 'prev']
    _fut_hits = [h for h in _bhits_all if h['w'] == 'next']
    cur_ex = sum(h['excess'] for h in _cur_hits)
    prv_ex = sum(h['excess'] for h in _prv_hits)
    fut_ex = sum(h['excess'] for h in _fut_hits)

    if _cur_hits or _prv_hits:
        _show = _cur_hits + _prv_hits
        drows = ''.join(
            '<tr><td><b>{}</b></td><td class="num">{}</td><td class="num dim">{}</td>'
            '<td class="num blue">{}</td><td class="num">{} 单</td>'
            '<td class="num">{:.2f}</td><td class="num dim">{:.2f}</td>'
            '<td class="num down">{:.2f}×</td><td class="num">{}</td></tr>'.format(
                h['name'], h['date'][5:].replace('-', '/'),
                '本周' if h['w'] == 'cur' else '上周',
                '¥' + fm(h['amt']), fm(h['od']), h['ticket'], h['med'],
                h['ratio'], '¥' + fm(h['excess'])) for h in _show[:10])

        cur_adj = cur - cur_ex
        prv_adj = prev - prv_ex
        chg_adj = (cur_adj / prv_adj - 1) * 100 if prv_adj else 0
        DAYBULK = (
            '<div class="box bad"><h3>⚡ 单日大单检测（逐日客单价口径）</h3>'
            '<div class="calib">判据：单日客单价 ≥ 该店自身<b>中位客单价 2.0 倍</b> 且 当日实收 ≥ ¥2,000。'
            '虚增额 = 当日实收 − 中位客单 × 当日订单。<br>'
            '<b>为什么必须按天查：</b>单日大单只占 7 天中的 1 天，周度客单价会被稀释，'
            '<b>周度判据（环比≥50% 且 客单≥1.8 倍）经常两个条件双双漏检</b>，'
            '只有按天排查才能暴露。</div>'
            '<table><thead><tr><th>门店</th><th class="num">日期</th><th class="num">所属周</th>'
            '<th class="num">当日实收</th><th class="num">当日订单</th><th class="num">当日客单</th>'
            '<th class="num">中位客单</th><th class="num">倍数</th><th class="num">虚增</th>'
            '</tr></thead><tbody>' + drows + '</tbody></table>'
            '<p style="margin-top:10px">本周单日大单虚增合计 <b>¥' + fm(cur_ex) + '</b>；'
            '上周 <b>¥' + fm(prv_ex) + '</b>。<br>'
            '双口径并列 —— 报表口径 <b class="blue">¥' + fm(cur) + '</b>（' + '%+.2f' % chg + '%）；'
            '剔除单日大单后 <b>¥' + fm(cur_adj) + '</b>（<b class="' +
            ('up' if chg_adj > 0 else 'down') + '">' + '%+.2f' % chg_adj + '%</b>）。<br>'
            '<b>汇报建议：</b>用剔大口径讲真实经营、用报表口径讲账面完成度，两者并列。'
            '否则一旦被追问「这笔大单是什么」，整份周报的可信度会被连带质疑。</p>'
            + ('<p style="margin-top:8px">⚠️ <b>后续预警：</b>本期之后的数据里也出现单日大单 '
               + '、'.join('%s %s（虚增 ¥%s）' % (h['name'], h['date'][5:].replace('-', '/'),
                                                fm(h['excess'])) for h in _fut_hits[:4])
               + '，合计虚增 <b>¥' + fm(fut_ex) + '</b> —— 若落在下一期区间内，会直接抬高其报表口径，'
               '下期周报务必先按本口径还原再下结论。</p>' if _fut_hits else '')
            + '</div>')

    # ═══════ 五之二、三级类别拆解（插在「五、品类」之后）═══════
    _l3rows, _l3tot = load_l3(CUR_S)
    L3BLOCK = render_l3(_l3rows, _l3tot)

    # ═══════ 五之三、时段占比（11 月月度结构参考；时段表无日期列，周度不可切分）═══════
    def _hour_ref_block():
        try:
            mj = json.load(open(DATA / 'monthly.json', encoding='utf-8'))
            hr = mj.get('hourly_data') or {}
            hc, hp = hr.get('cur') or [], hr.get('prev') or []
            if not (hc and hp):
                return ''
            tc = sum(x['amount'] for x in hc)
            tp = sum(x['amount'] for x in hp)

            def band(rows, tot, lo, hi):
                s = sum(x['amount'] for x in rows if lo <= x['hour'] <= hi)
                return s / tot * 100 if tot else 0

            rows = []
            for lab, lo, hi in (('早间 06–11 时', 6, 11), ('午后 12–16 时', 12, 16),
                                ('晚高峰 17–20 时', 17, 20), ('凌晨 00–05 时', 0, 5)):
                bc, bp = band(hc, tc, lo, hi), band(hp, tp, lo, hi)
                d = bc - bp
                cls = 'up' if d > 0.005 else ('down' if d < -0.005 else 'dim')
                rows.append('<tr><td><b>%s</b></td><td class="num">%.2f%%</td>'
                            '<td class="num dim">%.2f%%</td><td class="num %s">%+.2fpp</td></tr>'
                            % (lab, bc, bp, cls, d))
            pk = sum(x['pct'] for x in hc if 17 <= x['hour'] <= 19)
            return ('<h3 style="font-size:14px;color:#a9c4dc;margin:22px 0 4px">时段占比 · 11 月月度结构参考'
                    '<span style="font-weight:normal;font-size:11.5px;color:#7d93ad">（时段表无日期列，周度不可切分）</span></h3>'
                    '<table><thead><tr><th>时段带</th><th class="num">11月占比</th><th class="num">10月同期占比</th>'
                    '<th class="num">占比差</th></tr></thead><tbody>'
                    + ''.join(rows) + '</tbody></table>'
                    '<div class="calib" style="margin-top:8px">17–19 时合计占比 <b>%.2f%%</b>，仍是绝对主场；'
                    '排面与人力按此结构配置，早间占比下滑对应客流修复优先级。</div>' % pk)
        except Exception:
            return ''

    HOURREF = _hour_ref_block()

    return dict(
        WN=WN, CUR_S=CUR_S, CUR_E=CUR_E, PRV_S=PRV_S, PRV_E=PRV_E,
        KPI=kpi, T1=t1, DAYROWS=day_rows, AROWS=ar,
        TOPROWS=top_rows, BOTROWS=bot_rows, NROWS=nrows, CATROWS=cr, CAT_NOTE=cat_note,
        PRODROWS=pr, RTOP=rtop, RBOT=rbot, CONCL=concl,
        CUR=cur, PREV=prev, CHG=chg, TGT=tgt, RATE=rate, AVG=avg, LASTAVG=last_avg,
        ACH=ach, RATED=rated, CUST=cust, LASTCUST=last_cust,
        UP_N=up_n, DOWN_N=down_n, NCUR=ncur, NPREV=nprev, N_OLD=len(old),
        OCUR=ocur, OPREV=oprev, RC=rc, RP=rp, PTC=pc, PTP=pp, NP=len(NEW_ALL),
        PTC_SUM=ptc_sum, PTP_SUM=ptp_sum,
        TAIL3=tail3, HEAD3=head3, JUDGED=judged, NRATED=len(S), NALL=len(S),
        BULK=bulk_html, PREVBULK=prevbulk_html, AVGLINE=avgl, DAYBULK=DAYBULK,
        DIM=_dim, TGT_GAP=(tgt_store - tgt), L3BLOCK=L3BLOCK, HOURREF=HOURREF,
    )


HTML = r'''<!DOCTYPE html>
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
.calib.warnbox{background:rgba(251,191,36,.08);border-color:rgba(251,191,36,.3);color:#fcd34d}
.calib.warnbox b{color:#fbbf24}
.kpi-row{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:16px}
.kpi{position:relative;border-radius:16px;padding:20px 22px;overflow:hidden;background:rgba(15,23,42,.62);backdrop-filter:blur(16px);
 border:1px solid rgba(148,163,184,.16);box-shadow:0 10px 30px rgba(0,0,0,.4);transition:transform .3s cubic-bezier(.16,1,.3,1),box-shadow .3s,border-color .3s}
.kpi:hover{transform:translateY(-4px);border-color:rgba(34,211,238,.42);box-shadow:0 18px 44px rgba(0,0,0,.55),0 0 24px rgba(34,211,238,.14)}
.kpi:before{content:"";position:absolute;left:0;right:0;top:0;height:3px}
.k-tot:before{background:linear-gradient(90deg,#22d3ee,#60a5fa)}
.k-old:before{background:linear-gradient(90deg,#34d399,#22d3ee)}
.k-new:before{background:linear-gradient(90deg,#a78bfa,#fb7185)}
.k-acc:before{background:linear-gradient(90deg,#fbbf24,#fb7185)}
.kpi .k{font-size:12.5px;color:#8fa3bb;letter-spacing:.3px}
.kpi .v{font-size:29px;font-weight:800;margin:7px 0 5px;letter-spacing:-.6px;font-variant-numeric:tabular-nums;color:#7dd3fc;text-shadow:0 0 22px rgba(34,211,238,.45)}
.kpi .v .sm{font-size:16px;color:#8fa3bb;font-weight:600}
.kpi .n{font-size:12.5px;color:#8fa3bb}
.kpi .n2{margin-top:5px;font-size:12.5px;color:#a8bad0}
.kpi .n2 b{color:#e2e8f0}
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
/* 涨红跌绿（中国惯例） */
.up{color:#fb7185;font-weight:700}
.down{color:#34d399;font-weight:700}
.nc{color:#c4b5fd;font-weight:700}
.bar-cell{width:170px}
.mb{height:9px;border-radius:6px;background:rgba(148,163,184,.13);overflow:hidden}
.mf{height:100%;border-radius:6px;background:linear-gradient(90deg,#22d3ee,#60a5fa)}
.prod-table td{font-size:12.5px;padding:7px 10px}
.rk{text-align:center;font-weight:700;color:#8fa3bb;width:44px}
.rk.top3{font-size:15px}
.pname{max-width:330px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.box{margin-top:16px;border-radius:14px;padding:18px 20px;font-size:13.5px;background:rgba(15,23,42,.55);border:1px solid rgba(148,163,184,.14)}
.box.warn{border-color:rgba(251,191,36,.34);background:rgba(251,191,36,.055)}
.box.ok{border-color:rgba(52,211,153,.32);background:rgba(52,211,153,.05)}
.box.bad{border-color:rgba(251,113,133,.38);background:rgba(251,113,133,.06)}
.box h3{font-size:14.5px;color:#7dd3fc;margin-bottom:9px}
.box.warn h3{color:#fbbf24}.box.ok h3{color:#34d399}.box.bad h3{color:#fb7185}
ul{padding-left:20px}li{margin-bottom:6px;color:#c3d1e3}li b{color:#e8f2ff}
.ft{margin-top:40px;text-align:center;font-size:12px;color:#4e5f75}
.g2{display:grid;grid-template-columns:1fr 1fr;gap:18px}
@media(max-width:900px){.g2{grid-template-columns:1fr}}
/* ── 章节容器 + 导出图片按钮 ── */
.sec{position:relative}
.sec-hd{display:flex;align-items:flex-end;justify-content:space-between;gap:14px}
.sec-hd h2{margin-bottom:14px}
.btn-shot{cursor:pointer;font:inherit;font-size:11.5px;font-weight:700;padding:5px 12px;border-radius:20px;
 background:rgba(34,211,238,.12);color:#67e8f9;border:1px solid rgba(34,211,238,.32);
 transition:background .25s,color .25s,border-color .25s,transform .2s;white-space:nowrap;margin-bottom:16px}
.btn-shot:hover{background:rgba(34,211,238,.28);color:#e0f7ff;border-color:rgba(34,211,238,.6);transform:translateY(-1px)}
.toolbar{display:flex;align-items:center;gap:14px;flex-wrap:wrap;margin:-8px 0 4px;padding:12px 16px;
 border-radius:12px;background:rgba(34,211,238,.06);border:1px solid rgba(34,211,238,.18)}
.toolbar .tb-hint{font-size:12px;color:#8fa3bb}
.btn-shot.primary{background:rgba(34,211,238,.2);border-color:rgba(34,211,238,.45);color:#a5f3fc;font-size:12.5px;padding:7px 16px;margin-bottom:0}
/* ── 单品贡献率微条 ── */
.cwrap{display:inline-flex;align-items:center;gap:7px;justify-content:flex-end;width:100%}
.cval{font-weight:700;color:#7dd3fc;font-variant-numeric:tabular-nums}
.cbar{display:inline-block;width:56px;height:5px;border-radius:3px;background:rgba(148,163,184,.16);overflow:hidden;flex:0 0 auto}
.cbar i{display:block;height:100%;border-radius:3px;background:linear-gradient(90deg,#22d3ee,#a78bfa)}
@media print{.btn-shot,.toolbar{display:none!important}}
</style></head><body><div class="wrap">

<div class="hd">
  <h1>济南区域 · 第@@WN@@周经营周报</h1>
  <div class="sub">本周 @@CUR@@（周一~周日） vs 上周 @@PRV@@ ｜ 周度环比 · 分区 · 门店排名 · 品类 · 时段占比 · 单品 · 充值</div>
  <div class="meta">
    <span>门店 <em>@@NRATED@@ 家</em></span>
    <span>本周实收 <em>¥@@CURAMT@@</em></span>
    <span>环比 <em>@@CHG@@%</em></span>
    <span>任务完成率 <em>@@RATE@@%</em></span>
    <span>客单价 <em>¥@@AVG@@</em></span>
  </div>
</div>

<div class="toolbar">
  <button class="btn-shot primary" onclick="shotAll()">📷 导出全部页（逐页 PNG）</button>
  <span class="tb-hint">也可点每节右上角「📷 导出图片」单独导出 · 输出 2× 高清 PNG</span>
</div>

<h2>速览 <span class="en">SUMMARY</span></h2>
@@KPI@@

<h2>一、周度总对比 <span class="tagx">全口径 @@NRATED@@家</span><span class="en">TOTAL</span></h2>
@@T1@@
<table><thead><tr><th>日期</th><th>星期</th><th class="num">本周实收</th><th class="num">上周同日</th><th class="num">环比</th><th></th></tr></thead>
<tbody>@@DAYROWS@@</tbody></table>

<h2>二、分区域对比 <span class="tagx">四区</span><span class="en">BY AREA</span></h2>
<div class="calib">⚠️ <b>两套口径并存，注意别横向相加：</b>「合计」行的周目标 = <b>区域个人负责口径</b>（月度 ¥@@MONTH_TGT@@ ÷ @@DIM@@ × 7）；四条分区行的周目标 = <b>门店任务口径</b>（按门店任务表拆分，分区经理各自对门店任务负责）。<b>两者相差 ¥@@TGT_GAP@@，属设计使然，不是算错。</b></div>
<table><thead><tr><th>区域</th><th class="num">门店</th><th class="num">本周实收</th><th class="num">周目标</th><th class="num">完成率</th><th class="num">上周实收</th><th class="num">环比</th><th class="num">日均</th></tr></thead>
<tbody>@@AROWS@@</tbody></table>

<h2>三、门店环比排名 <span class="tagx">@@UP_N@@ 涨 / @@DOWN_N@@ 跌</span><span class="en">STORE RANKING</span></h2>
<div class="g2">
<div><div class="calib">📈 <b>环比增长 TOP8</b></div>
<table><thead><tr><th class="num">#</th><th>门店</th><th>区</th><th class="num">本周</th><th class="num">上周</th><th class="num">环比</th><th class="num">增量</th><th class="num">达成</th><th class="num">客单</th></tr></thead>
<tbody>@@TOPROWS@@</tbody></table></div>
<div><div class="calib">📉 <b>环比下滑 BOTTOM8</b></div>
<table><thead><tr><th class="num">#</th><th>门店</th><th>区</th><th class="num">本周</th><th class="num">上周</th><th class="num">环比</th><th class="num">减量</th><th class="num">达成</th><th class="num">客单</th></tr></thead>
<tbody>@@BOTROWS@@</tbody></table></div>
</div>

<h2>四、8–9 月新店进展 <span class="tagx">@@NP@@ 家</span><span class="en">NEW STORES</span></h2>
<div class="calib">这批门店仍在爬坡期（开业 1–2 个月），单独观察；<b>存量 @@N_OLD@@ 家</b>：本周 ¥@@OCUR@@，环比 @@OCHG@@%（上周 ¥@@OPREV@@）。</div>
<table><thead><tr><th>门店</th><th>开业</th><th>区</th><th class="num">本周实收</th><th class="num">上周实收</th><th class="num">环比</th><th class="num">达成率</th><th class="num">客单价</th></tr></thead>
<tbody>@@NROWS@@</tbody></table>

<h2>五、品类销售对比 <span class="tagfull">全口径·可拆</span><span class="en">CATEGORY</span></h2>
@@CAT_NOTE@@
<div class="calib">口径：本周 vs 上周；<b>占比变化(pp)</b> 与 <b>占比比值</b>不受门店数影响，是跨期可比的核心指标。</div>
<table><thead><tr><th>品类</th><th class="num">本周实收</th><th class="num">上周实收</th><th class="num">环比</th><th class="num">本周占比</th><th class="num">上周占比</th><th class="num">占比变化</th><th class="num">占比比值</th></tr></thead>
<tbody>@@CATROWS@@</tbody></table>
@@L3BLOCK@@
@@HOURREF@@

<h2>六、单品销售 Top50 <span class="tagfull">贡献率 · 与销售看板同口径</span><span class="en">SKU TOP50</span></h2>
<div class="calib">环比按 <b>SKU 货号</b>跨期匹配。<b>贡献率 = 单品实收 ÷ 该期「商品销售明细」全品实收</b>（分母自洽 → 全品合计 100%），与销售看板「单品排名」完全同口径。<br>
本节 Top50 合计贡献率 <b>@@PTC_SUM@@%</b>（上周 @@PTP_SUM@@%，<b>@@PTC_CHG@@pp</b>）—— 即大盘有 <b>@@PTC_SUM@@%</b> 由 Top50 单品贡献，头部集中度看此行。</div>
<table class="prod-table"><thead><tr><th class="num">#</th><th>商品名称</th><th class="num">本周实收</th><th class="num">上周实收</th><th class="num">环比</th><th class="num">本周销量</th><th class="num">上周销量</th><th class="num">贡献率</th><th class="num">上周贡献</th><th class="num">贡献变化</th></tr></thead>
<tbody>@@PRODROWS@@</tbody></table>

<h2>七、充值到账 <span class="tagx">单店环比</span><span class="en">RECHARGE</span></h2>
<div class="calib">本周到账 <b>¥@@RC@@</b> vs 上周 <b>¥@@RP@@</b> · 环比 @@RCHG@@%</div>
<div class="g2">
<div><div class="calib">🟢 <b>环比增长 TOP8</b></div>
<table><thead><tr><th class="num">#</th><th>门店</th><th>区</th><th class="num">本周</th><th class="num">上周</th><th class="num">环比</th><th class="num">增量</th></tr></thead>
<tbody>@@RTOP@@</tbody></table></div>
<div><div class="calib">🔴 <b>环比下滑 BOTTOM8</b></div>
<table><thead><tr><th class="num">#</th><th>门店</th><th>区</th><th class="num">本周</th><th class="num">上周</th><th class="num">环比</th><th class="num">减量</th></tr></thead>
<tbody>@@RBOT@@</tbody></table></div>
</div>

<h2>八、结论与建议 <span class="en">CONCLUSION</span></h2>
<div class="box ok"><h3>✅ 核心结论</h3><ul>
<li><b>周度大盘</b>：本周 <b>¥@@CURAMT@@</b>（@@CUR@@），环比 @@CHG@@%，任务完成率 <b>@@RATE@@%</b>（周目标 ¥@@TGT@@）——@@JUDGED@@。</li>
<li><b>客单价</b>：¥@@AVG@@（上周 ¥@@LASTAVG@@，@@AVGCHG@@%）；订单 @@CUST@@ 单。</li>
@@CONCL@@
</ul></div>
@@BULK@@
@@DAYBULK@@
@@PREVBULK@@
<div class="box warn"><h3>🔍 下周关注</h3><ul>
<li><b>客单价走势</b>：@@AVGLINE@@</li>
<li><b>任务缺口</b>：本月累计完成率见仪表盘「日任务跟踪」，本周拉低后需在下旬补回。</li>
<li><b>尾部门店</b>：@@TAIL3@@。</li>
<li><b>头部保持</b>：@@HEAD3@@。</li>
</ul></div>

<div class="ft">数据来源：总部系统导出（截至 @@CUR_E@@）· 济南区域运营部 · 口径与仪表盘周报一致</div>
</div>

<script>
var REPORT_TAG = '济南第@@WN@@周经营周报';

/* 把每个 <h2> 到下一个 <h2> 之间的内容包成一个 section，并在右上角挂「导出图片」按钮 */
function buildSections() {
  var wrap = document.querySelector('.wrap');
  if (!wrap) return;
  var heads = [].slice.call(wrap.querySelectorAll(':scope > h2'));
  var tail = wrap.querySelector(':scope > .ft');
  heads.forEach(function (h, idx) {
    var next = heads[idx + 1] || tail;
    var sec = document.createElement('section');
    sec.className = 'sec';
    sec.id = 'sec' + (idx + 1);
    var title = (h.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 22);
    sec.setAttribute('data-name', ('0' + (idx + 1)).slice(-2) + '_' + title.replace(/[\\/:*?"<>|]/g, '').replace(/\s+/g, ''));
    var nodes = [], n = h;
    while (n && n !== next) { nodes.push(n); n = n.nextSibling; }
    wrap.insertBefore(sec, h);
    nodes.forEach(function (x) { sec.appendChild(x); });
    var hd = document.createElement('div'); hd.className = 'sec-hd';
    sec.insertBefore(hd, h); hd.appendChild(h);
    var b = document.createElement('button');
    b.className = 'btn-shot'; b.type = 'button'; b.textContent = '📷 导出图片';
    b.title = '把本节导出为 PNG';
    b.onclick = function () { shot(sec.id, sec.getAttribute('data-name')); };
    hd.appendChild(b);
  });
}

/* HTML → SVG(foreignObject) → Canvas → PNG，全部本地完成，不依赖任何外部库 */
function shot(id, name, done) {
  var el = document.getElementById(id);
  if (!el) { if (done) done(); return; }
  var PAD = 22;
  var w = Math.ceil(el.getBoundingClientRect().width);
  var h = el.scrollHeight;
  var css = [].map.call(document.querySelectorAll('style'), function (s) { return s.textContent; }).join('\n');
  var clone = el.cloneNode(true);
  [].forEach.call(clone.querySelectorAll('.btn-shot'), function (b) { b.parentNode.removeChild(b); });
  var inner = '<div xmlns="http://www.w3.org/1999/xhtml" style="width:' + w + 'px;padding:' + PAD + 'px;'
    + 'background:#05080f;box-sizing:content-box"><style>' + css + '<\/style>' + clone.outerHTML + '<\/div>';
  var W = w + PAD * 2, H = h + PAD * 2;
  var svg = '<svg xmlns="http://www.w3.org/2000/svg" width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + ' ' + H + '">'
    + '<foreignObject x="0" y="0" width="' + W + '" height="' + H + '">' + inner + '<\/foreignObject><\/svg>';
  var MAX = 16000, sc = 2;
  if (W * sc > MAX) sc = MAX / W;
  if (H * sc > MAX) sc = MAX / H;
  var img = new Image();
  img.onload = function () {
    var cv = document.createElement('canvas');
    cv.width = Math.round(W * sc); cv.height = Math.round(H * sc);
    var g = cv.getContext('2d');
    g.fillStyle = '#05080f'; g.fillRect(0, 0, cv.width, cv.height);
    g.setTransform(sc, 0, 0, sc, 0, 0);
    g.drawImage(img, 0, 0, W, H);
    g.setTransform(1, 0, 0, 1, 0, 0);
    var fell = false;
    function fallback() {
      if (fell) return; fell = true;
      try {
        var u = cv.toDataURL('image/png');
        var win = window.open('');
        if (win) { win.document.write('<title>' + name + '<\/title><body style="margin:0;background:#05080f">'
          + '<img src="' + u + '" style="max-width:100%"><\/body>'); }
        else { alert('弹窗被拦截，请允许后重试，或改用系统截图。'); }
      } catch (e2) { alert('导出失败（浏览器安全限制），请改用系统截图。'); }
      if (done) done();
    }
    try {
      cv.toBlob(function (blob) {
        if (!blob) { fallback(); return; }
        var a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = REPORT_TAG + '_' + name + '.png';
        document.body.appendChild(a); a.click(); document.body.removeChild(a);
        setTimeout(function () { URL.revokeObjectURL(a.href); }, 5000);
        if (done) done();
      }, 'image/png');
    } catch (e) { fallback(); }
  };
  img.onerror = function () { alert('本节渲染失败，请改用系统截图。'); if (done) done(); };
  img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
}

/* 逐页导出：每 1.2 秒一张，避免浏览器把连续下载拦掉 */
function shotAll() {
  var secs = [].slice.call(document.querySelectorAll('section.sec'));
  if (!secs.length) { alert('未找到可导出的章节。'); return; }
  var i = 0;
  (function next() {
    if (i >= secs.length) return;
    var el = secs[i++];
    shot(el.id, el.getAttribute('data-name'), function () { setTimeout(next, 1200); });
  })();
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', buildSections);
} else { buildSections(); }
</script>
</body></html>'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pair', default=None, help='周次 key，如 2026-10-05（默认取 default_pair）')
    a = ap.parse_args()
    p = load(a.pair)
    d = build(p)

    html = HTML
    rep = {
        '@@WN@@': str(d['WN']),
        '@@CUR@@': f'{d["CUR_S"].strftime("%m/%d")}–{d["CUR_E"].strftime("%m/%d")}',
        '@@PRV@@': f'{d["PRV_S"].strftime("%m/%d")}–{d["PRV_E"].strftime("%m/%d")}',
        '@@CUR_E@@': d['CUR_E'].strftime('%Y-%m-%d'),
        '@@KPI@@': d['KPI'], '@@T1@@': d['T1'], '@@DAYROWS@@': d['DAYROWS'], '@@AROWS@@': d['AROWS'],
        '@@TOPROWS@@': d['TOPROWS'], '@@BOTROWS@@': d['BOTROWS'], '@@NROWS@@': d['NROWS'],
        '@@CAT_NOTE@@': d['CAT_NOTE'], '@@CATROWS@@': d['CATROWS'], '@@PRODROWS@@': d['PRODROWS'],
        '@@RTOP@@': d['RTOP'], '@@RBOT@@': d['RBOT'], '@@CONCL@@': d['CONCL'],
        '@@NRATED@@': str(d['NALL']), '@@NP@@': str(d['NP']), '@@N_OLD@@': str(d['N_OLD']),
        '@@CURAMT@@': fm(d['CUR']),
        '@@TGT@@': fm(d['TGT']), '@@RATE@@': f'{d["RATE"]:.2f}',
        '@@CHG@@': f'{d["CHG"]:+.2f}', '@@AVG@@': f'{d["AVG"]:.2f}',
        '@@PTC_SUM@@': f'{d["PTC_SUM"]:.2f}', '@@PTP_SUM@@': f'{d["PTP_SUM"]:.2f}',
        '@@PTC_CHG@@': f'{d["PTC_SUM"] - d["PTP_SUM"]:+.2f}',
        '@@LASTAVG@@': f'{d["LASTAVG"]:.2f}', '@@AVGCHG@@': f'{(d["AVG"]/d["LASTAVG"]-1)*100:+.2f}' if d['LASTAVG'] else '—',
        '@@CUST@@': fm(d['CUST']), '@@JUDGED@@': d['JUDGED'],
        '@@OCUR@@': fm(d['OCUR']), '@@OPREV@@': fm(d['OPREV']),
        '@@OCHG@@': f'{(d["OCUR"]/d["OPREV"]-1)*100:+.2f}' if d['OPREV'] else '—',
        '@@RC@@': fm(d['RC']), '@@RP@@': fm(d['RP']),
        '@@RCHG@@': f'{(d["RC"]/d["RP"]-1)*100:+.2f}' if d['RP'] else '—',
        '@@UP_N@@': str(d['UP_N']), '@@DOWN_N@@': str(d['DOWN_N']),
        '@@TAIL3@@': d['TAIL3'], '@@HEAD3@@': d['HEAD3'],
        '@@BULK@@': d['BULK'], '@@DAYBULK@@': d.get('DAYBULK', ''), '@@PREVBULK@@': d['PREVBULK'], '@@AVGLINE@@': d['AVGLINE'],
        '@@MONTH_TGT@@': fm(MONTH_TARGET), '@@DIM@@': '%d' % d['DIM'], '@@TGT_GAP@@': fm(d['TGT_GAP']),
        '@@L3BLOCK@@': d.get('L3BLOCK', ''), '@@HOURREF@@': d.get('HOURREF', ''),
    }
    for k in sorted(rep, key=len, reverse=True):
        html = html.replace(k, str(rep[k]))

    out = HERE.parent / f'济南第{d["WN"]}周经营周报.html'
    out.write_text(html, encoding='utf-8')
    left = __import__('re').findall(r'@@[A-Z_0-9]+@@', html)
    print(f'✅ 已生成: {out}')
    print(f'   周期 {d["CUR_S"]}~{d["CUR_E"]} vs {d["PRV_S"]}~{d["PRV_E"]}  周次 W{d["WN"]}')
    print(f'   本周 ¥{fm(d["CUR"])} vs 上周 ¥{fm(d["PREV"])}  {d["CHG"]:+.2f}%  完成率 {d["RATE"]:.2f}%')
    print(f'   门店 {d["UP_N"]} 涨 / {d["DOWN_N"]} 跌   新店 {d["NP"]} 家 ¥{fm(d["NCUR"])}  充值 ¥{fm(d["RC"])}')
    print(f'   残留占位符: {left or "无"}')


if __name__ == '__main__':
    main()
