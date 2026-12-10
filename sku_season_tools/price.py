# -*- coding: utf-8 -*-
import json
sk=json.load(open(r'C:/Users/L/WorkBuddy/2026-06-16-11-02-47/jinan-dashboard/sku_season_tools/sku.json',encoding='utf-8'))
def stat(v,m):
    mm=v['m'].get(m); return (mm[0],mm[1]) if mm else (0,0)
for kw in ['啤酒','白酒','火锅','水饺','汤圆','大米','花生油','卫生纸','纯牛奶','鲜牛奶']:
    print('\n#####',kw)
    rows=[]
    for c,v in sk.items():
        if kw not in v['name']: continue
        q10,a10=stat(v,'2026-10'); q11,a11=stat(v,'2026-11')
        if a10<800: continue
        p10=a10/q10 if q10 else 0; p11=a11/q11 if q11 else 0
        rows.append((a10,v['name'],q10,a10,p10,q11,a11,p11))
    for a10,n,q10,a10,p10,q11,a11,p11 in sorted(rows,reverse=True)[:12]:
        print('%-30s 10月 %8.0f元 %6.0f件 单价%6.2f | 11月 %7.0f元 %5.0f件 单价%6.2f'%(n[:28],a10,q10,p10,a11,q11,p11))
