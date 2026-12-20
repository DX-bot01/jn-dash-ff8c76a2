# -*- coding: utf-8 -*-
"""
门店实时跟进（盘中）— 基于 ERP 时段报表(571) 查当日 → 实时逐店逐小时实收。
产出：
  1) D:/zkn/济南/实时跟进/门店实时跟进_YYYY-MM-DD.html（自包含，双击即看）
  2) 门店实时跟进_最新.html（固定名，方便收藏/自动化覆盖）
  3) 控制台摘要（结论先行）

口径：
  - 日任务 = 月任务 ÷ 当月天数（12月=31 天）；冲刺口径同理
  - 完成率 = 今日截至最新整点累计实收 ÷ 日任务
  - 同比 = 今日累计 vs 昨日截至同一整点累计（涨=红，跌=绿）
  - 预计全天 = 今日累计 ÷ 昨日同时段占比（昨日无数据时按时间进度线性外推）
"""
import sys, os, json, datetime, argparse, io, urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('PYTHONIOENCODING', 'utf-8')

import erp_export as E
import convert as C

E.BASE['order'] = 'https://order.zkn.zhekouniu.net'   # 门店中心-商品销售明细（实时逐单）

PROJ = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.environ.get('ZKN_INTRA_DIR') or r'D:/zkn/济南/实时跟进'
DAYS_IN_MONTH = 31

# 重点单品：牛奶营行鲜牛奶正装 + 预售（预售 1 份=2 瓶，销量按瓶数展示）；可 --skus 换
DEFAULT_SKUS = [
    {'no': '10282026', 'name': '牛奶营行鲜牛奶950ml', 'mult': 1},
    {'no': '11022068', 'name': '牛奶营行鲜牛奶950ml*2（预售）', 'mult': 2},
]

HOUR_NUM = lambda h: int(str(h).replace('时', '') or 0)


def fetch_hourly(erp, day):
    """report 571 查某日 → {canonical_store: {hour:int, amt:float}}"""
    p = {'org_code': None, 'end_date': day, 'start_date': day, 'store_no': '',
         'back_cate_lv1_code': None, 'back_cate_lv2_code': None, 'back_cate_lv3_code': None,
         'back_cate_lv4_code': None, 'back_cate_lv5_code': None}
    rows = erp.report(571, p, page_size=5000)
    out = {}
    for r in rows:
        name = C.canonical_store_name(r.get('store_name') or '')
        h = HOUR_NUM(r.get('hour_name') or '')
        amt = float(r.get('sales_actual_amt') or 0)
        if amt == 0:
            continue
        d = out.setdefault(name, {})
        d[h] = d.get(h, 0.0) + amt
    return out


def cum_to(hourly, cutoff):
    """{store:{h:amt}} → {store: 截至cutoff整点累计}"""
    return {s: sum(a for h, a in hs.items() if h <= cutoff) for s, hs in hourly.items()}


def fetch_recharge(erp, day):
    """充值销售汇总（自助分析 table 59：日期+门店维度，实付/到账指标）。
   查当天即实时 → {canonical_store: [实付, 到账]}。"""
    rows = erp.self_analysis(59, day, day, '6,161', '212,141', page_size=500)
    out = {}
    for r in rows:
        nm = C.canonical_store_name(r.get('store_name') or '')
        cell = out.setdefault(nm, [0.0, 0.0])
        cell[0] += float(r.get('order_actual_amt') or 0)
        cell[1] += float(r.get('order_arrival_amt') or 0)
    return out


def fetch_sku_sales(erp, day, sku_no, until_hhmm=None):
    """order 服务 goodSaleDetail：某 SKU 逐单明细 → {canonical_store: [qty, amt]}。
    ⚠️ 该接口会忽略时间参数，返回按 create_time 倒序的全量明细；
    因此从最新页往回翻，客户端按 create_time 切出 day 当天，越过即停。
    until_hhmm='HH:MM' 时只统计该时刻前的单（用于昨日同时段对比）。"""
    per, tot_q, tot_a, n = {}, 0.0, 0.0, 0
    page = 1
    while page <= 200:
        params = {'sku_no': sku_no, 'page_num': page, 'page_size': 500}
        d = erp._get('order', '/api/saledetail/goodSaleDetail', urllib.parse.urlencode(params))
        if str(d.get('status')) != '200':
            break
        lst = (d.get('data') or {}).get('list') or []
        if not lst:
            break
        stop = False
        for r in lst:
            ct = (r.get('create_time') or '')          # 'YYYY-MM-DD HH:MM:SS'
            d10 = ct[:10]
            if d10 > day:
                continue
            if d10 < day:
                stop = True
                break
            if until_hhmm and ct[11:16] > until_hhmm:
                continue
            if '退' in (r.get('order_status_text') or ''):
                continue
            name = C.canonical_store_name(r.get('store_name') or '')
            q = float(r.get('sku_count') or 0)
            a = float(r.get('selling_price_amt') or 0)
            cell = per.setdefault(name, [0.0, 0.0])
            cell[0] += q; cell[1] += a
            tot_q += q; tot_a += a; n += 1
        if stop or len(lst) < 500:
            break
        page += 1
    return per, round(tot_q, 2), round(tot_a, 2), n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', default=None, help='默认今天')
    ap.add_argument('--out-dir', default=OUT_DIR)
    ap.add_argument('--skus', nargs='*', default=None, help='重点单品货号，默认牛奶营行 Top2')
    a = ap.parse_args()

    now = datetime.datetime.now()
    today = a.date or now.date().isoformat()
    yday = (datetime.date.fromisoformat(today) - datetime.timedelta(days=1)).isoformat()
    mon = today[:7]

    conf = E.load_conf()
    erp = E.Erp(E.login(conf), conf=conf)

    print('拉取今日实时时段（%s）…' % today)
    ht = fetch_hourly(erp, today)
    print('拉取昨日时段（%s）…' % yday)
    hy = fetch_hourly(erp, yday)
    print('拉取充值（自助分析59，今日+昨日）…')
    try:
        chg_t = fetch_recharge(erp, today)
        chg_y = fetch_recharge(erp, yday)
    except Exception as e:
        print('⚠️ 充值数据拉取失败（不影响销售部分）：%s' % str(e)[:150])
        chg_t, chg_y = {}, {}
    if not ht:
        print('⚠️ 今日暂无数据（可能 ERP 尚未生成），退出')
        return

    cutoff = max(max(hs) for hs in ht.values())
    hours_covered = sorted({h for hs in ht.values() for h in hs})

    # 任务配置
    tpath = os.path.join(PROJ, 'task_config', 'targets-%s.json' % mon)
    cfg = json.load(open(tpath, encoding='utf-8'))
    stores = cfg['stores']                      # {标准名: {target, area, sprint}}
    sprint_ratio = None
    mt, ms = cfg['month_target'], cfg['month_sprint_target']

    # ── 门店级计算 ──
    cur = cum_to(ht, cutoff)
    yst = cum_to(hy, cutoff) if hy else {}
    yst_all = {s: sum(hs.values()) for s, hs in hy.items()} if hy else {}

    rows = []
    for name, st in stores.items():
        tgt, spt = st['target'], st.get('sprint') or st['target']
        dt, ds = tgt / DAYS_IN_MONTH, spt / DAYS_IN_MONTH
        c = cur.get(name, 0.0)
        yc = yst.get(name, 0.0)
        y_all = yst_all.get(name, 0.0)
        y_share = (yc / y_all) if y_all else None           # 昨日同时段占比
        est = c / y_share if (y_share and y_share > 0.03) else (c / ((cutoff + 1) / 24) if c else 0)
        comp = c / dt * 100 if dt else 0
        comp_s = c / ds * 100 if ds else 0
        yoy = (c / yc - 1) * 100 if yc else None
        last_h = ht.get(name, {}).get(cutoff, 0.0)
        chg = chg_t.get(name, [0.0, 0.0])[1]
        chg_rate = chg / (c + chg) * 100 if (c + chg) else 0
        rows.append(dict(name=name, area=st['area'], tgt=tgt, dt=round(dt, 2),
                         cur=round(c, 2), comp=round(comp, 2), comp_s=round(comp_s, 2),
                         yst=round(yc, 2), yoy=round(yoy, 2) if yoy is not None else None,
                         est=round(est, 2), last=round(last_h, 2), ds=round(ds, 2),
                         chg=round(chg, 2), chg_rate=round(chg_rate, 2),
                         hourly={str(h): round(ht[name][h], 2) for h in sorted(ht.get(name, {}))} if name in ht else {}))

    rows.sort(key=lambda r: r['comp'])                      # 完成率升序 = 最差在前
    # 补充：ERP 有销售但不在任务表的店（防漏）
    extra = set(cur) - set(stores)
    if extra:
        print('⚠️ 任务表外有销售的门店:', {k: round(cur[k], 2) for k in extra})

    # ── 区域级 ──
    areas = {}
    for r in rows:
        A = areas.setdefault(r['area'], dict(cur=0, dt=0, ds=0, est=0, n=0))
        A['cur'] += r['cur']; A['dt'] += r['dt']; A['ds'] += r['ds']; A['est'] += r['est']; A['n'] += 1
    y_area = {}
    for name, st in stores.items():
        y_area.setdefault(st['area'], dict(cum=0, all=0))
        y_area[st['area']]['cum'] += yst.get(name, 0.0)
        y_area[st['area']]['all'] += yst_all.get(name, 0.0)
    for an, A in areas.items():
        ya = y_area.get(an, dict(cum=0, all=0))
        ysh = (ya['cum'] / ya['all']) if ya['all'] else None
        A['comp'] = A['cur'] / A['dt'] * 100 if A['dt'] else 0
        A['yshare'] = ysh * 100 if ysh is not None else None
        A['yoy'] = (A['cur'] / ya['cum'] - 1) * 100 if ya['cum'] else None
        A['est'] = A['cur'] / ysh if (ysh and ysh > 0.03) else A['est']
        A['n'] = sum(1 for r in rows if r['area'] == an)
        A['psd'] = round(A['cur'] / A['n'], 2) if A['n'] else 0   # PSD：区域店均今日实收
        A['chg'] = round(sum(r['chg'] for r in rows if r['area'] == an), 2)
        A['chg_rate'] = round(A['chg'] / (A['cur'] + A['chg']) * 100, 2) if (A['cur'] + A['chg']) else 0

    # ── 全盘逐小时 ──
    hour_tot = {}
    for hs in ht.values():
        for h, v in hs.items():
            hour_tot[h] = hour_tot.get(h, 0.0) + v
    hour_tot = {h: round(v, 2) for h, v in sorted(hour_tot.items())}
    cum_series, run = [], 0.0
    day_task_all = sum(r['dt'] for r in rows)
    for h in sorted(hour_tot):
        run += hour_tot[h]
        cum_series.append(dict(h=h, amt=hour_tot[h], cum=round(run, 2),
                               comp=round(run / day_task_all * 100, 2)))

    T_cur = round(sum(r['cur'] for r in rows), 2)
    T_dt = round(day_task_all, 2)
    T_ds = round(T_dt * ms / mt, 2)
    T_comp = T_cur / T_dt * 100 if T_dt else 0
    time_prog = (cutoff + 1) / 24 * 100
    ya_all = sum(yst_all.values()); ya_cum = sum(yst.values())
    T_yoy = (T_cur / ya_cum - 1) * 100 if ya_cum else None
    T_est = T_cur / (ya_cum / ya_all) if (ya_all and ya_cum / ya_all > 0.03) else T_cur / ((cutoff + 1) / 24)
    yshare_pct = (ya_cum / ya_all * 100) if ya_all else 0.0

    # ── 充值汇总 ──
    T_chg = round(sum(r['chg'] for r in rows), 2)
    T_chg_rate = round(T_chg / (T_cur + T_chg) * 100, 2) if (T_cur + T_chg) else 0
    T_chg_y = round(sum(v[1] for v in chg_y.values()), 2)
    T_chg_yoy = round((T_chg / T_chg_y - 1) * 100, 2) if T_chg_y else None
    chg_extra = set(chg_t) - {r['name'] for r in rows}
    if chg_extra:
        print('⚠️ 任务表外有充值的门店:', {k: chg_t[k][1] for k in chg_extra})

    # ── 重点单品（实时逐单）──
    sku_nos = a.skus or [s['no'] for s in DEFAULT_SKUS]
    sku_meta = {s['no']: s for s in DEFAULT_SKUS}
    skus_out = []
    for no in sku_nos:
        try:
            st_t, qt, at, ords = fetch_sku_sales(erp, today, no)
            hhmm = now.strftime('%H:%M')
            st_y, qy, ay, ords_y = fetch_sku_sales(erp, yday, no, until_hhmm=hhmm)
            st_y_full, qy_full, ay_full, ords_y_full = fetch_sku_sales(erp, yday, no)
        except Exception as e:
            print('⚠️ 单品 %s 拉取失败: %s' % (no, str(e)[:120]))
            continue
        rank = sorted(st_t.items(), key=lambda kv: -kv[1][0])
        mult = sku_meta.get(no, {}).get('mult', 1)
        nm = sku_meta.get(no, {}).get('name', no)
        rank_out = [dict(store=k, qty=round(v[0], 2), qty_b=round(v[0] * mult, 2), amt=round(v[1], 2),
                         share=round(v[0] / qt * 100, 2) if qt else 0) for k, v in rank]
        skus_out.append(dict(
            no=no, name=nm, mult=mult,
            qty=round(qt, 2), qty_b=round(qt * mult, 2), amt=round(at, 2), orders=ords,
            y_qty=round(qy, 2), y_qty_b=round(qy * mult, 2), y_amt=round(ay, 2), y_orders=ords_y,
            y_qty_full=round(qy_full, 2), y_qty_full_b=round(qy_full * mult, 2),
            yoy=round((qt / qy - 1) * 100, 2) if qy else None,
            rank=rank_out, n_stores=len(rank_out)))
        print('  📦 %s 今日 %s 瓶（%s 份）/ 实收 ¥%s（昨日同时刻 %s 瓶 / 全天 %s 瓶）门店数 %d' % (
            nm, qt * mult, qt, f"{at:,.0f}", qy * mult, qy_full * mult, len(rank_out)))

    # ── 单品合并（正装+预售折瓶合计）+ 按区域分类算 PSD ──
    sku_merged = None
    if skus_out:
        per_store = {}
        t_b = t_a = t_y_b = t_yf_b = t_ords = 0.0
        for s in skus_out:
            for r in s['rank']:
                cell = per_store.setdefault(r['store'], [0.0, 0.0])
                cell[0] += r['qty_b']; cell[1] += r['amt']
            t_b += s['qty_b']; t_a += s['amt']
            t_y_b += s['y_qty_b']; t_yf_b += s.get('y_qty_full_b', 0); t_ords += s['orders']
        area_map = {r['name']: r['area'] for r in rows}
        regions = {}
        for st, v in per_store.items():
            ar = area_map.get(st, '未知')
            R = regions.setdefault(ar, dict(qty=0.0, amt=0.0, shops=0))
            R['qty'] += v[0]; R['amt'] += v[1]; R['shops'] += 1
        for ar, R in regions.items():
            n_area = sum(1 for r in rows if r['area'] == ar)
            R['n_area'] = n_area
            R['psd'] = round(R['qty'] / n_area, 2) if n_area else 0   # 店均瓶数（含未售卖门店）
            R['qty'] = round(R['qty'], 2); R['amt'] = round(R['amt'], 2)
        m_rank = sorted(per_store.items(), key=lambda kv: -kv[1][0])
        sku_merged = dict(
            name='牛奶营行鲜牛奶（正装+预售，折瓶合并）',
            qty_b=round(t_b, 2), amt=round(t_a, 2), orders=t_ords,
            y_qty_b=round(t_y_b, 2), y_qty_full_b=round(t_yf_b, 2),
            yoy=round((t_b / t_y_b - 1) * 100, 2) if t_y_b else None,
            rank=[dict(store=k, qty_b=round(v[0], 2), amt=round(v[1], 2),
                       share=round(v[0] / t_b * 100, 2) if t_b else 0) for k, v in m_rank],
            n_stores=len(m_rank), regions=regions,
            parts=[dict(name=s['name'], no=s['no'], qty_b=s['qty_b'], amt=s['amt']) for s in skus_out])
        print('  📦 合计 %s：今日 %s 瓶 / 实收 ¥%s（昨日同时刻 %s 瓶，同比 %s）区域 PSD：%s' % (
            sku_merged['name'], sku_merged['qty_b'], f"{t_a:,.0f}", sku_merged['y_qty_b'],
            ('%+.1f%%' % sku_merged['yoy']) if sku_merged['yoy'] is not None else '--',
            ' / '.join('%s %s瓶/店' % (ar, R['psd']) for ar, R in sorted(regions.items(), key=lambda kv: -kv[1]['psd']))))

    data = dict(
        generated=now.strftime('%Y-%m-%d %H:%M:%S'), date=today, cutoff=cutoff,
        days=DAYS_IN_MONTH, month_target=mt, month_sprint=ms,
        total=dict(cur=T_cur, dt=T_dt, ds=T_ds, comp=round(T_comp, 2),
                   comp_s=round(T_cur / T_ds * 100, 2) if T_ds else 0,
                   time_prog=round(time_prog, 2), yshare=round(yshare_pct, 2),
                   yoy=round(T_yoy, 2) if T_yoy is not None else None,
                   est=round(T_est, 2), yst=round(ya_cum, 2),
                   chg=T_chg, chg_rate=T_chg_rate, chg_y=T_chg_y,
                   chg_yoy=round(T_chg_yoy, 2) if T_chg_yoy is not None else None),
        areas={k: {kk: (round(vv, 2) if isinstance(vv, float) else vv) for kk, vv in v.items()} for k, v in areas.items()},
        stores=rows, hour_tot=hour_tot, cum_series=cum_series, hours=hours_covered,
        skus=skus_out, sku_merged=sku_merged, compare_date=yday,
    )

    os.makedirs(a.out_dir, exist_ok=True)
    html = build_html(data)
    p1 = os.path.join(a.out_dir, '门店实时跟进_%s.html' % today)
    p2 = os.path.join(a.out_dir, '门店实时跟进_最新.html')
    for p in (p1, p2):
        io.open(p, 'w', encoding='utf-8').write(html)
    print('✅ 输出 →', p1)
    print('✅ 输出 →', p2)

    # ── 控制台摘要（结论先行）──
    print('\n========== 实时跟进摘要（截至 %02d:00）==========' % cutoff)
    print('全盘今日 ¥%s ÷ 日任务 ¥%s = %.2f%%（时间进度 %.1f%% / 昨日同期节奏 %.1f%%，%s %.1f pp）'
          % (f"{T_cur:,.0f}", f"{T_dt:,.0f}", T_comp, time_prog, yshare_pct,
             '领先' if T_comp >= yshare_pct else '落后', abs(T_comp - yshare_pct)))
    if T_yoy is not None:
        print('同比昨日同期：%+.2f%%' % T_yoy)
    print('预计全天 ≈ ¥%s（基础 %.1f%% / 冲刺 %.1f%%）'
          % (f"{T_est:,.0f}", T_est / T_dt * 100 if T_dt else 0, T_est / T_ds * 100 if T_ds else 0))
    print('充值（实时）：今日到账 ¥%s，储值占比 %.2f%%；昨日全天 ¥%s（同比 %s，口径=今日累计vs昨日全天）'
          % (f"{T_chg:,.0f}", T_chg_rate, f"{T_chg_y:,.0f}",
             ('%+.1f%%' % T_chg_yoy) if T_chg_yoy is not None else '--'))
    print('\n【区域】区域 今日实收 日任务 完成率 同比 PSD(店均)')
    for an, A in sorted(areas.items(), key=lambda kv: -kv[1]['comp']):
        print('  %-5s %12s %12s %7.2f%% %+7.2f%% %10s' % (
            an, f"{A['cur']:,.0f}", f"{A['dt']:,.0f}", A['comp'],
            A['yoy'] if A['yoy'] is not None else 0, f"{A['psd']:,.0f}"))
    print('\n【后腿店 TOP8（完成率最低）】')
    for r in rows[:8]:
        print('  %-14s %-5s 实收 %10.2f 完成率 %6.2f%% 同比 %s' % (
            r['name'], r['area'], r['cur'], r['comp'],
            ('%+.1f%%' % r['yoy']) if r['yoy'] is not None else '--'))
    if skus_out:
        print('\n【重点单品（实时）】')
        for s in skus_out:
            print('  %s(%s): 今日 %s 瓶 / 实收 ¥%s / %s 单；昨日同时刻 %s 瓶（同比 %s）/ 全天 %s 瓶' % (
                s['name'], s['no'], s['qty_b'], f"{s['amt']:,.0f}", s['orders'], s['y_qty_b'],
                ('%+.1f%%' % s['yoy']) if s['yoy'] is not None else '--', s.get('y_qty_full_b', 0)))
            for r in s['rank'][:5]:
                print('    TOP: %-14s %6.0f 瓶 实收 %9.2f (%.1f%%)' % (r['store'], r['qty_b'], r['amt'], r['share']))
            if len(s['rank']) > 5:
                for r in s['rank'][-3:]:
                    print('    尾部: %-14s %6.0f 瓶 实收 %9.2f' % (r['store'], r['qty_b'], r['amt']))


def st_color(comp):
    return 'g' if comp >= 100 else ('y' if comp >= 90 else 'r')


def build_html(d):
    import html as H
    esc = lambda s: H.escape(str(s))
    T = d['total']
    ahead = T['comp'] >= T['time_prog']
    # 状态色
    def comp_cls(c):
        return 'g' if c >= 100 else ('y' if c >= 90 else 'r')
    def yoy_html(v):
        if v is None: return '<span class="muted">--</span>'
        cls = 'up' if v >= 0 else 'down'
        arrow = '▲' if v >= 0 else '▼'
        return '<span class="%s">%s%.2f%%</span>' % (cls, arrow, v)

    area_rows = ''
    amap = {'一区': '🔵', '二区': '🟢', '三区': '🟩', '四区': '🔴', '新增门店': '⚪'}
    def st_label(c):
        return ('超级完成', 'g') if c >= 100 else (('距离完成', 'y') if c >= 90 else ('需关注', 'r'))
    for rank_i, (an, A) in enumerate(sorted(d['areas'].items(), key=lambda kv: -kv[1]['comp']), 1):
        ys = A.get('yshare')
        gap = (A['comp'] - ys) if ys is not None else (A['comp'] - T['time_prog'])
        ref = ('昨日节奏' if ys is not None else '时间进度')
        badge = comp_cls(A['comp'])
        stl, stc = st_label(A['comp'])
        area_rows += ('<tr><td>%d</td><td>%s %s</td><td class="r">%d</td><td class="r">%s</td><td class="r">%s</td>'
                      '<td class="r"><span class="badge %s">%.2f%%</span></td>'
                      '<td class="r">vs %s %+.1f pp</td><td class="r">%s</td><td class="r"><b>%s</b></td>'
                      '<td class="r">%s</td><td class="r">%.2f%%</td>'
                      '<td class="r">%s</td><td><span class="badge %s">%s</span></td></tr>') % (
            rank_i, amap.get(an, ''), esc(an), A['n'], f"{A['cur']:,.0f}", f"{A['dt']:,.0f}",
            badge, A['comp'], ref, gap, yoy_html(A.get('yoy')), f"{A.get('psd', 0):,.0f}",
            f"{A.get('chg', 0):,.0f}", A.get('chg_rate', 0),
            f"{A['est']:,.0f}", stc, stl)

    # 区域 PSD 排名条（参照达成看板「店铺均值」图）
    psd_sorted = sorted(d['areas'].items(), key=lambda kv: -kv[1].get('psd', 0))
    psd_mx = max([v.get('psd', 0) for _, v in psd_sorted] or [1]) or 1
    psd_bars = ''
    for an, A in psd_sorted:
        w = A.get('psd', 0) / psd_mx * 100
        psd_bars += ('<div class="bar-row"><span class="bar-l psd-l">%s</span>'
                     '<div class="bar-track"><div class="bar-fill bar-warm" style="width:%.1f%%"></div></div>'
                     '<span class="bar-v">%s</span></div>') % (esc(an), w, f"{A.get('psd', 0):,.0f}")

    # 四张区域条形图（达成率 / PSD / 同比 / 预计全天基础率）
    def vbars(pairs, colors, fmt):
        mx = max([abs(v) for _, v in pairs] or [1]) or 1
        out = ''
        for label, v in pairs:
            w = abs(v) / mx * 100
            c = colors(v)
            out += ('<div class="bar-row"><span class="bar-l psd-l">%s</span>'
                    '<div class="bar-track"><div class="bar-fill %s" style="width:%.1f%%"></div></div>'
                    '<span class="bar-v">%s</span></div>') % (esc(label), c, w, fmt % v)
        return out
    area_sorted = sorted(d['areas'].items(), key=lambda kv: -kv[1]['comp'])
    rate_bars = vbars([(k, v['comp']) for k, v in area_sorted],
                      lambda v: 'bar-hot' if v >= 100 else ('bar-warm' if v >= 90 else 'bar-cool'), '%.1f%%')
    yoy_pairs = [(k, v['yoy']) for k, v in area_sorted if v.get('yoy') is not None]
    yoy_bars = vbars(yoy_pairs, lambda v: 'bar-up' if v >= 0 else 'bar-down', '%+.1f%%')
    est_pairs = [(k, (v['est'] / v['dt'] * 100) if v['dt'] else 0) for k, v in area_sorted]
    est_bars = vbars(est_pairs, lambda v: 'bar-hot' if v >= 100 else ('bar-warm' if v >= 90 else 'bar-cool'), '%.1f%%')

    # 今日达成 TOP3 区域卡（参照达成看板头部）
    top3_html = ''
    top3_cls = ['t3-first', 't3-second', 't3-third']
    for i, (an, A) in enumerate(area_sorted[:3]):
        stl, stc = st_label(A['comp'])
        top3_html += ('<div class="t3 %s"><div class="t3-band">No.%d · %s <span class="badge %s">%s</span></div>'
                      '<div class="t3-body">'
                      '<div class="t3-row"><span>门店数</span><b>%d 家</b></div>'
                      '<div class="t3-row"><span>今日达成率</span><b class="big">%.2f%%</b></div>'
                      '<div class="t3-row"><span>同比昨日同期</span>%s</div>'
                      '<div class="t3-row"><span>PSD（店均）</span><b>¥%s</b></div>'
                      '<div class="t3-row"><span>今日实收</span><b>¥%s</b></div>'
                      '<div class="t3-row"><span>日任务</span><b>¥%s</b></div>'
                      '</div></div>') % (
            top3_cls[i], i + 1, esc(an), stc, stl, A['n'], A['comp'],
            yoy_html(A.get('yoy')), f"{A.get('psd', 0):,.0f}", f"{A['cur']:,.0f}", f"{A['dt']:,.0f}")

    # 各区域门店明细（独立模块，按区域分组卡）
    grp_html = ''
    for an, A in area_sorted:
        stl, stc = st_label(A['comp'])
        grp_rows = ''
        for r in sorted([x for x in d['stores'] if x['area'] == an], key=lambda x: -x['comp']):
            rb = comp_cls(r['comp'])
            rsl, rsc = st_label(r['comp'])
            grp_rows += ('<tr><td>%s</td><td class="r">%s</td><td class="r">%s</td>'
                         '<td class="r"><span class="badge %s">%.2f%%</span></td><td class="r">%s</td>'
                         '<td class="r chg">%s</td><td class="r">%s</td><td class="r">%s</td>'
                         '<td><span class="badge %s">%s</span></td></tr>') % (
                esc(r['name'].replace('济南', '').replace('店', '')), f"{r['cur']:,.0f}", f"{r['dt']:,.0f}",
                rb, r['comp'], yoy_html(r['yoy']),
                ('<b>%s</b>' % f"{r['chg']:,.0f}") if r['chg'] else '—',
                f"{r['last']:,.0f}", f"{r['est']:,.0f}", rsc, rsl)
        grp_html += ('<div class="grp-card"><div class="grp-head">'
                     '<b>%s</b><span class="muted">门店数 %d · 达成 <b>%.2f%%</b> %s · PSD ¥%s · 同比 %s · 充值 ¥%s（占比 %.1f%%）</span></div>'
                     '<table><thead><tr><th>门店</th><th class="r">今日实收</th><th class="r">日任务</th>'
                     '<th class="r">完成率</th><th class="r">同比</th><th class="r">充值到账</th>'
                     '<th class="r">最新整点</th>'
                     '<th class="r">预计全天</th><th>状态</th></tr></thead>'
                     '<tbody>%s</tbody></table></div>') % (
            esc(an), A['n'], A['comp'], ('<span class="badge %s">%s</span>' % (stc, stl)),
            f"{A.get('psd', 0):,.0f}", yoy_html(A.get('yoy')),
            f"{A.get('chg', 0):,.0f}", A.get('chg_rate', 0), grp_rows)

    store_rows = ''
    for r in d['stores']:
        badge = comp_cls(r['comp'])
        stl, stc = st_label(r['comp'])
        chg_cls = 'hl-good' if r['chg'] > 0 else 'muted'
        store_rows += ('<tr data-area="%s"><td>%s</td><td>%s</td><td class="r">%s</td>'
                       '<td class="r">%s</td><td class="r"><span class="badge %s">%.2f%%</span></td>'
                       '<td class="r">%s</td><td class="r chg">%s</td><td class="r">%.1f%%</td>'
                       '<td class="r">%s</td><td class="r">%s</td>'
                       '<td><span class="badge %s">%s</span></td></tr>') % (
            esc(r['area']), esc(r['name']), esc(r['area']), f"{r['cur']:,.0f}",
            f"{r['dt']:,.0f}", badge, r['comp'], yoy_html(r['yoy']),
            ('<b>%s</b>' % f"{r['chg']:,.0f}") if r['chg'] else '—', r['chg_rate'],
            f"{r['last']:,.0f}", f"{r['est']:,.0f}", stc, stl)

    # 重点单品板块（合并卡：正装+预售折瓶合计 + 区域分类 PSD + 门店排名）
    sku_html = ''
    M = d.get('sku_merged')
    if M:
        parts_txt = ' ＋ '.join('%s %s瓶/¥%s' % (p['name'].replace('牛奶营行', ''), f"{p['qty_b']:,.0f}", f"{p['amt']:,.0f}") for p in M['parts'])
        # 区域分类 PSD 表
        reg_rows = ''
        for ar, R in sorted(M['regions'].items(), key=lambda kv: -kv[1]['psd']):
            reg_rows += ('<tr><td>%s</td><td class="r"><b>%s</b></td><td class="r">%s</td>'
                         '<td class="r">%d</td><td class="r">%d</td><td class="r"><span class="badge y">%.2f</span></td></tr>') % (
                esc(ar), f"{R['qty']:,.0f}", f"{R['amt']:,.0f}", R['shops'], R['n_area'], R['psd'])
        # 门店排名 TOP12
        rows_html = ''
        for i, r in enumerate(M['rank'][:12], 1):
            rows_html += ('<tr><td>%d</td><td>%s</td><td class="r"><b>%s</b></td>'
                          '<td class="r">%s</td><td class="r">%.1f%%</td></tr>') % (
                i, esc(r['store'].replace('济南', '').replace('店', '')), f"{r['qty_b']:,.0f}",
                f"{r['amt']:,.0f}", r['share'])
        other_n = M['n_stores'] - min(12, M['n_stores'])
        if other_n > 0:
            rows_html += '<tr><td class="muted" colspan="5">…另有 %d 家门店有销售</td></tr>' % other_n
        sku_html = ('<div class="sku-card"><div class="sku-head"><b>📦 %s</b></div>'
                     '<div class="sku-kpis">今日合计 <b>%s 瓶</b>（%s）｜ 实收 <b>¥%s</b> ｜ %s 单 ｜ '
                     '昨日同时刻 %s 瓶 %s ｜ 昨日全天 %s 瓶 ｜ 有销门店 %s 家</div>'
                     '<div class="two-col">'
                     '<div><h2 style="font-size:13.5px">区域分类 PSD（瓶均 = 区域总瓶数 ÷ 区域门店数，含未售门店）</h2>'
                     '<table><thead><tr><th>区域</th><th class="r">总瓶数</th><th class="r">实收</th>'
                     '<th class="r">有销门店</th><th class="r">区域门店</th><th class="r">PSD（瓶/店）</th></tr></thead>'
                     '<tbody>%s</tbody></table></div>'
                     '<div><h2 style="font-size:13.5px">门店销量排名 TOP12（瓶）</h2>'
                     '<table><thead><tr><th>#</th><th>门店</th><th class="r">今日销量（瓶）</th>'
                     '<th class="r">实收</th><th class="r">占全盘</th></tr></thead>'
                     '<tbody>%s</tbody></table></div>'
                     '</div></div>') % (
            esc(M['name']), f"{M['qty_b']:,.0f}", parts_txt, f"{M['amt']:,.0f}", M['orders'],
            f"{M['y_qty_b']:,.0f}", yoy_html(M['yoy']), f"{M['y_qty_full_b']:,.0f}", M['n_stores'],
            reg_rows, rows_html)

    T_est_base = T['est'] / T['dt'] * 100 if T['dt'] else 0
    T_est_sprint = T['est'] / T['ds'] * 100 if T['ds'] else 0
    worst = d['stores'][0]['name'] if d['stores'] else ''
    best = max(d['stores'], key=lambda r: r['comp'])['name'] if d['stores'] else ''
    ys = T.get('yshare')
    vs_ref = ('昨日节奏' if ys is not None else '时间进度')
    ref_val = ys if ys is not None else T['time_prog']
    vs_gap = T['comp'] - ref_val

    # 亮点与风险（参照达成看板「亮点与风险」卡）
    al = list(d['areas'].items())
    hl = ''
    def hl_card(title, good, risk):
        return ('<div class="hl"><div class="h">%s</div>'
                '<div>✅ 优势：<span class="good">%s</span></div>'
                '<div>⚠️ 风险：<span class="risk">%s</span></div></div>') % (title, good, risk)
    if al:
        a_best = max(al, key=lambda kv: kv[1]['comp']); a_worst = min(al, key=lambda kv: kv[1]['comp'])
        p_best = max(al, key=lambda kv: kv[1].get('psd', 0)); p_worst = min(al, key=lambda kv: kv[1].get('psd', 0))
        yl = [(k, v) for k, v in al if v.get('yoy') is not None]
        y_best = max(yl, key=lambda kv: kv[1]['yoy']) if yl else None
        y_worst = min(yl, key=lambda kv: kv[1]['yoy']) if yl else None
        s_best = max(d['stores'], key=lambda r: r['comp']); s_worst = d['stores'][0]
        hl += hl_card('今日达成率',
                      '%s %.1f%%' % (a_best[0], a_best[1]['comp']),
                      '%s %.1f%%' % (a_worst[0], a_worst[1]['comp']))
        hl += hl_card('PSD（店均实收）',
                      '%s ¥%s' % (p_best[0], f"{p_best[1].get('psd', 0):,.0f}"),
                      '%s ¥%s' % (p_worst[0], f"{p_worst[1].get('psd', 0):,.0f}"))
        if y_best and y_worst:
            hl += hl_card('同比昨日同期',
                          '%s %+.1f%%' % (y_best[0], y_best[1]['yoy']),
                          '%s %+.1f%%' % (y_worst[0], y_worst[1]['yoy']))
        hl += hl_card('门店个体',
                      '%s %.1f%%' % (s_best['name'], s_best['comp']),
                      '%s %.1f%%' % (s_worst['name'], s_worst['comp']))
        # 充值卡：到账最高区 vs 占比最低区
        cl = [(k, v) for k, v in al if v.get('chg', 0) > 0]
        if cl:
            c_amt = max(cl, key=lambda kv: kv[1]['chg'])
            c_rate_lo = min(al, key=lambda kv: kv[1].get('chg_rate', 0))
            hl += hl_card('充值到账',
                          '%s ¥%s' % (c_amt[0], f"{c_amt[1]['chg']:,.0f}"),
                          '%s 占比 %.1f%%' % (c_rate_lo[0], c_rate_lo[1].get('chg_rate', 0)))

    tokens = dict(
        gen=esc(d['generated']), date=d['date'], cutoff='%02d' % d['cutoff'],
        cur=f"{T['cur']:,.0f}", dt=f"{T['dt']:,.0f}", ds=f"{T['ds']:,.0f}",
        comp='%.2f' % T['comp'], comp_s='%.2f' % T['comp_s'],
        tp='%.1f' % T['time_prog'], ys='%.1f' % ref_val, ref=vs_ref,
        vs_gap_txt=('领先' if vs_gap >= 0 else '落后'), vs_gap_cls=('ok' if vs_gap >= 0 else 'bad'),
        vs_gap='%.1f' % abs(vs_gap),
        ahead_txt=('领先' if ahead else '落后'), ahead_cls=('ok' if ahead else 'bad'),
        yoy=yoy_html(T['yoy']), est=f"{T['est']:,.0f}",
        est_base='%.1f' % T_est_base, est_sprint='%.1f' % T_est_sprint,
        area_rows=area_rows, store_rows=store_rows, psd_bars=psd_bars, hl_cards=hl,
        top3_html=top3_html, rate_bars=rate_bars, yoy_bars=yoy_bars, est_bars=est_bars,
        grp_html=grp_html,
        sku_html=sku_html,
        psd_all='%s' % (f"{T['cur'] / len(d['stores']):,.0f}" if d['stores'] else '0'),
        chg=f"{T.get('chg', 0):,.0f}", chg_rate='%.2f' % T.get('chg_rate', 0),
        chg_y=f"{T.get('chg_y', 0):,.0f}",
        chg_yoy=yoy_html(T.get('chg_yoy')) if T.get('chg_yoy') is not None else '<span class="muted">--</span>',
        hours_span='00时 ~ %02d时' % d['cutoff'], n=len(d['stores']),
        worst=esc(worst), best=esc(best), cmp_date=d['compare_date'],
        data_json=json.dumps(d, ensure_ascii=False, separators=(',', ':')),
    )
    html = HTML_TPL
    for k, v in tokens.items():
        html = html.replace('__%s__' % k.upper(), str(v))
    return html


HTML_TPL = r'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>折扣牛·济南 区域今日实时达成看板 · __DATE__</title>
<style>
:root{--bg:#f5f7fa;--card:#fff;--ink:#1f2937;--muted:#6b7280;--line:#e5e7eb;
--g:#16a34a;--y:#d97706;--r:#dc2626;--up:#dc2626;--down:#16a34a;--blue:#1f3864;
--orange:#f97316}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:14px/1.6 "Microsoft YaHei",system-ui,sans-serif;padding:16px}
.wrap{max-width:1240px;margin:0 auto}
.banner{background:linear-gradient(100deg,#f97316,#fb923c 55%,#fdba74);border-radius:12px;
padding:18px 22px;color:#fff;margin-bottom:14px}
.banner h1{font-size:21px;margin:0 0 4px;color:#fff}
.banner .meta{font-size:12.5px;opacity:.92}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;
padding:14px 16px;margin-bottom:14px}
.kpis{display:flex;gap:10px;flex-wrap:wrap}
.kpi{flex:1 1 140px;border:1px solid var(--line);border-radius:8px;padding:10px 12px;background:#fafbfd}
.kpi .t{font-size:12px;color:var(--muted)}
.kpi .v{font-size:20px;font-weight:700;margin-top:2px}
.kpi .s{font-size:12px;color:var(--muted)}
.verdict{border-left:4px solid var(--orange);padding:8px 12px;background:#fff7ed;border-radius:0 8px 8px 0;margin-bottom:14px;font-size:13.5px}
.verdict b.ok{color:var(--g)} .verdict b.bad{color:var(--r)}
table{width:100%;border-collapse:collapse;font-size:13px}
th{font-size:12px;color:var(--muted);text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);white-space:nowrap}
th.sortable{cursor:pointer}th.sortable:hover{color:var(--orange)}
td{padding:6px 8px;border-bottom:1px solid #f0f1f3;white-space:nowrap}
td.r,th.r{text-align:right}
.badge{display:inline-block;padding:1px 8px;border-radius:10px;font-weight:700;font-size:12.5px}
.badge.g{background:#dcfce7;color:#15803d}.badge.y{background:#fef3c7;color:#b45309}.badge.r{background:#fee2e2;color:#b91c1c}
.up{color:var(--up);font-weight:600}.down{color:var(--down);font-weight:600}.muted{color:var(--muted)}
/* TOP3 卡 */
.t3-grid{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:14px}
.t3{flex:1 1 300px;border-radius:10px;overflow:hidden;background:var(--card);border:1px solid var(--line)}
.t3-band{padding:9px 14px;font-weight:700;color:#fff;font-size:14px}
.t3-first .t3-band{background:linear-gradient(90deg,#f97316,#fb923c)}
.t3-second .t3-band{background:linear-gradient(90deg,#3b82f6,#60a5fa)}
.t3-third .t3-band{background:linear-gradient(90deg,#10b981,#34d399)}
.t3-body{padding:10px 14px}
.t3-row{display:flex;justify-content:space-between;font-size:13px;padding:3px 0}
.t3-row b.big{font-size:17px}
/* 条形图 */
.bar-row{display:flex;align-items:center;gap:8px;margin:4px 0}
.bar-l{width:44px;font-size:12px;color:var(--muted)}
.bar-l.psd-l{width:64px}
.bar-track{flex:1;background:#eef1f5;border-radius:4px;height:14px;overflow:hidden}
.bar-fill{height:100%;border-radius:4px}
.bar-hot{background:linear-gradient(90deg,#ef4444,#f87171)}
.bar-warm{background:linear-gradient(90deg,#f97316,#fbbf24)}
.bar-cool{background:linear-gradient(90deg,#9ca3af,#d1d5db)}
.bar-up{background:linear-gradient(90deg,#3b82f6,#60a5fa)}
.bar-down{background:linear-gradient(90deg,#10b981,#34d399)}
.bar-v{width:80px;text-align:right;font-size:12px;font-variant-numeric:tabular-nums}
.charts{display:flex;gap:24px;flex-wrap:wrap}
.charts>div{flex:1 1 260px;min-width:240px}
/* 亮点与风险 */
.hl-grid{display:flex;gap:10px;flex-wrap:wrap}
.hl{flex:1 1 220px;border:1px solid var(--line);border-radius:8px;padding:10px 12px;background:#fafbfd}
.hl .h{font-size:12px;color:var(--muted);margin-bottom:6px}
.hl .good{color:var(--g);font-weight:700}.hl .risk{color:var(--r);font-weight:700}
/* 单品卡 */
.sku-card{border:1px solid var(--line);border-radius:8px;padding:12px 14px;background:#fafbfd}
.sku-head{font-size:14.5px;margin-bottom:4px}
.sku-kpis{font-size:13px;color:var(--ink);margin-bottom:8px}
/* 区域分组卡 */
.grp-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(660px,1fr));gap:14px}
.grp-card{min-width:0;border:1px solid var(--line);border-radius:10px;padding:12px 14px;background:#fffdf9;overflow-x:auto}
.grp-head{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-bottom:8px;border-bottom:1px solid var(--line);padding-bottom:6px}
.grp-head b{font-size:14.5px;color:var(--orange)}
.grp-head .muted{font-size:12px}
.grp-card table{width:100%;min-width:620px}
.grp-card th,.grp-card td{white-space:nowrap}
@media (max-width:700px){.grp-grid{grid-template-columns:1fr}}
h2{font-size:15px;margin:0 0 10px;color:var(--blue)}
.note{font-size:12px;color:var(--muted);margin-top:8px}
.filter{margin-bottom:8px}
.filter button{border:1px solid var(--line);background:#fff;border-radius:14px;padding:2px 12px;margin-right:6px;cursor:pointer;font-size:12.5px}
.filter button.on{background:var(--orange);color:#fff;border-color:var(--orange)}
.tbl-scroll{overflow-x:auto}
.two-col{display:flex;gap:24px;flex-wrap:wrap;margin-top:14px}
.two-col>div{flex:1 1 380px;min-width:320px;overflow-x:auto}
td.chg{color:#b45309;font-weight:600}
@media print{.filter{display:none}}
</style>
</head>
<body>
<div class="wrap">
  <div class="banner">
    <h1>折扣牛·济南 区域今日实时达成看板（盘中）</h1>
    <div class="meta">数据日期：__DATE__（今日实时，截至 __CUTOFF__:00）｜ 门店数：__N__ 家 ｜ 生成时间：__GEN__ ｜ 对比基准：昨日(__CMP_DATE__)同期</div>
  </div>

  <div class="kpis">
    <div class="kpi"><div class="t">今日实收（实时）</div><div class="v">¥__CUR__</div><div class="s">00时 ~ __CUTOFF__:00</div></div>
    <div class="kpi"><div class="t">今日达成率</div><div class="v">__COMP__%</div><div class="s">日目标 ¥__DT__（基础日均）</div></div>
    <div class="kpi"><div class="t">时间进度</div><div class="v">__TP__%</div><div class="s">截至 __CUTOFF__:00 ÷ 24h</div></div>
    <div class="kpi"><div class="t">冲刺达成率</div><div class="v">__COMP_S__%</div><div class="s">冲刺日任务 ¥__DS__</div></div>
    <div class="kpi"><div class="t">同比昨日同期</div><div class="v">__YOY__</div><div class="s">昨日(__CMP_DATE__)同时段</div></div>
    <div class="kpi"><div class="t">预计全天</div><div class="v">¥__EST__</div><div class="s">基础 __EST_BASE__% / 冲刺 __EST_SPRINT__%</div></div>
    <div class="kpi"><div class="t">全盘 PSD（店均）</div><div class="v">¥__PSD_ALL__</div><div class="s">__N__ 家店均值</div></div>
    <div class="kpi"><div class="t">充值到账（实时）</div><div class="v">¥__CHG__</div><div class="s">储值占比 __CHG_RATE__% · 昨日全天 ¥__CHG_Y__ __CHG_YOY__</div></div>
    <div class="kpi"><div class="t">vs 昨日节奏</div><div class="v __VS_GAP_CLS__">__VS_GAP_TXT__ __VS_GAP__ pp</div><div class="s">昨日同期占比 __YS__%</div></div>
  </div>

  <div class="verdict">📌 截至 __CUTOFF__:00，全盘今日实收 <b>¥__CUR__</b>，达成率 <b>__COMP__%</b>；参照__REF__（__YS__%），<b class="__VS_GAP_CLS__">__VS_GAP_TXT__ __VS_GAP__ pp</b>；同比昨日同期 __YOY__。充值到账 <b>¥__CHG__</b>（储值占比 __CHG_RATE__%，同比昨日全天 __CHG_YOY__）。预计全天 ≈ <b>¥__EST__</b>（基础 __EST_BASE__%）。后腿店：<b>__WORST__</b>，领跑店：<b>__BEST__</b>。</div>

  <h2 style="margin:4px 0 10px">今日达成 TOP3 区域</h2>
  <div class="t3-grid">__TOP3_HTML__</div>

  <div class="card">
    <h2>各区域经营指标（达成率 / PSD 店均 / 同比 / 预计全天基础率）</h2>
    <div class="charts">
      <div><div class="h muted" style="font-size:12.5px;margin-bottom:6px">各区域今日达成率（<span style="color:#ef4444">■≥100</span> <span style="color:#f97316">■90~100</span> <span style="color:#9ca3af">■&lt;90</span>）</div>__RATE_BARS__</div>
      <div><div class="h muted" style="font-size:12.5px;margin-bottom:6px">各区域 PSD（店均今日实收，元）</div>__PSD_BARS__</div>
      <div><div class="h muted" style="font-size:12.5px;margin-bottom:6px">各区域同比昨日同期（涨<span style="color:#3b82f6">■</span> 跌<span style="color:#10b981">■</span>）</div>__YOY_BARS__</div>
      <div><div class="h muted" style="font-size:12.5px;margin-bottom:6px">各区域预计全天（基础口径）</div>__EST_BARS__</div>
    </div>
  </div>

  <div class="card">
    <h2>区域今日经营明细排名（实时）</h2>
    <div class="tbl-scroll"><table id="areaTbl">
      <thead><tr><th>#</th><th>区域</th><th class="r">门店数</th><th class="r">今日实收</th><th class="r">日任务</th><th class="r">达成率</th><th class="r">vs 昨日节奏</th><th class="r">同比</th><th class="r">PSD（店均）</th><th class="r">充值到账</th><th class="r">储值占比</th><th class="r">预计全天</th><th>状态</th></tr></thead>
      <tbody>__AREA_ROWS__</tbody>
    </table></div>
  </div>

  <div class="card">
    <h2>亮点与风险</h2>
    <div class="hl-grid">__HL_CARDS__</div>
  </div>

  <div class="card">
    <h2>③ 重点单品 · 牛奶营行鲜牛奶（正装+预售合并，实时逐单）</h2>
    __SKU_HTML__
    <div class="note">💡 数据源：ERP 商品销售明细实时逐单（总部端-门店中心同源），统计今日已成交订单（剔除退款）；预售口径 1 份=2 瓶，销量已折算成瓶数后合并；同比=今日累计 ÷ 昨日同一时刻累计；单品 PSD = 区域总瓶数 ÷ 区域门店数（含未售门店，反映铺货广度）。</div>
  </div>

  <div class="card">
    <h2>④ 各区域门店明细（独立模块，按区域展开）</h2>
    <div class="grp-grid">__GRP_HTML__</div>
  </div>

  <div class="card">
    <h2>⑤ 门店明细总表（默认完成率升序=最差在前，可点表头排序）</h2>
    <div class="filter">
      <button class="on" data-f="all">全部</button><button data-f="一区">一区</button><button data-f="二区">二区</button><button data-f="三区">三区</button><button data-f="四区">四区</button><button data-f="新增门店">新增门店</button>
    </div>
    <div class="tbl-scroll"><table id="storeTbl">
      <thead><tr>
        <th class="sortable" data-k="name">门店</th><th class="sortable" data-k="area">区域</th>
        <th class="r sortable" data-k="cur">今日实收</th><th class="r">日任务</th>
        <th class="r sortable" data-k="comp">完成率</th><th class="r sortable" data-k="yoy">同比</th>
        <th class="r sortable" data-k="chg">充值到账</th><th class="r">储值占比</th>
        <th class="r sortable" data-k="last">最新整点(__CUTOFF__:00)</th><th class="r sortable" data-k="est">预计全天</th><th>状态</th>
      </tr></thead>
      <tbody>__STORE_ROWS__</tbody>
    </table></div>
    <div class="note">💡「最新整点」= 最近一个完整小时的实收，判断门店动销脉搏；预计全天=今日累计÷昨日同时段占比（昨日无数据时按时间进度线性外推）；储值占比 = 充值到账 ÷（今日实收+充值到账）；状态：≥100 超级完成 / 90~100 距离完成 / &lt;90 需关注。</div>
  </div>
</div>
<script>
var DATA = __DATA_JSON__;
(function(){
  var tbl=document.getElementById('storeTbl'),tbody=tbl.querySelector('tbody');
  var curK=null,curDir=-1;
  tbl.querySelectorAll('th.sortable').forEach(function(th){
    th.addEventListener('click',function(){
      var k=th.getAttribute('data-k'),dir=(curK===k)?-curDir:-1;curK=k;curDir=dir;
      var rows=[].slice.call(tbody.querySelectorAll('tr'));
      rows.sort(function(a,b){
        var x=a.getAttribute('data-k-'+k),y=b.getAttribute('data-k-'+k);
        return (parseFloat(x)-parseFloat(y))*dir;
      });
      rows.forEach(function(r){tbody.appendChild(r)});
    });
  });
  [].forEach.call(tbody.rows,function(tr,i){
    var s=DATA.stores[i];if(!s)return;
    tr.setAttribute('data-k-name',s.name);tr.setAttribute('data-k-area',s.area);
    tr.setAttribute('data-k-cur',s.cur);tr.setAttribute('data-k-comp',s.comp);
    tr.setAttribute('data-k-yoy',s.yoy==null?-999:s.yoy);
    tr.setAttribute('data-k-last',s.last);tr.setAttribute('data-k-est',s.est);
    tr.setAttribute('data-k-chg',s.chg==null?0:s.chg);
  });
  document.querySelectorAll('.filter button').forEach(function(b){
    b.addEventListener('click',function(){
      document.querySelectorAll('.filter button').forEach(function(x){x.classList.remove('on')});
      b.classList.add('on');
      var f=b.getAttribute('data-f');
      [].forEach.call(tbody.rows,function(tr){
        tr.style.display=(f==='all'||tr.getAttribute('data-area')===f)?'':'none';
      });
    });
  });
})();
</script>
</body>
</html>'''

if __name__ == '__main__':
    main()
