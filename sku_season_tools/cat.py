# -*- coding: utf-8 -*-
import csv, io, os, collections
BASE = r'D:/zkn/济南/数据'
def load(fn):
    raw=open(os.path.join(BASE,fn),'rb').read()
    for enc in ('utf-8-sig','gbk'):
        try: t=raw.decode(enc); break
        except: pass
    rows=list(csv.reader(io.StringIO(t))); hdr=None; body=[]
    for r in rows:
        if r and r[0].strip()=='日期': hdr={k:i for i,k in enumerate(r)}; continue
        if hdr and r and r[0].strip(): body.append(r)
    return hdr, body
def dateit(s):
    p=s.strip().replace('/','-').split('-'); return '%04d-%02d-%02d'%(int(p[0]),int(p[1]),int(p[2]))

def grab(fn):
    hdr,body=load(fn); out=collections.defaultdict(lambda: collections.defaultdict(float))
    for r in body:
        try: d=dateit(r[0])
        except: continue
        out[r[hdr['二级类别']]][d]+=float(r[hdr['实收金额']] or 0)
    return out

o= grab('2026-10_类别销售分析.csv'); n = grab('2026-11_类别销售分析.csv')
PAIR=[('2026-11-01','2026-10-25'),('2026-11-02','2026-10-26')]
cats=set(o)|set(n)
rows=[]
for c in cats:
    a=sum(n[c].get(x,0) for x,_ in PAIR); b=sum(o[c].get(y,0) for _,y in PAIR)
    late=sum(v for d,v in o[c].items() if '2026-10-20'<=d<='2026-10-31')
    rows.append((c,a,b,late))
A=sum(r[1] for r in rows); B=sum(r[2] for r in rows)
LA=sum(r[3] for r in rows)
print('周对齐: 11月首2日 %.2f vs 10/25-26 %.2f  (%.2f%%)'%(A,B,(A/B-1)*100))
print('%-12s %10s %10s %8s %7s %7s %8s'%('类别','11月2天','同期2天','增速','占比11','占比同期','pp'))
for c,a,b,late in sorted(rows,key=lambda r:-r[1]):
    g=(a/b-1)*100 if b>0 else None
    s1=a/A*100; s0=b/B*100 if B else 0
    gs='%+.1f%%'%g if g is not None else '—'
    print('%-12s %10.0f %10.0f %8s %6.2f%% %6.2f%% %+7.2f'%(c,a,b,gs,s1,s0,s1-s0))
print()
print('--- 10月20-31日 vs 全月 日均 ---')
for c,a,b,late in sorted(rows,key=lambda r:-r[3]):
    print('%-12s 10月下旬日均 %8.0f | 10月全月日均 %8.0f'%(c,late/12,sum(o[c].values())/31))
