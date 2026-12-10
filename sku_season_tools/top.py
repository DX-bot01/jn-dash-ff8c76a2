# -*- coding: utf-8 -*-
import json
sk = json.load(open(r'C:/Users/L/WorkBuddy/2026-06-16-11-02-47/jinan-dashboard/sku_season_tools/sku.json', encoding='utf-8'))
PAIR = [('2026-11-01','2026-10-25'), ('2026-11-02','2026-10-26')]
def amt(v, mon): return v['m'].get(mon,[0,0])[1]
def qty(v, mon): return v['m'].get(mon,[0,0])[0]
def paired(v):
    a = sum(v['d'].get(x,0) for x,_ in PAIR); b = sum(v['d'].get(y,0) for _,y in PAIR)
    return a, b
rows=[]
for c,v in sk.items():
    o10 = amt(v,'2026-10'); 
    if o10 < 1500: continue
    a,b = paired(v)
    g = (a/b-1) if b>0 else None
    rows.append(dict(code=c,name=v['name'],o8=amt(v,'2026-08'),o9=amt(v,'2026-09'),o10=o10,
                     q10=qty(v,'2026-10'),q11=qty(v,'2026-11'),a11=a,b10=b,g=g,
                     nov=amt(v,'2026-11')))
rows.sort(key=lambda r:-r['o10'])
tot10 = sum(amt(v,'2026-10') for v in sk.values())
print('10月总实收 %.2f, 门槛>=1500 的SKU数 %d, 占10月 %.1f%%'%(tot10,len(rows),sum(r['o10'] for r in rows)/tot10*100))
print('%-9s %-30s %9s %9s %9s %8s %8s %7s'%('code','name','8月','9月','10月','11月2天','同期2天','增速'))
for r in rows[:60]:
    g = '%+.1f%%'%(r['g']*100) if r['g'] is not None else '—'
    print('%-9s %-30s %9.0f %9.0f %9.0f %8.0f %8.0f %7s'%(r['code'],r['name'][:28],r['o8'],r['o9'],r['o10'],r['a11'],r['b10'],g))
