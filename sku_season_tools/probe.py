# -*- coding: utf-8 -*-
import csv, io, collections, os, json
BASE = r'D:/zkn/济南/数据'

def load(fn):
    raw = open(os.path.join(BASE, fn), 'rb').read()
    for enc in ('utf-8-sig', 'gbk', 'utf-8'):
        try:
            t = raw.decode(enc); break
        except UnicodeDecodeError:
            continue
    r = csv.reader(io.StringIO(t))
    rows = list(r)
    hdr = rows[0]
    # 找表头行
    if '日期' not in hdr[0]:
        for i, h in enumerate(rows[:5]):
            if h and h[0] == '日期':
                hdr = h; rows = rows[i+1:]; break
    return hdr, rows

def dateit(s):
    s = s.strip().replace('/', '-')
    p = s.split('-')
    return '%04d-%02d-%02d' % (int(p[0]), int(p[1]), int(p[2]))

for mon, fn in (('2026-08','2026-08_商品销售分析.csv'),
                ('2026-09','2026-09_商品销售分析.csv'),
                ('2026-10','2026-10_商品销售分析.csv'),
                ('2026-11','2026-11_商品销售分析.csv')):
    hdr, rows = load(fn)
    idx = {k: i for i, k in enumerate(hdr)}
    icol = idx.get('sku货号'); ncol = idx.get('商品名称')
    qcol = idx.get('销售数量'); acol = idx.get('实收金额'); pcol = idx.get('实收金额')
    dates = collections.Counter()
    skus = collections.Counter()
    tot = 0.0
    for row in rows:
        if len(row) < 8: continue
        if row[0].strip() in ('日期',''): continue
        try:
            d = dateit(row[0])
        except Exception:
            continue
        dates[d] += 1
        skus[row[icol]] += 1
        tot += float(row[acol] or 0)
    ds = sorted(dates)
    print(f'{mon}: 行={len(rows)} SKU数={len(skus)} 日期范围={ds[0]}~{ds[-1]} 天数={len(ds)} 实收={tot:,.2f}')
