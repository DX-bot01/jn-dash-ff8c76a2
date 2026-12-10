# -*- coding: utf-8 -*-
"""
周报内嵌「三级类别两周对比」模块（2026-11-17 建）

数据源：D:/zkn/济南/数据/YYYY-MM_三级类别毛利分析.csv
  表头：日期,二级类别,三级类别,销售数量,销售金额,实收金额,未税实收金额,税额,
        销售成本,未税销售成本,毛利金额,综合毛利额,毛利率(%),综合毛利率(%)
  ⚠️ 该表**无门店维度**（只有 日期×二级×三级）→ 只能做品类维度对比

对外：load_l3(cur_s) -> (rows, totals) | (None, None)
      render_l3(rows, totals) -> HTML 片段
"""
import csv
import datetime as dt
from collections import defaultdict
from pathlib import Path

DATA_DIR = Path('D:/zkn/济南/数据')


def _fm(v):
    return '{:,.0f}'.format(v)


def _sgm(v):
    """带符号的金额：负数出 -¥1,234，不要 ¥-1,234（L 的口径铁律）"""
    return ('-¥' if v < 0 else '¥') + '{:,.0f}'.format(abs(v))


def _norm_d(v):
    """日期归一：兼容 2026-11-01 / 2026/11/1（无前导零）→ '2026-11-01'。"""
    p = (v or '').strip().replace('/', '-').split('-')
    if len(p) != 3:
        return ''
    try:
        return '%s-%02d-%02d' % (p[0], int(p[1]), int(p[2]))
    except ValueError:
        return ''


def load_l3(cur_s):
    prev_s = cur_s - dt.timedelta(days=7)
    cur_e = cur_s + dt.timedelta(days=6)
    prev_e = cur_s - dt.timedelta(days=1)

    src = None
    for ym in sorted({prev_s.strftime('%Y-%m'), cur_e.strftime('%Y-%m')}, reverse=True):
        fp = DATA_DIR / f'{ym}_三级类别毛利分析.csv'
        if fp.exists():
            src = fp
            break
    if not src:
        return None, None

    rows = None
    for enc in ('utf-8-sig', 'gbk', 'utf-8'):
        try:
            with open(src, encoding=enc) as f:
                rows = list(csv.DictReader(f))
            break
        except UnicodeDecodeError:
            continue
    if not rows or '三级类别' not in (rows[0].keys() if rows else {}):
        return None, None

    agg = defaultdict(lambda: [0.0] * 4)   # w1实收 w2实收 w1毛利 w2毛利
    seen_days = (set(), set())             # 每周实际覆盖到的日期（覆盖检查用）
    for r in rows:
        d = _norm_d(r.get('日期'))
        if prev_s.isoformat() <= d <= prev_e.isoformat():
            w = 0
        elif cur_s.isoformat() <= d <= cur_e.isoformat():
            w = 1
        else:
            continue
        seen_days[w].add(d)
        k = ((r.get('二级类别') or '').strip(), (r.get('三级类别') or '').strip())
        a = agg[k]
        try:
            a[w] += float(r['实收金额'])
            a[w + 2] += float(r['毛利金额'])
        except (KeyError, ValueError):
            continue

    t1 = sum(v[0] for v in agg.values())
    t2 = sum(v[1] for v in agg.values())
    g1 = sum(v[2] for v in agg.values())
    g2 = sum(v[3] for v in agg.values())
    if t1 <= 0 or t2 <= 0:
        return None, None

    r_all1 = g1 / t1
    struct = inner = 0.0
    out = []
    for (c2, c3), v in agg.items():
        a1, a2, gp1, gp2 = v[0], v[1], v[2], v[3]
        if a1 < 0.005 and a2 < 0.005:
            continue
        rr1 = gp1 / a1 if a1 > 0.005 else r_all1
        rr2 = gp2 / a2 if a2 > 0.005 else r_all1
        w1, w2 = a1 / t1, a2 / t2
        struct += (w2 - w1) * rr1 * 100
        inner += w2 * (rr2 - rr1) * 100
        out.append(dict(
            k2=c2, k3=c3, a1=a1, a2=a2, wchg=a2 - a1,
            chg=(a2 / a1 - 1) * 100 if a1 > 0.005 else None,
            gp1=gp1, gp2=gp2, gpchg=gp2 - gp1,
            r1=rr1 * 100, r2=rr2 * 100, rpp=(rr2 - rr1) * 100,
            s1=w1 * 100, s2=w2 * 100, spp=(w2 - w1) * 100))
    out.sort(key=lambda x: -x['a2'])

    totals = dict(t1=t1, t2=t2, g1=g1, g2=g2,
                  rm1=r_all1 * 100, rm2=g2 / t2 * 100,
                  rchg=(g2 / t2 - r_all1) * 100,
                  struct=struct, inner=inner, n=len(out),
                  prev_days=len(seen_days[0]), cur_days=len(seen_days[1]),
                  _prev_s=prev_s.isoformat(), _cur_e=cur_e.isoformat(),
                  src=src.name)
    return out, totals


def _cls(v):
    if v is None:
        return 'class="num new"'
    return 'class="num %s"' % ('up' if v > 0.05 else ('down' if v < -0.05 else 'dim'))


def _cell_chg(v):
    if v is None:
        return '<td class="num new">新增</td>'
    return '<td %s>%+.2f%%</td>' % (_cls(v), v)


def _cell_pp(v):
    return '<td %s>%+.2f</td>' % (_cls(v), v)


def _share(a, b):
    tot = abs(a) + abs(b)
    return (abs(a) / tot * 100) if tot else 0.0


def render_l3(rows, totals):
    if not rows or not totals:
        return ('<div class="calib">本期未找到《三级类别毛利分析》CSV'
                '（<code>D:/zkn/济南/数据/YYYY-MM_三级类别毛利分析.csv</code>），本节跳过。</div>')

    # 🔴 覆盖检查：任一周不满 7 天 → 环比是失真数字，宁可不出表（同五份 CSV 覆盖一致铁律）
    if totals.get('cur_days', 7) < 7 or totals.get('prev_days', 7) < 7:
        return ('<div class="calib" style="border-color:#f59e0b;background:#fffbeb">'
                '⚠️ <b>三级类别拆解本节降级</b>：《三级类别毛利分析》CSV 日期覆盖不足'
                '（上周覆盖 <b>%d/7</b> 天、本周覆盖 <b>%d/7</b> 天，源文件 <code>%s</code>），'
                '环比与毛利率拆解会是失真数字，故不展示。'
                '补导后重跑周报即可恢复：ERP 导出时日期区间选 <b>「%s ~ %s」</b>。</div>' % (
                    totals.get('prev_days', 0), totals.get('cur_days', 0),
                    totals['src'],
                    (totals.get('_prev_s') or '上周周一'), (totals.get('_cur_e') or '本周周日')))

    by2 = {}
    for r in rows:
        by2.setdefault(r['k2'], []).append(r)

    trs = []
    for k2 in sorted(by2, key=lambda k: -sum(x['a2'] for x in by2[k])):
        sub = by2[k2]
        st1 = sum(x['a1'] for x in sub)
        st2 = sum(x['a2'] for x in sub)
        sg1 = sum(x['gp1'] for x in sub)
        sg2 = sum(x['gp2'] for x in sub)
        g1p = sg1 / st1 * 100 if st1 > 0 else 0.0
        g2p = sg2 / st2 * 100 if st2 > 0 else 0.0
        trs.append(
            '<tr class="grp"><td><b>▎%s</b></td>'
            '<td class="num blue">¥%s</td><td class="num">¥%s</td>%s'
            '<td class="num dim">%.2f%%</td><td class="num">%.2f%%</td>%s'
            '<td class="num">%s</td><td class="num">%.2f%%</td>%s</tr>' % (
                k2, _fm(st2), _fm(st1),
                _cell_chg((st2 / st1 - 1) * 100 if st1 > 0 else None),
                st1 / totals['t1'] * 100, st2 / totals['t2'] * 100,
                _cell_pp(st2 / totals['t2'] * 100 - st1 / totals['t1'] * 100),
                _sgm(sg2 - sg1), g2p, _cell_pp(g2p - g1p)))

        # 全部三级类逐条展开（L 2026-11-23 要求：取消 ¥5,000 归并「其他 N 项」）
        # sub 顺序沿用 rows 的全局 a2 降序，组内亦为降序
        for r in sub:
            trs.append(
                '<tr><td style="padding-left:26px">%s</td>'
                '<td class="num blue">¥%s</td><td class="num">¥%s</td>%s'
                '<td class="num dim">%.2f%%</td><td class="num">%.2f%%</td>%s'
                '<td class="num">%s</td><td class="num">%.2f%%</td>%s</tr>' % (
                    r['k3'], _fm(r['a2']), _fm(r['a1']), _cell_chg(r['chg']),
                    r['s1'], r['s2'], _cell_pp(r['spp']),
                    _sgm(r['gpchg']), r['r2'], _cell_pp(r['rpp'])))

    pool = [x for x in rows if x['chg'] is not None]
    up = sorted(pool, key=lambda x: -x['wchg'])[:6]
    dn = sorted(pool, key=lambda x: x['wchg'])[:6]

    def chip(x, is_up):
        return ('<span class="chip %s">%s · %s <b>%+.0f</b></span>' % (
            'up' if is_up else 'down', x['k2'], x['k3'], x['wchg']))

    s_share = _share(totals['struct'], totals['inner'])
    i_share = 100 - s_share

    return (
        '<div class="calib" style="margin-top:16px">↓ <b>三级类别拆解</b>：把上面 17 个二级再往下切一层。'
        '数据源 <b>%s</b>，共 <b>%d</b> 个三级类。'
        '全部 49 个三级类逐条展开，不归并。</div>'
        '<div class="kpi-row" style="grid-template-columns:repeat(3,1fr)">'
        '<div class="kpi k-tot" style="padding:14px 18px"><div class="k">综合毛利率</div>'
        '<div class="v" style="font-size:22px">%.2f%%</div>'
        '<div class="n">上周 %.2f%% · <b class="%s">%+.2fpp</b></div></div>'
        '<div class="kpi k-old" style="padding:14px 18px"><div class="k">结构效应 · 占比切换</div>'
        '<div class="v" style="font-size:22px">%+.2fpp</div>'
        '<div class="n">占变动 <b>%.0f%%</b></div></div>'
        '<div class="kpi k-new" style="padding:14px 18px"><div class="k">内部效应 · 自身毛利率</div>'
        '<div class="v" style="font-size:22px">%+.2fpp</div>'
        '<div class="n">占变动 <b>%.0f%%</b></div></div>'
        '</div>'
        '<div style="margin:10px 0 6px;font-size:12.5px;line-height:2.1">'
        '<b style="color:#34d399">增量 TOP6：</b>%s<br>'
        '<b style="color:#fb7185">拖累 TOP6：</b>%s</div>'
        '<table><thead><tr><th>三级类别</th><th class="num">本周实收</th><th class="num">上周实收</th>'
        '<th class="num">环比</th><th class="num">上周占比</th><th class="num">本周占比</th>'
        '<th class="num">占比变化</th><th class="num">毛利额变化</th>'
        '<th class="num">本周毛利率</th><th class="num">毛利率变化</th></tr></thead>'
        '<tbody>%s</tbody></table>'
        '<div class="calib">毛利率变动 = <b>结构效应</b>（品类占比切换 × 上周毛利率，%+.2fpp，占 %.0f%%）'
        '+ <b>内部效应</b>（本周占比 × 品类自身毛利率变化，%+.2fpp，占 %.0f%%）。'
        '→ 若结构效应占大头，说明毛利率下滑是<b>「卖的东西变了」</b>，'
        '不是「同样的东西降价卖了」——前者可以用品类结构调回来，后者只能靠涨价。</div>' % (
            totals['src'], totals['n'],
            totals['rm2'], totals['rm1'],
            'up' if totals['rchg'] > 0 else 'down', totals['rchg'],
            totals['struct'], s_share,
            totals['inner'], i_share,
            ''.join(chip(x, True) for x in up),
            ''.join(chip(x, False) for x in dn),
            ''.join(trs),
            totals['struct'], s_share,
            totals['inner'], i_share))
