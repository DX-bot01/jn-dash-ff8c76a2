# -*- coding: utf-8 -*-
import json
sk=json.load(open(r'C:/Users/L/WorkBuddy/2026-06-16-11-02-47/jinan-dashboard/sku_season_tools/sku.json',encoding='utf-8'))
PAIR=[('2026-11-01','2026-10-25'),('2026-11-02','2026-10-26')]
N=31; D=30
def m(v,mm):
    x=v['m'].get(mm); return (x[0],x[1]) if x else (0.0,0.0)
code2={c:v for c,v in sk.items()}
want=['10701007','10511020','10642028','10501002','10351062','10151004','10371012','10371004','10371005',
      '10281119','10281105','10261024','10271018','10101020','10101021','10101028','10271016',
      '11021034','10331117','10331132','10511013','10541009','10481010','10351004','10101007']
print('%-9s %-26s %8s %7s %8s %8s %7s %7s %8s'%('code','name','10月元','10月件','单价','10月店日件','11月店日件','同期店日件','增速'))
for c in want:
    v=code2.get(c)
    if not v: print('MISS',c); continue
    q10,a10=m(v,'2026-10'); q11,a11=m(v,'2026-11')
    a=sum(v['d'].get(x,0) for x,_ in PAIR); b=sum(v['d'].get(y,0) for _,y in PAIR)
    p=a10/q10 if q10 else 0
    # 店日均件（10月按31天x31店）
    d10=q10/31/N
    d11=(q11/2)/N if q11 else 0
    # 同期件数：用同期金额/单价
    dsp=(b/p/2/N) if p else 0
    g=(a/b-1)*100 if b>0 else None
    print('%-9s %-26s %8.0f %7.0f %8.2f %9.2f %9.2f %9.2f %8s'%(c,v['name'][:24],a10,q10,p,d10,d11,dsp,'%+.1f%%'%g if g is not None else 'NEW'))
print()
# 冻品相关（其他类）
print('=== 冻品相关 SKU（11月首2日 vs 同期） ===')
rows=[]
for c,v in sk.items():
    nm=v['name']
    if not any(k in nm for k in ['羊肉','肥牛','牛肉片','虾滑','丸','鱼豆腐','冻','酥肉','鸡柳','鸡块','鸡米花']): continue
    a=sum(v['d'].get(x,0) for x,_ in PAIR); b=sum(v['d'].get(y,0) for _,y in PAIR)
    q10,a10=m(v,'2026-10')
    if max(a,b)<80: continue
    rows.append((a+b,nm,a,b,(a/b-1)*100 if b>0 else None,a10,q10))
for _,nm,a,b,g,a10,q10 in sorted(rows,reverse=True)[:22]:
    print('%-30s 11月 %7.0f 同期 %7.0f %8s | 10月 %7.0f元'%(nm[:28],a,b,'%+.1f%%'%g if g is not None else 'NEW',a10))
