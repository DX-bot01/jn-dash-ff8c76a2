# -*- coding: utf-8 -*-
"""
生成 11 月任务跟进台数据：data/followup-2026-11.json
包含：销售任务（门店/区域）+ 储值任务 + 单品任务 + 11/1-2 已发生实况
"""
import csv, io, json, re, collections, os

_ROOT = os.environ.get('ZKN_PROJ_ROOT') or r'C:/Users/L/WorkBuddy/2026-06-16-11-02-47/jinan-dashboard'
BASE_D = os.environ.get('ZKN_DATA_DIR') or r'D:/zkn/济南/数据'
OUT = os.path.join(_ROOT, 'data/followup-2026-11.json')
SKUJ = os.path.join(_ROOT, 'sku_season_tools/sku.json')

def load(fn, datecol='日期'):
    raw = open(os.path.join(BASE_D, fn), 'rb').read()
    for enc in ('utf-8-sig', 'gbk', 'utf-8'):
        try:
            t = raw.decode(enc); break
        except UnicodeDecodeError:
            continue
    rows = list(csv.reader(io.StringIO(t)))
    hdr = None; body = []
    for r in rows:
        if r and r[0].strip() == datecol:
            hdr = {k: i for i, k in enumerate(r)}; continue
        if r and r[0].strip() in ('客单分析报表', ''):
            continue
        if hdr and r and r[0].strip():
            try:
                int(r[0].strip().replace('/', '-').split('-')[0])
            except Exception:
                continue
            body.append(r)
    return hdr, body

def norm(n):
    n = n.strip()
    n = re.sub(r'（停用）|\(停用\)', '', n)
    n = re.sub(r'（一）|\(一\)', '', n)
    # 伴山居切店：2026-11 换主体后新档案名去掉「城投」，归一到任务表标准名
    # （必须与跟进台 HTML 的 normStore 逐字符一致）
    if n in ('济南伴山居店', '济南伴山居'):
        n = '济南城投伴山居店'
    n = n.replace('济南', '')
    if n.endswith('店'):
        n = n[:-1]
    return n

def dt(s):
    p = s.strip().replace('/', '-').split('-')
    return '%04d-%02d-%02d' % (int(p[0]), int(p[1]), int(p[2]))

# ---------- 1. 任务配置（⚠️ 本工具绑定 11 月单品三线任务，月份固定，勿跟随最新月） ----------
import glob as _glob
_tg_path = os.path.join(os.environ.get('ZKN_TASK_DIR') or r'D:/zkn/济南/任务配置', 'targets-2026-11.json')
print('│  任务配置:', _tg_path)
tg = json.load(io.open(_tg_path, encoding='utf-8'))
stores_cfg = tg['stores']
MONTH_TARGET = tg['month_target']
MONTH_SPRINT = tg['month_sprint_target']
DAYS = int(tg.get('_meta', {}).get('month_days') or 30)

# ---------- 2. 10 月基准（销售/充值） ----------
h, b = load('2026-10_充值销售汇总.csv'); chg10 = collections.Counter()
for r in b:
    chg10[norm(r[h['门店名称']])] += float(r[h['实付金额']] or 0)
h2, b2 = load('2026-10_客单分析报表.csv', '时间'); sale10 = collections.Counter()
for r in b2:
    sale10[norm(r[h2['门店名称']])] += float(r[h2['实收金额']] or 0)
OCT_SALES = sum(sale10.values()); OCT_CHG = sum(chg10.values())
OCT_PEN = OCT_CHG / OCT_SALES * 100

# ---------- 3. 储值任务：梯度提升 + 归一到目标渗透率 ----------
# 目标渗透率：基础 = 11.17% -> 12.20%；冲刺 = 13.20%
TGT_PEN_BASE = 12.50
TGT_PEN_SPRINT = 13.50
CHARGE_BASE = MONTH_TARGET * TGT_PEN_BASE / 100
CHARGE_SPRINT = MONTH_TARGET * TGT_PEN_SPRINT / 100

raw = {}
for full, v in stores_cfg.items():
    k = norm(full)
    s10 = sale10.get(k, 0.0); c10 = chg10.get(k, 0.0)
    pen = (c10 / s10 * 100) if s10 else OCT_PEN
    raw[k] = dict(full=full, area=v['area'], target=v['target'], sprint=v['sprint'],
                  oct_sale=s10, oct_chg=c10, oct_pen=pen,
                  base=v['target'] * pen / 100,                      # 维持当前渗透率所需充值
                  w=max(TGT_PEN_BASE - pen, 0.5))                    # 低渗透店权重高

# 分配逻辑：先让每家「维持当前渗透率」，再把缺口按权重分给低渗透店
# 好处：高渗透店不会被拉低（北徐 28.36% 不会掉到 27%），低渗透店吃增量，可解释
total_base = sum(r['base'] for r in raw.values())
extra = CHARGE_BASE - total_base
wt = sum(r['w'] for r in raw.values())
for r in raw.values():
    if extra >= 0:
        r['charge_t'] = r['base'] + extra * r['w'] / wt
    else:
        r['charge_t'] = r['base'] * (CHARGE_BASE / total_base)
    r['tpen'] = r['charge_t'] / r['target'] * 100

# 尾差并入最大店，保证 Σ = CHARGE_BASE
diff = CHARGE_BASE - sum(r['charge_t'] for r in raw.values())
biggest = max(raw.values(), key=lambda r: r['charge_t'])
biggest['charge_t'] += diff
biggest['tpen'] = biggest['charge_t'] / biggest['target'] * 100

# 冲刺储值：同比例放大
for r in raw.values():
    r['charge_s'] = r['charge_t'] * CHARGE_SPRINT / CHARGE_BASE

AREA_MGR = {'一区': '刘志远', '二区': '古子箴', '三区': '高硕', '四区': '张韩'}

# ---------- 4. 单品任务 ----------
# 口径：目标 = 基线(10月) × (1 + 季节增幅)，除两个「件数品」按店日均件×930×单价锁定
# 排除规则很重要：调味品曾误吞精酿啤酒 7,022；面点曾误吞旺仔小馒头 2,708
skujson = json.load(io.open(SKUJ, encoding='utf-8'))

SKU_TASKS = [
    dict(id='wm', kind='sku', code='10511020', label='折扣牛五常大米（新）5kg',
         price=39.41, qty_per_store_day=1.60, unit='件',
         note='新品铺开+冬季囤粮双击，店日均件 0.46→1.31，目标 1.60'),
    dict(id='hf', kind='sku', code='10642028', label='惠枫原生木浆卫生纸3000g',
         price=19.59, qty_per_store_day=3.50, unit='件',
         note='换品完成（云冈退市），10月底日均已翻倍，目标保守设 3.50 防回落'),
    dict(id='oil', kind='kw', kws=['花生油'], exclude_kws=[], ratio=0.30,
         label='花生油组合（鲁花5L+折扣牛5L+喜燕6.16L）', unit='元',
         note='冬季囤油，高客单（79.9/99.9/139.9 三档并排）'),
    dict(id='bj', kind='kw',
         kws=['白酒', '汾酒', '牛栏山', '兰陵', '习酒', '尖庄', '趵突泉', '扳倒井', '古井',
              '小郎酒', '绵柔', '劲酒', '汾杏', '二锅头', '高粱酒', '海之蓝', '西凤', '顺品郎'],
         exclude_kws=[], ratio=0.08, label='白酒组合（汾酒42/牛栏山/劲酒）', unit='元',
         note='金额效率第一（43元/件），11/20 起年会礼盒'),
    dict(id='hg', kind='kw', kws=['火锅', '丸子', '虾滑', '肥牛', '羊肉卷', '毛肚', '底料', '撒尿', '鱼豆腐'],
         exclude_kws=[], ratio=0.30, label='火锅料/丸子组合', unit='元',
         note='11/7 前成堆，11/8 降温做试吃；肉片/虾滑回端架主位'),
    dict(id='mb', kind='kw', kws=['面包', '吐司', '蛋糕', '桃李', '蛋挞', '欧包'],
         exclude_kws=[], ratio=0.10, label='面包糕点组合（蛋挞+桃李）', unit='元',
         note='6:30-9:00 早餐位：蛋挞+面包+鲜奶三件套'),
    dict(id='tw', kind='kw', kws=['酱油', '味极鲜', '香油', '陈醋', '料酒', '蚝油', '鸡精', '味精'],
         exclude_kws=['啤酒', '精酿', '白啤', '原浆'], ratio=0.18,
         label='调味品组合（味达美+崔字香油）', unit='元',
         note='炖煮场景，香油挂「火锅蘸料 DIY」牌'),
    dict(id='xn', kind='kw', kws=['鲜牛奶', '悦鲜活', '一斤鲜', '巴氏', '屋顶'],
         exclude_kws=[], ratio=0.20, label='低温鲜奶组合（君乐宝一斤鲜等）', unit='元',
         note='冷链第一层，与面包/蛋挞组早餐套餐'),
    dict(id='mf', kind='kw', kws=['面粉', '小麦粉', '特精粉'],
         exclude_kws=[], ratio=0.18, label='面粉组合（五得利+中裕）', unit='元',
         note='与米/油同堆头，做「包饺子季」主题'),
    dict(id='zp', kind='kw', kws=['卫生纸', '卷纸', '抽纸', '面巾纸', '手帕纸', '厨房纸'],
         exclude_kws=['惠枫'], exclude=['10642028'], ratio=0.06,
         label='纸品其他（牛造/清风/顺清柔）', unit='元',
         note='顺清柔抽纸 +21.4%，感冒季小堆头'),
    dict(id='sj', kind='kw', kws=['水饺', '汤圆', '馄饨', '云吞'],
         exclude_kws=[], ratio=0.15, label='速冻水饺汤圆', unit='元',
         note='三档价位（5.5/10.7/28.9）并排，别只留低价'),
    dict(id='md', kind='kw', kws=['包子', '馒头', '手抓饼', '馅饼', '花卷', '烧麦'],
         exclude_kws=['旺仔'], ratio=0.30, label='面点/手抓饼', unit='元',
         note='早餐场景补位，与低温奶同柜'),
]

STORE_DAYS = len(stores_cfg) * DAYS   # 31 × 30 = 930

def sku_match(name, code, task):
    if task['kind'] == 'sku':
        return code == task['code']
    if code in task.get('exclude', []):
        return False
    if any(k in name for k in task.get('exclude_kws', [])):
        return False
    return any(k in name for k in task['kws'])

def acc_month(mon, tasks):
    out = {t['id']: dict(amt=0.0, qty=0.0) for t in tasks}
    for code, v in skujson.items():
        mm = v['m'].get(mon)
        if not mm:
            continue
        nm = v['name']
        for t in tasks:
            if sku_match(nm, code, t):
                out[t['id']]['amt'] += mm[1]
                out[t['id']]['qty'] += mm[0]
                break   # 首次匹配即停，避免重复计入
    return out

oct_acc = acc_month('2026-10', SKU_TASKS)
nov_acc = acc_month('2026-11', SKU_TASKS)

for t in SKU_TASKS:
    t['oct_amt'] = round(oct_acc[t['id']]['amt'], 2)
    t['oct_qty'] = round(oct_acc[t['id']]['qty'], 2)
    t['nov_amt'] = round(nov_acc[t['id']]['amt'], 2)     # 11/1-2 累计
    t['nov_qty'] = round(nov_acc[t['id']]['qty'], 2)
    if t['kind'] == 'sku':
        t['target_qty'] = round(t['qty_per_store_day'] * STORE_DAYS, 0)
        t['target_amt'] = round(t['target_qty'] * t['price'], 2)
        t['target_ratio'] = round((t['target_amt'] / t['oct_amt'] - 1) * 100, 2) if t['oct_amt'] else None
    else:
        t['target_amt'] = round(t['oct_amt'] * (1 + t['ratio']), 2)
        t['target_qty'] = 0.0
        t['target_ratio'] = round(t['ratio'] * 100, 2)
    t['daily_t'] = round(t['target_amt'] / DAYS, 2)
    # 门店级目标 = 全区目标 × 该店销售任务占比
    t['by_store'] = {norm(f): round(t['target_amt'] * v['target'] / MONTH_TARGET, 2)
                     for f, v in stores_cfg.items()}

# ---------- 5. 11/1-2 逐日实况 ----------
h, b = load('2026-11_充值销售汇总.csv'); chg_daily = collections.defaultdict(lambda: collections.Counter())
for r in b:
    chg_daily[dt(r[0])][norm(r[h['门店名称']])] += float(r[h['实付金额']] or 0)
h2, b2 = load('2026-11_客单分析报表.csv', '时间'); sale_daily = collections.defaultdict(lambda: collections.Counter())
for r in b2:
    sale_daily[dt(r[0])][norm(r[h2['门店名称']])] += float(r[h2['实收金额']] or 0)

daily = []
for d in sorted(sale_daily):
    daily.append(dict(
        date=d,
        sales=round(sum(sale_daily[d].values()), 2),
        charge=round(sum(chg_daily.get(d, {}).values()), 2),
        stores={k: round(v, 2) for k, v in sale_daily[d].items()},
        charges={k: round(v, 2) for k, v in chg_daily.get(d, {}).items()},
    ))

# ---------- 6. 组装 ----------
stores = []
for k, r in raw.items():
    stores.append(dict(
        name=r['full'], short=k, area=r['area'], mgr=AREA_MGR.get(r['area'], ''),
        target=round(r['target'], 2), sprint=round(r['sprint'], 2),
        charge_target=round(r['charge_t'], 2), charge_sprint=round(r['charge_s'], 2),
        oct_sale=round(r['oct_sale'], 2), oct_charge=round(r['oct_chg'], 2),
        oct_pen=round(r['oct_pen'], 2), tgt_pen=round(r['tpen'], 2),
    ))
stores.sort(key=lambda s: (s['area'], -s['target']))

# 区域汇总
areas = []
for a in ('一区', '二区', '三区', '四区'):
    ss = [s for s in stores if s['area'] == a]
    areas.append(dict(
        name=a, mgr=AREA_MGR[a], n=len(ss),
        target=round(sum(s['target'] for s in ss), 2),
        sprint=round(sum(s['sprint'] for s in ss), 2),
        charge_target=round(sum(s['charge_target'] for s in ss), 2),
        oct_sale=round(sum(s['oct_sale'] for s in ss), 2),
        oct_charge=round(sum(s['oct_charge'] for s in ss), 2),
    ))

cum_sales = sum(x['sales'] for x in daily)
cum_charge = sum(x['charge'] for x in daily)

data = dict(
    meta=dict(
        month='2026-11', days=DAYS, days_elapsed=len(daily), through=daily[-1]['date'] if daily else '',
        target=round(MONTH_TARGET, 2), sprint=round(MONTH_SPRINT, 2),
        daily_target=round(MONTH_TARGET / DAYS, 2),
        oct_sales=round(OCT_SALES, 2), oct_pen=round(OCT_PEN, 2),
        charge_base=round(CHARGE_BASE, 2), charge_sprint=round(CHARGE_SPRINT, 2),
        charge_tgt_pen=TGT_PEN_BASE, charge_tgt_pen_sprint=TGT_PEN_SPRINT,
        cum_sales=round(cum_sales, 2), cum_charge=round(cum_charge, 2),
    ),
    areas=areas,
    stores=stores,
    skus=SKU_TASKS,
    daily=daily,
)

json.dump(data, io.open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))

# ---------- 7. 自检 ----------
print('=== 自检 ===')
print('门店数 %d（应 31）' % len(stores))
print('销售任务合计 %.2f（应 %.2f）差 %.2f' % (
    sum(s['target'] for s in stores), MONTH_TARGET, sum(s['target'] for s in stores) - MONTH_TARGET))
print('储值任务合计 %.2f（应 %.2f）差 %.2f' % (
    sum(s['charge_target'] for s in stores), CHARGE_BASE, sum(s['charge_target'] for s in stores) - CHARGE_BASE))
print('储值渗透率 %.2f%%（目标 %.2f%%）' % (
    sum(s['charge_target'] for s in stores) / MONTH_TARGET * 100, TGT_PEN_BASE))
print('区域销售合计 %.2f  差 %.2f' % (sum(a['target'] for a in areas), sum(a['target'] for a in areas) - MONTH_TARGET))
print('单品任务合计 %.2f  占销售 %.2f%%' % (
    sum(t['target_amt'] for t in SKU_TASKS), sum(t['target_amt'] for t in SKU_TASKS) / MONTH_TARGET * 100))
print('单品 10 月基线合计 %.2f' % sum(t['oct_amt'] for t in SKU_TASKS))
print('单品 11/1-%d 累计 %.2f' % (len(daily), sum(t['nov_amt'] for t in SKU_TASKS)))
print('逐日 %d 天：销售累计 %.2f｜充值累计 %.2f' % (len(daily), cum_sales, cum_charge))
print()
print('%-28s %10s %10s %9s %8s' % ('单品/组合', '11月目标', '10月基线', '11/1-2累计', '需增'))
for t in SKU_TASKS:
    need = (t['target_amt'] / t['oct_amt'] - 1) * 100 if t['oct_amt'] else None
    print('%-28s %10.0f %10.0f %9.0f %8s' % (
        t['label'][:26], t['target_amt'], t['oct_amt'], t['nov_amt'],
        ('%+.1f%%' % need) if need is not None else 'NEW'))
print()
print('%-12s %4s %10s %10s %9s %9s %7s' % ('店', '区', '销售任务', '储值任务', '10月充值', '目标渗透', '当前渗透'))
for s in stores[:8]:
    print('%-12s %4s %10.0f %10.0f %9.0f %8.2f%% %7.2f%%' % (
        s['short'], s['area'], s['target'], s['charge_target'], s['oct_charge'], s['tgt_pen'], s['oct_pen']))
print('...')
print('输出 →', OUT, '%.1f KB' % (os.path.getsize(OUT) / 1024))
