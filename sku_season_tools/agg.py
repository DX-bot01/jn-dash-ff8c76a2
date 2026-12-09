# -*- coding: utf-8 -*-
import csv, io, collections, os, json
BASE = os.environ.get('ZKN_DATA_DIR') or r'D:/zkn/济南/数据'

def load(fn):
    raw = open(os.path.join(BASE, fn), 'rb').read()
    for enc in ('utf-8-sig', 'gbk', 'utf-8'):
        try:
            t = raw.decode(enc); break
        except UnicodeDecodeError:
            continue
    rows = list(csv.reader(io.StringIO(t)))
    hdr = None; body = []
    for row in rows:
        if row and row[0].strip() == '日期':
            hdr = row; continue
        if hdr and row and row[0].strip(): body.append(row)
    return {k: i for i, k in enumerate(hdr)}, body

def dateit(s):
    p = s.strip().replace('/', '-').split('-')
    return '%04d-%02d-%02d' % (int(p[0]), int(p[1]), int(p[2]))

# 自动扫描数据盘月份（文件名前缀 YYYY-MM），换月不用改代码
MONTHS = sorted((f[:7], f) for f in os.listdir(BASE) if f.endswith('_商品销售分析.csv') and len(f) >= 12)
MONTHS = [(m, f) for m, f in MONTHS]
print('月份:', [m for m, _ in MONTHS])
sku = {}   # code -> {'name':, 'm':{mon:{qty,amt}}, 'd':{date:amt}, 'cost':{mon:cost}}
for mon, fn in MONTHS:
    idx, body = load(fn)
    for row in body:
        try: d = dateit(row[0])
        except Exception: continue
        code = row[idx['sku货号']].strip()
        if not code: continue
        try:
            q = float(row[idx['销售数量']] or 0); a = float(row[idx['实收金额']] or 0)
            c = float(row[idx['销售成本']] or 0)
        except Exception: continue
        s = sku.setdefault(code, {'name': row[idx['商品名称']].strip(), 'm': {}, 'cm': {}, 'd': {}})
        mm = s['m'].setdefault(mon, [0.0, 0.0])
        mm[0] += q; mm[1] += a
        s['cm'][mon] = s['cm'].get(mon, 0.0) + c
        s['d'][d] = s['d'].get(d, 0.0) + a

_root = os.environ.get('ZKN_PROJ_ROOT') or r'C:/Users/L/WorkBuddy/2026-06-16-11-02-47/jinan-dashboard'
json.dump(sku, open(os.path.join(_root,'sku_season_tools/sku.json'),'w',encoding='utf-8'), ensure_ascii=False)
print('SKU 总数', len(sku))
for mon,_ in MONTHS:
    t = sum(v['m'].get(mon,[0,0])[1] for v in sku.values())
    print(mon, f'{t:,.2f}', '有销SKU', sum(1 for v in sku.values() if v['m'].get(mon,[0,0])[1]>0))
