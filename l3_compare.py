# -*- coding: utf-8 -*-
"""
三级类别两周对比（W45 vs W46）
- 数据源：ERP《门店毛利率分析》导出 CSV（日期 × 二级类别 × 三级类别，含毛利列）
- 对比口径：2026-11-02~11-08  vs  2026-11-09~11-15
- 输出：济南11月三级类别两周对比（11.02-11.08 vs 11.09-11.15）.html
"""
import csv, os, sys, json
from collections import defaultdict

SRC = r'C:/Users/L/Downloads/门店毛利率分析-1794905714_16679202611171046.csv'
W1 = ('2026-11-02', '2026-11-08')
W2 = ('2026-11-09', '2026-11-15')


def load(p):
    for enc in ('utf-8-sig', 'gbk', 'utf-8'):
        try:
            with open(p, encoding=enc) as f:
                return list(csv.DictReader(f))
        except UnicodeDecodeError:
            continue
        except FileNotFoundError:
            sys.exit('找不到文件: %s' % p)
    sys.exit('编码无法识别')


def money(v):
    return '{:,.0f}'.format(v)


def _load_bulk_attribution(store_kw='狮子张', day='2026-11-10'):
    """从客单 CSV 定位单日大单，返回该店当日明细与按中位客单推算的虚增额。
    本表（门店毛利率分析）无门店维度，必须外部核对到店，否则只能看到「某天碳酸暴涨」。"""
    import statistics as st
    fp = r'D:/zkn/济南/数据/2026-11_客单分析报表.csv'
    raw = None
    for enc in ('gbk', 'utf-8-sig', 'utf-8'):
        try:
            with open(fp, encoding=enc) as f:
                raw = list(csv.reader(f))
            break
        except (UnicodeDecodeError, FileNotFoundError):
            continue
    if not raw:
        return None
    hi = 0
    for i, r in enumerate(raw[:4]):
        if r and r[0] == '时间':
            hi = i
            break
    hdr = raw[hi]
    recs = []
    for r in raw[hi + 1:]:
        if len(r) < 10 or not r[0]:
            continue
        d = dict(zip(hdr, r))
        try:
            y, mo, dd = [int(x) for x in d['时间'].replace('/', '-').split('-')]
            recs.append(dict(name=d['门店名称'], ds='%04d-%02d-%02d' % (y, mo, dd),
                             amt=float(d['实收金额']), od=float(d['订单数'] or 0),
                             qty=float(d['销售数量'] or 0)))
        except Exception:
            continue
    tgt = [x for x in recs if store_kw in x['name'] and x['ds'] == day]
    if not tgt:
        return None
    t = tgt[0]
    base = [x['amt'] / x['od'] for x in recs if x['name'] == t['name'] and x['od'] > 0]
    med = st.median(base) if base else 0
    pq = [x['amt'] / x['qty'] for x in recs if x['name'] == t['name'] and x['qty'] > 0]
    unit_med = st.median(pq) if pq else 0
    return dict(store=t['name'].replace('济南', ''), date=day, amt=t['amt'], od=t['od'],
                qty=t['qty'], ticket=t['amt'] / t['od'] if t['od'] else 0, med=med,
                unit_med=unit_med,
                unit_cur=t['amt'] / t['qty'] if t['qty'] else 0,
                ratio=(t['amt'] / t['od'] / med) if (med and t['od']) else 0,
                excess=t['amt'] - med * t['od'])


def pct(v):
    return '{:+.2f}%'.format(v)


def main():
    rows = load(SRC)

    # k=(二级,三级) -> [w1实收, w2实收, w1毛利, w2毛利, w1数量, w2数量]
    agg = defaultdict(lambda: [0.0] * 6)
    day_tot = defaultdict(float)
    for r in rows:
        d = r['日期']
        if W1[0] <= d <= W1[1]:
            w = 0
        elif W2[0] <= d <= W2[1]:
            w = 1
        else:
            continue
        amt = float(r['实收金额'])
        gp = float(r['毛利金额'])
        qty = float(r['销售数量'])
        k = (r['二级类别'], r['三级类别'])
        a = agg[k]
        a[w] += amt
        a[w + 2] += gp
        a[w + 4] += qty
        day_tot[(d)] += amt

    t1 = sum(v[0] for v in agg.values())
    t2 = sum(v[1] for v in agg.values())
    g1 = sum(v[2] for v in agg.values())
    g2 = sum(v[3] for v in agg.values())
    q1 = sum(v[4] for v in agg.values())
    q2 = sum(v[5] for v in agg.values())

    # ---- 二级聚合 ----
    l2 = defaultdict(lambda: [0.0] * 6)
    for (c2, c3), v in agg.items():
        a = l2[c2]
        for i in range(6):
            a[i] += v[i]

    def build_rows(mapping, is_l3):
        out = []
        for key, v in mapping.items():
            a1, a2, gp1, gp2, qq1, qq2 = v
            if a1 < 0.005 and a2 < 0.005:
                continue
            chg = (a2 / a1 - 1) * 100 if a1 > 0.005 else None
            r1 = gp1 / a1 * 100 if a1 > 0.005 else 0.0
            r2 = gp2 / a2 * 100 if a2 > 0.005 else 0.0
            s1 = a1 / t1 * 100
            s2 = a2 / t2 * 100
            wchg = a2 - a1
            out.append({
                'k2': key[0] if is_l3 else key,
                'k3': key[1] if is_l3 else '',
                'a1': a1, 'a2': a2, 'chg': chg, 'wchg': wchg,
                'gp1': gp1, 'gp2': gp2, 'gpchg': gp2 - gp1,
                'r1': r1, 'r2': r2, 'rpp': r2 - r1,
                's1': s1, 's2': s2, 'spp': s2 - s1,
                'q1': qq1, 'q2': qq2,
                'davg1': a1 / 7.0, 'davg2': a2 / 7.0,
            })
        out.sort(key=lambda x: -x['a2'])
        return out

    rows_l2 = build_rows(l2, False)
    rows_l3 = build_rows(agg, True)

    # ---- 结构统计 ----
    up = [r for r in rows_l3 if r['chg'] is not None and r['chg'] > 0]
    dn = [r for r in rows_l3 if r['chg'] is not None and r['chg'] < 0]
    top_up = sorted(up, key=lambda x: -x['wchg'])[:8]
    top_dn = sorted(dn, key=lambda x: x['wchg'])[:8]
    # 毛利率恶化（金额够大才看）
    gp_warn = [r for r in rows_l3 if r['a2'] > 20000 and r['rpp'] < -0.5]
    gp_warn.sort(key=lambda x: x['rpp'])

    # ---- 逐日曲线 ----
    days = sorted(day_tot.keys())

    D = {
        't1': money(t1), 't2': money(t2),
        'tchg': pct((t2 / t1 - 1) * 100), 'twchg': money(t2 - t1),
        'g1': money(g1), 'g2': money(g2),
        'gchg': money(g2 - g1),
        'rm1': '%.2f%%' % (g1 / t1 * 100), 'rm2': '%.2f%%' % (g2 / t2 * 100),
        'rchg': '%+.2fpp' % (g2 / t2 * 100 - g1 / t1 * 100),
        'q1': '{:,.0f}'.format(q1), 'q2': '{:,.0f}'.format(q2),
        'qchg': pct((q2 / q1 - 1) * 100),
        'up_n': str(len(up)), 'dn_n': str(len(dn)),
        'l3_n': str(len(rows_l3)), 'l2_n': str(len(rows_l2)),
        'davg1': money(t1 / 7), 'davg2': money(t2 / 7),
        'davgchg': pct((t2 / t1 - 1) * 100),
    }

    def cell_chg(v):
        if v is None:
            return '<td class="num new">新增</td>'
        cls = 'up' if v > 0.05 else ('dn' if v < -0.05 else 'flat')
        return '<td class="num %s">%s</td>' % (cls, pct(v))

    def pp_cell(v):
        cls = 'up' if v > 0.05 else ('dn' if v < -0.05 else 'flat')
        return '<td class="num %s">%+.2f</td>' % (cls, v)

    # 表 A：二级（13 列，与表头严格一致）
    tr_l2 = []
    for r in rows_l2:
        tr_l2.append(
            '<tr><td class="nm">%s</td>'
            '<td class="num">%s</td><td class="num">%s</td>%s'
            '<td class="num">%.2f%%</td><td class="num">%.2f%%</td>%s'
            '<td class="num">%s</td><td class="num">%s</td>%s'
            '<td class="num">%.2f%%</td><td class="num">%.2f%%</td>%s</tr>' % (
                r['k2'], money(r['a1']), money(r['a2']), cell_chg(r['chg']),
                r['s1'], r['s2'], pp_cell(r['spp']),
                money(r['gp1']), money(r['gp2']),
                cell_chg((r['gp2'] / r['gp1'] - 1) * 100 if r['gp1'] > 0.005 else None),
                r['r1'], r['r2'], pp_cell(r['rpp'])))

    # 表 B：三级（按二级分组）
    by_l2 = defaultdict(list)
    for r in rows_l3:
        by_l2[r['k2']].append(r)
    tr_l3 = []
    for k2 in sorted(by_l2.keys(), key=lambda k: -sum(x['a2'] for x in by_l2[k])):
        sub = by_l2[k2]
        st1 = sum(x['a1'] for x in sub); st2 = sum(x['a2'] for x in sub)
        sg1 = sum(x['gp1'] for x in sub); sg2 = sum(x['gp2'] for x in sub)
        r1 = sg1 / st1 * 100 if st1 > 0 else 0
        r2 = sg2 / st2 * 100 if st2 > 0 else 0
        tr_l3.append(
            '<tr class="grp"><td class="nm">▎%s</td><td class="num">%s</td><td class="num">%s</td>%s'
            '<td class="num">%.2f%%</td><td class="num">%.2f%%</td>%s'
            '<td class="num">%s</td><td class="num">%.2f%%</td>%s</tr>' % (
                k2, money(st1), money(st2),
                cell_chg((st2 / st1 - 1) * 100 if st1 > 0 else None),
                st1 / t1 * 100, st2 / t2 * 100, pp_cell(st2 / t2 * 100 - st1 / t1 * 100),
                money(sg2 - sg1), r2, pp_cell(r2 - r1)))
        for r in sub:
            tr_l3.append(
                '<tr><td class="nm sub">%s</td>'
                '<td class="num">%s</td><td class="num">%s</td>%s'
                '<td class="num">%.2f%%</td><td class="num">%.2f%%</td>%s'
                '<td class="num">%s</td><td class="num">%.2f%%</td>%s</tr>' % (
                    r['k3'], money(r['a1']), money(r['a2']), cell_chg(r['chg']),
                    r['s1'], r['s2'], pp_cell(r['spp']),
                    money(r['gpchg']), r['r2'], pp_cell(r['rpp'])))

    # 增速榜 / 降速榜
    def rank_list(items, is_up=True):
        h = []
        for r in items:
            label = '%s · %s' % (r['k2'], r['k3'])
            gp_txt = '%+.2fpp' % r['rpp']
            h.append(
                '<div class="rk"><div class="rk-l"><div class="rk-n">%s</div>'
                '<div class="rk-s">%s → %s</div></div>'
                '<div class="rk-r"><div class="rk-v %s">%s</div>'
                '<div class="rk-w">%s 元</div></div></div>' % (
                    label, money(r['a1']), money(r['a2']),
                    'up' if is_up else 'dn', pct(r['chg']),
                    ('%+.0f' % r['wchg'])))
        return ''.join(h)

    D['top_up'] = rank_list(top_up, True)
    D['top_dn'] = rank_list(top_dn, False)

    warn_html = []
    for r in gp_warn[:6]:
        warn_html.append(
            '<div class="warn-row"><span class="w-n">%s · %s</span>'
            '<span class="w-v dn">%.2f%% → %.2f%%（%+.2fpp）</span>'
            '<span class="w-a">实收 %s</span></div>' % (
                r['k2'], r['k3'], r['r1'], r['r2'], r['rpp'], money(r['a2'])))
    D['gp_warn'] = ''.join(warn_html) if warn_html else '<div class="warn-row"><span class="w-n">本周无明显毛利率恶化的大额品类</span></div>'

    # 折线（两周逐日实收）
    series = [round(day_tot[d], 2) for d in days]
    D['day_json'] = json.dumps({'days': days, 'v': series}, ensure_ascii=False)

    # 冻品大类环比（冻品二级 + 速冻/火锅丸子在冻品下）
    fr1 = sum(v[0] for k, v in agg.items() if k[0] == '冻品')
    fr2 = sum(v[1] for k, v in agg.items() if k[0] == '冻品')
    D['l2_frozen_chg'] = pct((fr2 / fr1 - 1) * 100) if fr1 > 0 else 'n/a'

    # ── 大单归因：从客单 CSV 读狮子张 11/10（本表无门店维度，需外部确认到店）──
    bulk = _load_bulk_attribution()
    cy1 = agg.get(('酒水饮料', '碳酸饮料'), [0] * 6)[0]
    cy2 = agg.get(('酒水饮料', '碳酸饮料'), [0] * 6)[1]
    if bulk:
        ex = bulk['excess']
        cy2x = cy2 - ex
        D['bulk_store'] = bulk['store']
        D['bulk_date'] = bulk['date']
        D['bulk_amt'] = money(bulk['amt'])
        D['bulk_qty'] = '{:,.0f}'.format(bulk['qty'])
        D['bulk_orders'] = '{:,.0f}'.format(bulk['od'])
        D['bulk_ticket'] = '%.2f' % bulk['ticket']
        D['bulk_med'] = '%.2f' % bulk['med']
        D['bulk_ratio'] = '%.1f' % bulk['ratio']
        D['bulk_excess'] = money(ex)
        # 占「当日碳酸饮料」比重（不是占当日全盘）—— 该店当日件均价与碳酸高度吻合，视同碳酸采购
        cy_day = 0.0
        for r in rows:
            if r['日期'] == bulk['date'] and r['三级类别'] == '碳酸饮料':
                cy_day += float(r['实收金额'])
        D['bulk_share_day'] = '%.0f%%' % (bulk['amt'] / cy_day * 100) if cy_day else '—'
        D['bulk_unit'] = '%.2f' % bulk['unit_cur']
        D['bulk_unit_med'] = '%.2f' % bulk['unit_med']
        D['cy_chg'] = pct((cy2 / cy1 - 1) * 100)
        D['cy_chg_adj'] = pct((cy2x / cy1 - 1) * 100)
        D['all_adj'] = money(t2 - ex)
        D['all_chg_adj'] = pct(((t2 - ex) / t1 - 1) * 100)
    else:
        D['bulk_store'] = D['bulk_date'] = D['bulk_amt'] = D['bulk_qty'] = '—'
        D['bulk_orders'] = D['bulk_ticket'] = D['bulk_med'] = D['bulk_ratio'] = '—'
        D['bulk_excess'] = D['bulk_share_day'] = '—'
        D['cy_chg'] = pct((cy2 / cy1 - 1) * 100)
        D['cy_chg_adj'] = D['cy_chg']
        D['all_adj'] = money(t2)
        D['all_chg_adj'] = pct((t2 / t1 - 1) * 100)

    tpl = os.path.join(os.path.dirname(os.path.abspath(__file__)), '_l3_tpl.html')
    with open(tpl, encoding='utf-8') as f:
        html = f.read()
    for k, v in D.items():
        html = html.replace('@@%s@@' % k, str(v))
    html = html.replace('@@TR_L2@@', ''.join(tr_l2)).replace('@@TR_L3@@', ''.join(tr_l3))

    out = r'C:/Users/L/WorkBuddy/2026-06-16-11-02-47/济南11月三级类别两周对比（11.02-11.08 vs 11.09-11.15）.html'
    with open(out, 'w', encoding='utf-8') as f:
        f.write(html)
    print('✅ 已生成:', out)
    print('   W45 ¥%s  W46 ¥%s  %s' % (money(t1), money(t2), pct((t2 / t1 - 1) * 100)))
    print('   毛利 %s → %s (%+.2fpp)' % (D['rm1'], D['rm2'], g2 / t2 * 100 - g1 / t1 * 100))
    print('   三级品类 %d 个 / 二级 %d 个' % (len(rows_l3), len(rows_l2)))


if __name__ == '__main__':
    main()
