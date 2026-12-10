# -*- coding: utf-8 -*-
import json
sk = json.load(open(r'C:/Users/L/WorkBuddy/2026-06-16-11-02-47/jinan-dashboard/sku_season_tools/sku.json', encoding='utf-8'))
PAIR=[('2026-11-01','2026-10-25'),('2026-11-02','2026-10-26')]
def A(v,m): return v['m'].get(m,[0,0])[1]
def Q(v,m): return v['m'].get(m,[0,0])[0]
rows=[]
for c,v in sk.items():
    a=sum(v['d'].get(x,0) for x,_ in PAIR); b=sum(v['d'].get(y,0) for _,y in PAIR)
    if b<300 and a<300: continue
    rows.append(dict(code=c,name=v['name'],o8=A(v,'2026-08'),o9=A(v,'2026-09'),o10=A(v,'2026-10'),
        nv=A(v,'2026-11'),q11=Q(v,'2026-11'),q10=Q(v,'2026-10'),a=a,b=b,
        g=(a/b-1) if b>0 else None))
def show(rows,title,key,rev,n=40):
    print('\n===',title,'===')
    print('%-9s %-28s %8s %8s %8s %8s %8s %8s'%('code','name','8月','9月','10月','11月2天','同期','增速'))
    for r in sorted(rows,key=key,reverse=rev)[:n]:
        g='%+.1f%%'%(r['g']*100) if r['g'] is not None else 'NEW'
        print('%-9s %-28s %8.0f %8.0f %8.0f %8.0f %8.0f %8s'%(r['code'],r['name'][:26],r['o8'],r['o9'],r['o10'],r['nv'],r['b'],g))

# 上行榜：要求 10月>=1500 且 同期>=300
up=[r for r in rows if r['o10']>=1500 and r['b']>=300 and r['g'] is not None]
show(up,'季节上行榜（10月>=1500，同期>=300）',lambda r:r['g'],True,45)
dn=[r for r in rows if r['o10']>=1500 and r['b']>=300 and r['g'] is not None]
show(dn,'季节下行榜',lambda r:r['g'],False,30)
# 断档：10月>=3000 但 11月=0
gap=[r for r in rows if r['o10']>=3000 and r['nv']==0]
print('\n=== 10月有量、11月归零（疑似下架/断货/换品）===')
for r in sorted(gap,key=lambda r:-r['o10']):
    print('%-9s %-30s 10月 %8.0f  11月 0'%(r['code'],r['name'][:28],r['o10']))
print('\n断档合计 10月金额 %.0f'%sum(r['o10'] for r in gap))
