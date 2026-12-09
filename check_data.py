# -*- coding: utf-8 -*-
"""
发布前数据体检 —— 一次性看清「五份 CSV 缺什么」
用法：python check_data.py [--month 2026-11]

核心判据（从 2026-11-09 踩坑提炼）：
  1. 客单 / 类别 / 商品 三表实收必须完全相等（差应为 0.00）
  2. 各表日期范围必须一致，且天数连续无缺口
  3. 🔴 时段表合计 ÷ 客单合计 应 ≈ 100%
     （时段表是「门店×小时」宽表，无日期列；导出区间选整月 → 100%，只选一天 → 10~15%）
  4. 门店数 = 31；品类覆盖率 = 100%；商品成本缺失 = 0
"""
import csv, io, os, sys, json, argparse, datetime as dt
import collections

import os as _os
BASE = _os.environ.get('ZKN_DATA_DIR') or r'D:/zkn/济南/数据'
TGT_DIR = _os.environ.get('ZKN_TASK_DIR') or r'D:/zkn/济南/任务配置'

FILES = {
    'order': '客单分析报表',
    'cat':   '类别销售分析',
    'sku':   '商品销售分析',
    'rec':   '充值销售汇总',
    'hour':  '商品时段销售分析',
}

G, Y, R, B, D, X = '\033[32m', '\033[33m', '\033[31m', '\033[36m', '\033[2m', '\033[0m'


def ok(s):   return f'{G}✅{X} {s}'
def warn(s): return f'{Y}⚠️ {X} {s}'
def bad(s):  return f'{R}🔴{X} {s}'


def read(fn):
    raw = open(fn, 'rb').read()
    for e in ('utf-8-sig', 'gbk', 'utf-8'):
        try:
            return raw.decode(e), e
        except UnicodeDecodeError:
            continue
    return raw.decode('utf-8', 'replace'), 'replace'


def parse(fn):
    """返回 (header dict, body, encoding)；自动跳过标题行与重复表头"""
    t, enc = read(fn)
    rows = list(csv.reader(io.StringIO(t)))
    hdr = None
    body = []
    for r in rows:
        if r and r[0].strip() in ('日期', '时间'):
            hdr = {k: i for i, k in enumerate(r)}
            continue
        if r and r[0].strip() in ('客单分析报表', '商品时段销售分析', ''):
            continue
        if hdr and r and r[0].strip():
            try:
                int(r[0].strip().replace('/', '-').split('-')[0])
            except Exception:
                continue
            body.append(r)
    return hdr, body, enc


def parse_hour(fn):
    """时段表：首行标题、第二行表头、首列是「小时」不是日期"""
    t, enc = read(fn)
    rows = list(csv.reader(io.StringIO(t)))
    hdr = {k: i for i, k in enumerate(rows[1])}
    body = [r for r in rows[2:] if r and r[0].strip()]
    return hdr, body, enc


def d(s):
    p = s.strip().replace('/', '-').split('-')
    return dt.date(int(p[0]), int(p[1]), int(p[2]))


def main():
    ap = argparse.ArgumentParser()
    # 默认体检「昨日所在月」，换月不用改代码
    ap.add_argument('--month', default=(dt.date.today() - dt.timedelta(days=1)).strftime('%Y-%m'))
    args = ap.parse_args()
    mon = args.month
    y, m = int(mon[:4]), int(mon[5:7])

    print('=' * 74)
    print(f' {mon} 数据体检')
    print('=' * 74)

    # 期望天数 = 文件里最大日期（自然月内）
    info = {}
    missing_files = []

    for key, name in FILES.items():
        fn = os.path.join(BASE, f'{mon}_{name}.csv')
        if not os.path.exists(fn):
            missing_files.append(f'{mon}_{name}.csv')
            continue
        if key == 'hour':
            hdr, body, enc = parse_hour(fn)
            amt = sum(float(r[hdr['实收金额']] or 0) for r in body)
            stores = len({r[hdr['门店名称']] for r in body})
            hours = len({r[hdr['小时']] for r in body})
            info[key] = dict(amt=amt, stores=stores, hours=hours, rows=len(body), enc=enc, days=None)
        else:
            hdr, body, enc = parse(fn)
            keycol = '实收金额' if '实收金额' in hdr else ('实付金额' if '实付金额' in hdr else None)
            amt = sum(float(r[hdr[keycol]] or 0) for r in body) if keycol else 0
            ds = sorted({d(r[0]) for r in body})
            stores = len({r[hdr['门店名称']] for r in body}) if '门店名称' in hdr else None
            info[key] = dict(amt=amt, stores=stores, days=len(ds), ds=ds,
                             rows=len(body), enc=enc, col=keycol, hdr=hdr, body=body)

    # ---- 文件缺失 ----
    if missing_files:
        print(bad('缺文件：' + '、'.join(missing_files)))
    else:
        print(ok('五份 CSV 齐全'))

    # ---- 逐表明细 ----
    print()
    for key, name in FILES.items():
        v = info.get(key)
        if not v:
            continue
        label = f'{name:12s}'
        if key == 'hour':
            print(f'  {label} 行{v["rows"]:>7,} │ 店{v["stores"]:>3} │ 小时{v["hours"]:>3} │ 实收 ¥{v["amt"]:>13,.2f} │ {v["enc"]}')
        else:
            rng = f'{v["ds"][0]}~{v["ds"][-1]}' if v['ds'] else '—'
            extra = f' │ 店{v["stores"]:>3}' if v['stores'] else ''
            print(f'  {label} 行{v["rows"]:>7,} │ 天{v["days"]:>2} {rng} │ {v["col"]} ¥{v["amt"]:>13,.2f}{extra} │ {v["enc"]}')

    # ---- 一致性 ----
    print()
    base = info.get('order')
    if not base:
        print(bad('客单表缺失，无法做一致性校验'))
        return

    print(f'{B}【一致性】{X}')
    for key in ('cat', 'sku'):
        v = info.get(key)
        if not v:
            continue
        diff = v['amt'] - base['amt']
        if abs(diff) > 0.01:
            print('  ' + bad(f'{FILES[key]} 与客单差 ¥{diff:,.2f}'))
        else:
            print('  ' + ok(f'{FILES[key]} 与客单一致 ¥{v["amt"]:,.2f}'))

    # 日期范围一致
    for key in ('cat', 'sku', 'rec'):
        v = info.get(key)
        if v and v.get('ds'):
            if v['ds'][0] != base['ds'][0] or v['ds'][-1] != base['ds'][-1]:
                print('  ' + bad(f'{FILES[key]} 日期范围 {v["ds"][0]}~{v["ds"][-1]} ≠ 客单 {base["ds"][0]}~{base["ds"][-1]}'))

    # 缺日
    full = [dt.date(y, m, i) for i in range(1, (base['ds'][-1]).day + 1)]
    for key in ('order', 'cat', 'sku', 'rec'):
        v = info.get(key)
        if not v or not v.get('ds'):
            continue
        miss = [x for x in full if x not in v['ds']]
        if miss:
            print('  ' + bad(f'{FILES[key]} 缺 {len(miss)} 天：{", ".join(str(x)[5:] for x in miss)}'))

    # ---- 🔴 时段覆盖率（最关键） ----
    print(f'\n{B}【时段表覆盖率】{X}   ← 最容易出错的地方')
    hv = info.get('hour')
    if hv:
        ratio = hv['amt'] / base['amt'] * 100 if base['amt'] else 0
        line = f'时段合计 ¥{hv["amt"]:,.2f} ÷ 客单 ¥{base["amt"]:,.2f} = {ratio:.2f}%'
        if ratio >= 99.5:
            print('  ' + ok(line + '（整区间导出，正常）'))
        elif ratio >= 95:
            print('  ' + warn(line + '（略少，可能有零星无单小时）'))
        else:
            print('  ' + bad(line))
            est_days = ratio / 100 * base['days']
            print(f'     {R}→ 时段表只覆盖约 {est_days:.1f} 天，缺 {base["days"] - est_days:.1f} 天{X}')
            print(f'     {Y}→ 重导「商品时段销售分析」：日期区间要选 {base["ds"][0]} ~ {base["ds"][-1]}（不是默认的昨天）{X}')
            print(f'     {D}→ 该表无日期列、按「门店×小时」汇总，导出区间决定覆盖率；9/10 月均为整月导出（=100%）{X}')

    # ---- 规模校验 ----
    print(f'\n{B}【规模】{X}')
    cfg = None
    for f in (f'targets-{mon}.json', 'targets.json'):
        p = os.path.join(TGT_DIR, f)
        if os.path.exists(p):
            cfg = json.load(io.open(p, encoding='utf-8'))
            break
    if cfg:
        n_exp = len(cfg['stores'])
        for key in ('order', 'cat', 'rec', 'hour'):
            v = info.get(key)
            if v and v.get('stores') is not None:
                if v['stores'] == n_exp:
                    print('  ' + ok(f'{FILES[key]} 门店 {v["stores"]} = 任务表 {n_exp} 家'))
                else:
                    print('  ' + warn(f'{FILES[key]} 门店 {v["stores"]} ≠ 任务表 {n_exp} 家'))

    # 品类覆盖率
    cv = info.get('cat')
    if cv and base['amt']:
        r_ = cv['amt'] / base['amt'] * 100
        msg = f'品类覆盖率 {r_:.2f}%'
        print('  ' + (ok(msg) if r_ >= 99.5 else warn(msg)))

    # 商品成本缺失
    sv = info.get('sku')
    if sv:
        hdr, body = sv['hdr'], sv['body']
        if '销售成本' in hdr and '实收金额' in hdr:
            z = sum(1 for r in body
                    if float(r[hdr['销售成本']] or 0) == 0 and float(r[hdr['实收金额']] or 0) > 0)
            print('  ' + (ok('商品成本无缺失') if z == 0 else warn(f'{z} 行有销售但成本=0（毛利分析会失真）')))

    # ---- 结论 ----
    print(f'\n{B}【结论】{X}')
    issues = []
    if missing_files:
        issues.append('缺 ' + '、'.join(missing_files))
    for key in ('cat', 'sku'):
        v = info.get(key)
        if v and abs(v['amt'] - base['amt']) > 0.01:
            issues.append(f'{FILES[key]}金额不一致')
    hv = info.get('hour')
    if hv and base['amt'] and hv['amt'] / base['amt'] * 100 < 95:
        issues.append('时段表区间不足（只导了部分天数）')
    if issues:
        print('  ' + bad('需补导：' + '；'.join(issues)))
        print(f'  {D}其余数据可正常发布，时段面板会自动降级为「占比对比」{X}')
    else:
        print('  ' + ok('五份数据完整一致，可以发布'))


if __name__ == '__main__':
    main()
