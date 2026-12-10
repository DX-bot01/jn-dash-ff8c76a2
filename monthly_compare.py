# -*- coding: utf-8 -*-
"""济南区域 · 月度经营环比「汇报版看板」生成器

产出（jinan-dashboard/reports/）：
    YYYY-MM_vs_YYYY-MM_经营环比看板.html     ← 独立看板（浅色，A4 横向可打印）
    YYYY-MM_vs_YYYY-MM_经营环比看板.pdf      ← PDF 汇报版（Edge headless 打印）

口径（用户 2026-10-04 指定）：
    · 销售额   ：单店日均 = 有效实收 ÷ 有效「店·天」（只计有销售的天数）
    · 新店     ：本期/上期新开的门店，剔除开业大促期（开业日起 3 天 + 之前试营业日）
                 「开业日」＝该店当月首个「日销售额 ≥ 该店当月中位数 × 2」的日子
    · 品类     ：占比 + 百分点变化(pp) + 占比比值
    · 单品     ：贡献率 = 单品实收 ÷ 该期全品实收
    · 充值     ：正常环比

用法：
    python monthly_compare.py              # 自动取最近两个完整自然月
    python monthly_compare.py --promo 3    # 开业大促天数（默认 3）
    python monthly_compare.py --no-pdf     # 只出 HTML
"""
import argparse, calendar, statistics, subprocess, sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import convert as C

DATA_DIR = Path("D:/zkn/济南/数据")
TASK_AUG = Path("D:/zkn/济南/任务/8月销售任务及完成情况八月全国第一版.xlsx")
OUT_DIR = Path(__file__).parent / "reports"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


# ────────────────────── 工具 ──────────────────────
def ym_str(k):
    return f"{k[0]:04d}-{k[1]:02d}"


def ym_cn(k):
    return f"{k[0]}年{k[1]}月"


def month_range(k):
    return (C.date(k[0], k[1], 1),
            C.date(k[0], k[1], calendar.monthrange(k[0], k[1])[1]))


def money(v, dec=2):
    return f"{v:,.{dec}f}"


def pct(v, dec=2):
    return f"{v:+.{dec}f}%" if v is not None else '—'


def color(v):
    return '#c0392b' if (v or 0) >= 0 else '#1e8449'      # 涨红跌绿


def aug_new_from_task():
    """8 月新开门店：8月任务表「7月销售」为「/」的门店（筹开区）"""
    if not TASK_AUG.exists():
        return set()
    import openpyxl
    wb = openpyxl.load_workbook(TASK_AUG, data_only=True)
    ws = wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    hdr = [str(c) if c is not None else '' for c in rows[0]]
    i7, inm = hdr.index('7月销售'), hdr.index('店铺名称')
    out = set()
    for r in rows[1:]:
        if not r[inm]:
            continue
        if str(r[i7]).strip() in ('/', '', 'None'):
            out.add(C.canonical_store_name(str(r[inm]).strip()))
    wb.close()
    return out


# ────────────────────── 载入 ──────────────────────
def load_buckets():
    """复用 convert.py 的「月份自动识别」（文件名含月份即可，旧命名也兼容）"""
    b = defaultdict(lambda: {'store': [], 'cat': [], 'rec': [], 'prod': []})
    idx = C.month_source_index()
    for ym, kinds in idx.items():
        p = kinds.get('store')
        if p:
            b[ym]['store'] = C.parse_store_csv(p)
        p = kinds.get('cat')
        if p:
            b[ym]['cat'] = C.parse_category_csv(p)
        p = kinds.get('rec')
        if p:
            b[ym]['rec'] = C.parse_recharge_csv(p)
        p = kinds.get('prod')
        if p:
            b[ym]['prod'] = C.load_product_csv(p)
    return b


def pick_months(b):
    ms = sorted(k for k in b if b[k]['store'])
    if not ms:
        raise SystemExit("❌ 数据盘没有可用的客单数据")
    full = lambda k: any(r['date'] == month_range(k)[1] for r in b[k]['store'])
    comp = ms if full(ms[-1]) else ms[:-1]
    if len(comp) >= 2:
        return comp[-2], comp[-1]
    if len(comp) == 1:
        return C.prev_ym_key(comp[0]), comp[0]
    return ms[-1], ms[-1]


def daily_matrix(rows):
    m = defaultdict(lambda: defaultdict(float))
    for r in rows:
        m[r['store']][r['date']] += r['revenue']
    return m


# ────────────────────── 新店 & 开业大促 ──────────────────────
def new_names(month_key, b):
    prev = C.prev_ym_key(month_key)
    if not b.get(prev) or not b[prev]['store']:
        return aug_new_from_task()                 # 无上月数据 → 用任务表
    prev_names = {r['store'] for r in b[prev]['store']}
    cur_names = {r['store'] for r in b[month_key]['store']}
    return cur_names - prev_names


def split_normal(dates, vals, is_new, promo):
    """返回 (正常天数, 正常实收, 开业日, 剔除天数, 剔除金额)"""
    if not is_new:
        return len(dates), sum(vals), None, 0, 0.0
    idx = 0
    if len(vals) > promo:
        med = statistics.median(vals)
        thr = med * 2
        for i, v in enumerate(vals):
            if v > 0 and v >= thr:
                idx = i
                break
    cut = min(idx + promo, len(vals))
    nd = len(vals) - cut
    na = sum(vals[cut:]) if cut < len(vals) else 0.0
    drop_amt = sum(vals[:cut])
    return nd, na, dates[idx], cut, drop_amt


def month_stats(month_key, b, promo):
    m = daily_matrix(b[month_key]['store'])
    news = new_names(month_key, b)
    total = days = 0.0
    raw_total = raw_days = 0.0
    detail = []
    for n, dv in m.items():
        ds = sorted(dv)
        vals = [dv[d] for d in ds]
        is_new = n in news
        nd, na, od, cut, drop = split_normal(ds, vals, is_new, promo)
        total += na
        days += nd
        raw_total += sum(vals)
        raw_days += len(vals)
        detail.append({'name': n, 'is_new': is_new, 'first': ds[0],
                       'span': len(ds), 'raw_total': sum(vals),
                       'nd': nd, 'na': na, 'open_day': od, 'cut': cut, 'drop': drop,
                       'daily': na / nd if nd else 0})
    return {'total': total, 'days': days, 'stores': len(m),
            'daily': total / days if days else 0, 'detail': detail, 'new': news,
            'full_total': raw_total, 'full_days': raw_days}


# ────────────────────── 分析 ──────────────────────
def analyse(cur_k, prev_k, b, promo=3):
    cur_rows = daily_matrix(b[cur_k]['store'])
    prev_rows = daily_matrix(b[prev_k]['store'])

    cs = month_stats(cur_k, b, promo)
    ps = month_stats(prev_k, b, promo)

    cal_days_cur = calendar.monthrange(*cur_k)[1]
    cal_days_prev = calendar.monthrange(*prev_k)[1]

    # ① 看板口径：全月实收 ÷ 自然天数 ÷ 有销售门店数（含新店全月、含大促）
    raw_cur = cs['full_total'] / cal_days_cur / cs['stores']
    raw_prev = ps['full_total'] / cal_days_prev / ps['stores']
    # ② 营业日口径（不剔大促，只计有销售的天数）
    plain_cur = plain_prev = 0
    plain_cur = cs['full_total'] / cs['full_days']
    plain_prev = ps['full_total'] / ps['full_days']
    # ③ 修正口径（② + 新店剔开业大促）
    adj_cur, adj_prev = cs['daily'], ps['daily']
    # ④ 同店口径（两月共同门店，按修正法）
    both = set(cur_rows) & set(prev_rows)
    cinfo = {d['name']: d for d in cs['detail']}
    pinfo = {d['name']: d for d in ps['detail']}
    st_cur = sum(cinfo[n]['na'] for n in both)
    sd_cur = sum(cinfo[n]['nd'] for n in both)
    st_prev = sum(pinfo[n]['na'] for n in both)
    sd_prev = sum(pinfo[n]['nd'] for n in both)
    same_cur = st_cur / sd_cur if sd_cur else 0
    same_prev = st_prev / sd_prev if sd_prev else 0

    # ⑤ 纯老店口径（上月之前就已存在的门店，两月均为常态经营）
    core = set(prev_rows) - set(ps['new'])
    ct_cur = sum(cinfo[n]['na'] for n in core if n in cinfo)
    cd_cur = sum(cinfo[n]['nd'] for n in core if n in cinfo)
    ct_prev = sum(pinfo[n]['na'] for n in core)
    cd_prev = sum(pinfo[n]['nd'] for n in core)
    core_cur = ct_cur / cd_cur if cd_cur else 0
    core_prev = ct_prev / cd_prev if cd_prev else 0

    calib = {
        'prev':     {'daily': ps['daily'], 'total': ps['total'], 'store_days': ps['days'], 'stores': ps['stores']},
        'raw_prev': {'daily': raw_prev, 'total': ps['full_total'], 'store_days': ps['stores'] * cal_days_prev, 'stores': ps['stores']},
        'raw_cur':  {'daily': raw_cur, 'total': cs['full_total'], 'store_days': cs['stores'] * cal_days_cur, 'stores': cs['stores']},
        'plain':    {'daily': plain_cur, 'p': plain_prev, 'sd': cs['full_days'], 'psd': ps['full_days']},
        'adj':      {'daily': adj_cur, 'sd': cs['days'], 'psd': ps['days']},
        'same':     {'daily': same_cur, 'prev_daily': same_prev, 'stores': len(both),
                     'sd': sd_cur, 'psd': sd_prev, 'total': st_cur, 'prev_total': st_prev},
        'core':     {'daily': core_cur, 'prev_daily': core_prev, 'stores': len(core),
                     'growth': (core_cur / core_prev - 1) * 100 if core_prev else 0},
    }
    for k, base in (('plain', plain_prev), ('adj', adj_prev), ('raw_cur', raw_prev),
                    ('raw_prev', None)):
        if base:
            calib[k]['growth'] = (calib[k]['daily'] / base - 1) * 100
    calib['same']['growth'] = (same_cur / same_prev - 1) * 100 if same_prev else 0
    calib['raw_prev']['growth'] = 0

    total_cmp = {'cur': cs['full_total'], 'prev': ps['full_total'],
                 'cur_adj': cs['total'], 'prev_adj': ps['total'],
                 'growth': (cs['full_total'] / ps['full_total'] - 1) * 100 if ps['full_total'] else 0,
                 'cur_stores': cs['stores'], 'prev_stores': ps['stores'],
                 'cur_new': len([d for d in cs['detail'] if d['is_new']]),
                 'prev_new': len([d for d in ps['detail'] if d['is_new']])}

    # ── 区域（沿用本期任务口径的区域，两月同尺） ──
    tgt = C.load_targets_for_month(ym_str(cur_k)) or C.load_targets()
    tstores, meta = tgt.get('stores', {}), tgt.get('_meta', {}).get('areas', {})
    def area_of(n):
        mk = C.match_store(n, tstores)
        return tstores.get(mk, {}).get('area', '其他') if mk else '其他'

    area = defaultdict(lambda: {'prev_t': 0, 'prev_d': 0, 'cur_t': 0, 'cur_d': 0, 'names': set()})
    for n in both:
        a = area_of(n)
        area[a]['prev_t'] += pinfo[n]['na']; area[a]['prev_d'] += pinfo[n]['nd']
        area[a]['cur_t'] += cinfo[n]['na'];  area[a]['cur_d'] += cinfo[n]['nd']
        area[a]['names'].add(n)
    for n in set(cur_rows) - both:
        a = area_of(n)
        area[a]['cur_t'] += cinfo[n]['na']; area[a]['cur_d'] += cinfo[n]['nd']; area[a]['names'].add(n)
    for n in set(prev_rows) - both:
        a = area_of(n)
        area[a]['prev_t'] += pinfo[n]['na']; area[a]['prev_d'] += pinfo[n]['nd']; area[a]['names'].add(n)
    order = {'一区': 1, '二区': 2, '三区': 3, '四区': 4, '新增门店': 5}
    areas = []
    for a, v in area.items():
        pd_ = v['prev_t'] / v['prev_d'] if v['prev_d'] else 0
        cd_ = v['cur_t'] / v['cur_d'] if v['cur_d'] else 0
        areas.append({'name': a, 'manager': meta.get(a, {}).get('manager', ''),
                      'stores': len(v['names']), 'prev': v['prev_t'], 'cur': v['cur_t'],
                      'prev_daily': pd_, 'cur_daily': cd_,
                      'growth': (cd_ / pd_ - 1) * 100 if pd_ else None,
                      'total_growth': (v['cur_t'] / v['prev_t'] - 1) * 100 if v['prev_t'] else None})
    areas.sort(key=lambda x: (order.get(x['name'], 99), -x['cur']))

    # ── 品类 ──
    cur_cat = C.agg_categories(b[cur_k]['cat'])
    prev_cat = C.agg_categories(b[prev_k]['cat'])
    pmap = {c['name']: c for c in prev_cat}
    cs_sum = sum(c['sales'] for c in cur_cat) or 1
    ps_sum = sum(c['sales'] for c in prev_cat) or 1
    cats = []
    for c in sorted(cur_cat, key=lambda x: -x['sales']):
        p = pmap.get(c['name'], {'sales': 0})
        sh, psh = c['sales'] / cs_sum * 100, p['sales'] / ps_sum * 100
        cats.append({'name': c['name'], 'cur': c['sales'], 'prev': p['sales'],
                     'share': sh, 'pshare': psh, 'diff': sh - psh,
                     'ratio': sh / psh if psh else None})

    # ── 单品 ──
    a_cs, a_ce = month_range(cur_k)
    a_ps, a_pe = month_range(prev_k)
    allprod = b[cur_k]['prod'] + b[prev_k]['prod']
    top = C.build_product_top50(allprod, allprod, (a_cs, a_ce), (a_ps, a_pe))[:20]

    # ── 充值 ──
    cr, pr = C.agg_recharge(b[cur_k]['rec']), C.agg_recharge(b[prev_k]['rec'])
    rec = {'cur': cr['total'], 'prev': pr['total'],
           'growth': (cr['total'] / pr['total'] - 1) * 100 if pr['total'] else 0,
           'top': sorted(cr['stores'].items(), key=lambda x: -x[1])[:10],
           'pmap': pr['stores']}

    return {'cur_k': cur_k, 'prev_k': prev_k, 'calib': calib, 'total_cmp': total_cmp,
            'areas': areas, 'cats': cats, 'top': top, 'rec': rec,
            'cur_detail': cs['detail'], 'prev_detail': ps['detail'],
            'cur_cal_days': cal_days_cur, 'prev_cal_days': cal_days_prev}


# ────────────────────── 渲染 ──────────────────────
def render(a, promo):
    cb = a['calib']
    p, raw_cur, plain, adj, same = cb['prev'], cb['raw_cur'], cb['plain'], cb['adj'], cb['same']
    tc = a['total_cmp']
    CK, PK = ym_str(a['cur_k']), ym_str(a['prev_k'])

    maxd = max(p['daily'], raw_cur['daily'], plain['daily'], plain['p'], adj['daily'],
               same['daily'], same['prev_daily']) * 1.12

    def bar(v, c='#2563eb'):
        w = max(2, min(100, v / maxd * 100))
        return f'<div class="bar"><span style="width:{w:.1f}%;background:{c}"></span></div>'

    def calrow(label, tag, val, growth, meta, c):
        return (f'<div class="calrow"><div class="lbl">{label}<span class="tag">{tag}</span></div>'
                f'<div><div class="val">¥{money(val)} '
                f'<span style="font-size:13px;color:{color(growth)}">{pct(growth)}</span></div>'
                f'<div class="meta">{meta}</div>{bar(val, c)}</div></div>')

    # 新店表（两月合并）
    def nd_rows(detail, month):
        rs = [d for d in detail if d['is_new']]
        rs.sort(key=lambda x: -x['daily'])
        out = ''
        for d in rs:
            out += (f"<tr><td class='nm'>{d['name'].replace('济南','')}</td><td>{month}</td>"
                    f"<td>{d['open_day'].strftime('%m/%d') if d['open_day'] else '—'}</td>"
                    f"<td class='r'>{d['span']}</td><td class='r'>{money(d['raw_total'])}</td>"
                    f"<td class='r muted'>{d['cut']} 天 / {money(d['drop'])}</td>"
                    f"<td class='r'>{d['nd']}</td><td class='r'>{money(d['na'])}</td>"
                    f"<td class='r b'>{money(d['daily'])}</td></tr>")
        return out

    nrows = nd_rows(a['prev_detail'], PK) + nd_rows(a['cur_detail'], CK)
    cur_new = [d for d in a['cur_detail'] if d['is_new']]
    prev_new = [d for d in a['prev_detail'] if d['is_new']]
    allnew_avg = ((sum(d['na'] for d in cur_new + prev_new) /
                   sum(d['nd'] for d in cur_new + prev_new)) if (cur_new or prev_new) else 0)

    ar_rows = ''.join(
        f"<tr><td class='nm'>{x['name']}</td><td class='muted'>{x['manager']}</td>"
        f"<td class='r'>{x['stores']}</td><td class='r'>{money(x['prev'])}</td>"
        f"<td class='r'>{money(x['cur'])}</td>"
        f"<td class='r' style='color:{color(x['total_growth'])}'>{pct(x['total_growth'])}</td>"
        f"<td class='r'>{money(x['prev_daily'])}</td><td class='r'>{money(x['cur_daily'])}</td>"
        f"<td class='r b' style='color:{color(x['growth'])}'>{pct(x['growth'])}</td></tr>"
        for x in a['areas'])

    cat_rows = ''.join(
        f"<tr><td class='nm'>{x['name']}</td><td class='r'>{money(x['cur'])}</td>"
        f"<td class='r'>{x['share']:.2f}%</td><td class='r muted'>{x['pshare']:.2f}%</td>"
        f"<td class='r b' style='color:{color(x['diff'])}'>{x['diff']:+.2f}pp</td>"
        f"<td class='r'>{('%.2f×'%x['ratio']) if x['ratio'] is not None else '新增'}</td></tr>"
        for x in a['cats'][:10])

    top_rows = ''.join(
        f"<tr><td class='r muted'>{i}</td><td class='nm'>{t['name']}</td>"
        f"<td class='r'>{money(t['cur_receipt'])}</td><td class='r'>{t['cur_contrib']:.2f}%</td>"
        f"<td class='r muted'>{t['prev_contrib']:.2f}%</td>"
        f"<td class='r b' style='color:{color(t['contrib_diff'])}'>{t['contrib_diff']:+.2f}pp</td>"
        f"<td class='r'>{pct(t['change_pct'])}</td></tr>"
        for i, t in enumerate(a['top'], 1))

    rec_rows = ''.join(
        f"<tr><td class='nm'>{s.replace('济南','')}</td><td class='r'>{money(v)}</td>"
        f"<td class='r muted'>{money(a['rec']['pmap'].get(s,0))}</td>"
        f"<td class='r b' style='color:{color(v-a['rec']['pmap'].get(s,0))}'>"
        f"{pct((v/a['rec']['pmap'][s]-1)*100) if a['rec']['pmap'].get(s) else '新增'}</td></tr>"
        for s, v in a['rec']['top'])

    c0 = a['cats'][0] if a['cats'] else {'name': '—', 'share': 0, 'diff': 0, 'ratio': None}
    core = cb['core']
    newst = cur_new + prev_new
    best = max(newst, key=lambda d: d['daily']) if newst else None
    best_txt = f"{best['name'].replace('济南','')}（¥{money(best['daily'])}/天）" if best else '—'
    qbig = '高于' if allnew_avg > same['daily'] else '低于'
    recg = pct(a['rec']['growth'])
    concl_main = ('<b>9 月总额 %s 的增长，几乎全部来自「多开 %d 家店」，存量门店单店效率基本持平、略有回落。</b>'
                  % (pct(tc['growth']), tc['cur_stores'] - tc['prev_stores'])
                  if (adj['growth'] < 0 < tc['growth']) else
                  '<b>剔除店数与开业大促后，单店日均 %s。</b>' % pct(adj['growth']))

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>济南区域 {CK} vs {PK} 经营环比汇报</title>
<style>
  *{{box-sizing:border-box}}
  body{{margin:0;background:#eef1f6;font-family:"Microsoft YaHei","PingFang SC",sans-serif;color:#1f2937}}
  .page{{width:1200px;margin:0 auto;background:#fff;padding:26px 34px 38px}}
  h1{{font-size:23px;margin:0 0 4px;letter-spacing:-.3px}}
  .sub{{font-size:13px;color:#6b7280;margin-bottom:14px}}
  .caliber{{background:#f1f5fd;border-left:4px solid #2563eb;padding:9px 13px;font-size:12.5px;color:#334155;border-radius:0 6px 6px 0;line-height:1.75;margin-bottom:20px}}
  h2{{font-size:15px;margin:24px 0 10px;padding-left:9px;border-left:4px solid #2563eb}}
  .kpis{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}}
  .kpi{{background:#f8fafc;border:1px solid #e5e7eb;border-radius:9px;padding:12px 14px}}
  .kpi .k{{font-size:12px;color:#6b7280}} .kpi .v{{font-size:22px;font-weight:700;margin-top:3px;letter-spacing:-.5px}}
  .kpi .n{{font-size:11.5px;color:#94a3b8;margin-top:2px}}
  table{{width:100%;border-collapse:collapse;font-size:12.5px}}
  th,td{{padding:7px 9px;border-bottom:1px solid #eef1f6;text-align:left}}
  th{{background:#f8fafc;color:#475569;font-weight:600;font-size:12px}}
  td.r,th.r{{text-align:right;font-variant-numeric:tabular-nums}}
  td.nm{{font-weight:600}} td.b{{font-weight:700}} td.muted{{color:#94a3b8}}
  .bar{{height:9px;background:#eef1f6;border-radius:5px;overflow:hidden;margin-top:5px}}
  .bar>span{{display:block;height:100%;border-radius:5px}}
  .calrow{{display:grid;grid-template-columns:170px 1fr;gap:12px;align-items:start;padding:9px 0;border-bottom:1px solid #f1f5f9}}
  .calrow .lbl{{font-size:12.5px;color:#334155;padding-top:1px}}
  .calrow .val{{font-size:15px;font-weight:700}}
  .calrow .meta{{font-size:11.5px;color:#94a3b8;margin-top:2px}}
  .tag{{display:inline-block;font-size:11px;padding:1px 7px;border-radius:9px;background:#eef2ff;color:#3b5bdb;margin-left:5px}}
  .warn{{background:#fff7ed;border-left:4px solid #f59e0b;padding:10px 14px;font-size:12.5px;border-radius:0 6px 6px 0;line-height:1.85}}
  .foot{{margin-top:24px;font-size:11.5px;color:#94a3b8;border-top:1px solid #eef1f6;padding-top:10px;line-height:1.7}}
  @page{{size:A4 landscape;margin:9mm}}
  @media print{{body{{background:#fff}}.page{{width:auto;padding:0}}h2{{page-break-after:avoid}}tr{{page-break-inside:avoid}}}}
</style></head><body><div class="page">

<h1>济南区域 · 月度经营环比汇报</h1>
<div class="sub">{PK} → {CK}　|　口径修正版：新店剔除开业大促，仅按正常营业天数计日均</div>

<div class="caliber">
<b>数据口径</b>：单店日均 = 有效实收 ÷ 有效「店·天」（只计有销售的天数）；<br>
本月 <b>{CK}</b>：{a['cur_cal_days']} 天 · {len(a['cur_detail'])} 家（其中新店 {len(cur_new)} 家）　·　
上月 <b>{PK}</b>：{a['prev_cal_days']} 天 · {len(a['prev_detail'])} 家（其中新店 {len(prev_new)} 家）。<br>
<b>新店处理</b>：开业日起 {promo} 天促销期 + 其前试营业日不计入（开业日＝该店当月首个「日销售额≥当月中位数×2」的日子）。
</div>

<h2>一、核心结论</h2>
<div class="kpis">
  <div class="kpi"><div class="k">修正 · 单店日均（{CK}）</div>
    <div class="v" style="color:{color(adj['growth'])}">¥{money(adj['daily'])}</div>
    <div class="n">环比 {pct(adj['growth'])}　上月 ¥{money(p['daily'])}</div></div>
  <div class="kpi"><div class="k">同店 · 单店日均</div>
    <div class="v" style="color:{color(same['growth'])}">¥{money(same['daily'])}</div>
    <div class="n">{same['stores']} 家两月同在营　{pct(same['growth'])}</div></div>
  <div class="kpi"><div class="k">新店 · 正常日均</div>
    <div class="v" style="color:#2563eb">¥{money(allnew_avg)}</div>
    <div class="n">两月共 {len(cur_new)+len(prev_new)} 家 · 已剔开业 {promo} 天</div></div>
  <div class="kpi"><div class="k">全月实收</div>
    <div class="v" style="color:{color(tc['growth'])}">¥{money(tc['cur'],0)}</div>
    <div class="n">{tc['prev_stores']}→{tc['cur_stores']} 家　环比 {pct(tc['growth'])}</div></div>
</div>

<h2>二、单店日均 · 五口径对比</h2>
{calrow('① 看板口径', '月实收÷自然天数÷店数',
        raw_cur['daily'], raw_cur['growth'],
        f"{raw_cur['stores']} 店 × {a['cur_cal_days']} 天 = {raw_cur['store_days']} 店·天　·　新店按整月算，低估", '#94a3b8')}
{calrow('② 营业日口径', '只计有销售的天数',
        plain['daily'], plain['growth'],
        f"上月同口径 ¥{money(plain['p'])}　·　已消除「缺日」影响，但新店开业大促仍在", '#0ea5e9')}
{calrow('③ 修正口径', '★新店剔开业大促', adj['daily'], adj['growth'],
        f"{p['stores']}→{raw_cur['stores']} 家，新店正常 {sum(d['nd'] for d in cur_new)} 天 / 剔除 {sum(d['cut'] for d in cur_new)} 天", '#2563eb')}
{calrow('④ 同店口径', f"{same['stores']}家两月同在营", same['daily'], same['growth'],
        f"上月同店 ¥{money(same['prev_daily'])}　·　含 8 月新开的 {len(prev_new)} 家", '#7c3aed')}
{calrow('⑤ 纯老店口径', f"{cb['core']['stores']}家（8月前即在营）", cb['core']['daily'], cb['core']['growth'],
        f"上月 ¥{money(cb['core']['prev_daily'])}　·　最干净的存量门店读数", '#0f766e')}
<div class="calrow" style="border-bottom:none"><div class="lbl">上月基准<span class="tag">{PK}</span></div>
  <div><div class="val" style="color:#64748b">¥{money(p['daily'])}</div>
    <div class="meta">{p['stores']} 店　·　{p['store_days']:.0f} 有效店·天</div>{bar(p['daily'],'#cbd5e1')}</div></div>

<h2>三、新店明细（已剔除开业大促）</h2>
<table><thead><tr><th>门店</th><th>月份</th><th>开业日</th><th class="r">当月天数</th><th class="r">当月实收</th>
  <th class="r">剔除(天 / 金额)</th><th class="r">正常天数</th><th class="r">正常实收</th><th class="r">正常日均</th></tr></thead>
  <tbody>{nrows}</tbody></table>

<h2>四、分区域（口径③，新店剔开业大促）</h2>
<table><thead><tr><th>区域</th><th>负责人</th><th class="r">店数</th><th class="r">上月实收</th><th class="r">本月实收</th>
  <th class="r">总额环比</th><th class="r">上月日均</th><th class="r">本月日均</th><th class="r">日均环比</th></tr></thead>
  <tbody>{ar_rows}</tbody></table>

<h2>五、品类结构（占比 + pp + 比值）</h2>
<table><thead><tr><th>品类</th><th class="r">本月实收</th><th class="r">本月占比</th><th class="r">上月占比</th>
  <th class="r">占比变化</th><th class="r">占比比值</th></tr></thead><tbody>{cat_rows}</tbody></table>

<h2>六、单品 Top20（贡献率）</h2>
<table><thead><tr><th class="r">#</th><th>商品名称</th><th class="r">本月实收</th><th class="r">本月贡献率</th>
  <th class="r">上月贡献率</th><th class="r">贡献率变化</th><th class="r">金额环比</th></tr></thead><tbody>{top_rows}</tbody></table>

<h2>七、会员储值</h2>
<div class="kpis" style="grid-template-columns:repeat(3,1fr)">
  <div class="kpi"><div class="k">本月到账</div><div class="v">¥{money(a['rec']['cur'])}</div><div class="n">{CK}</div></div>
  <div class="kpi"><div class="k">上月到账</div><div class="v" style="color:#64748b">¥{money(a['rec']['prev'])}</div><div class="n">{PK}</div></div>
  <div class="kpi"><div class="k">环比</div><div class="v" style="color:{color(a['rec']['growth'])}">{pct(a['rec']['growth'])}</div>
    <div class="n">差额 ¥{money(a['rec']['cur']-a['rec']['prev'])}</div></div>
</div>
<table style="margin-top:12px"><thead><tr><th>门店（到账 Top10）</th><th class="r">本月到账</th><th class="r">上月到账</th><th class="r">环比</th></tr></thead>
  <tbody>{rec_rows}</tbody></table>

<h2>八、结论与建议</h2>
<div class="warn">
<b>1. 单店日均：看板口径 {pct(raw_cur['growth'])} 是「假象」，剔除店数与开业大促后为 {pct(adj['growth'])}
（同店 {pct(same['growth'])}、纯老店 {pct(core['growth'])}）。</b><br>
　→ {concl_main}<br>
<b>2. 逐层修正的差异来源</b>：①看板 {pct(raw_cur['growth'])} → ②营业日 {pct(plain['growth'])} → ③修正 {pct(adj['growth'])}；
　　一是新店只营业半个月却按整月计入店数（低估），二是新店开业大促把 8 月基数抬高（高估）。<br>
<b>3. 新店质量</b>：两月共 {len(newst)} 家新店，剔除开业大促后正常日均 <b>¥{money(allnew_avg)}</b>，
{qbig}同店均值 ¥{money(same['daily'])}；其中 {best_txt} 最高。<br>
<b>4. 品类与储值</b>：{c0['name']} 占比 {c0['share']:.2f}%（{c0['diff']:+.2f}pp），仍为第一大品类；储值环比 <b>{recg}</b>。<br>
<b>5. 建议</b>：考核重心从「开店数」转向「单店日均」；对存量门店做单店产出排名、低效店挂牌整改；
新店/大促统一采用「开业大促期剔除」后的日均口径，避免大促虚增。
</div>

<div class="foot">
数据源：ERP 导出「客单 / 类别 / 商品 / 充值」CSV　·　门店名称归一、闭店剔除与销售看板一致<br>
报告生成：{C.datetime.now().strftime('%Y-%m-%d %H:%M')}　·　工具：jinan-dashboard/monthly_compare.py
</div>
</div></body></html>"""


def to_pdf(html_path: Path, pdf_path: Path):
    cmd = [EDGE, "--headless=new", "--disable-gpu", "--no-sandbox",
           "--no-pdf-header-footer",
           f"--print-to-pdf={pdf_path}", html_path.as_uri()]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    return pdf_path.exists() and pdf_path.stat().st_size > 1000, (r.stderr or '')[-300:]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--promo", type=int, default=3)
    ap.add_argument("--no-pdf", action="store_true")
    args = ap.parse_args()

    OUT_DIR.mkdir(exist_ok=True)
    b = load_buckets()
    pk, ck = pick_months(b)
    print(f"本期 {ym_str(ck)} vs 上期 {ym_str(pk)}　·　开业大促剔除 {args.promo} 天")

    a = analyse(ck, pk, b, args.promo)
    tag = f"{ym_str(ck)}_vs_{ym_str(pk)}"
    hp = OUT_DIR / f"{tag}_经营环比看板.html"
    hp.write_text(render(a, args.promo), encoding="utf-8")
    print(f"✅ HTML {hp.name}")

    if not args.no_pdf:
        pp = OUT_DIR / f"{tag}_经营环比看板.pdf"
        ok, err = to_pdf(hp, pp)
        print(f"{'✅' if ok else '❌'} PDF  {pp.name}" +
              (f"  ({pp.stat().st_size/1024:.0f} KB)" if ok else f"  {err}"))

    cb = a['calib']
    print(f"\n  看板口径  ¥{cb['raw_cur']['daily']:,.2f}  {cb['raw_cur']['growth']:+.2f}%")
    print(f"  营业日口径 ¥{cb['plain']['daily']:,.2f}  {cb['plain']['growth']:+.2f}%   (上月 ¥{cb['plain']['p']:,.2f})")
    print(f"  修正口径  ¥{cb['adj']['daily']:,.2f}  {cb['adj']['growth']:+.2f}%   (上月 ¥{cb['prev']['daily']:,.2f})")
    print(f"  同店口径  ¥{cb['same']['daily']:,.2f}  {cb['same']['growth']:+.2f}%   (上月 ¥{cb['same']['prev_daily']:,.2f})")
    for d in a['prev_detail'] + a['cur_detail']:
        if d['is_new']:
            print(f"    · {d['name'].replace('济南',''):<10} 开业={d['open_day']} 剔除{d['cut']}天/{d['drop']:,.0f} "
                  f"→ 正常{d['nd']}天 ¥{d['na']:,.0f} 日均 ¥{d['daily']:,.0f}")


if __name__ == "__main__":
    main()
