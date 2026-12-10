#!/usr/bin/env python3
"""
Extra analysis data generator for preview modules.
Generates analysis_preview_{daily,weekly,monthly}.json — one per period.
用法: python convert_extra.py           → 全部三个周期
      python convert_extra.py daily     → 仅日报
      python convert_extra.py weekly    → 仅周报
      python convert_extra.py monthly   → 仅月报
"""
import csv, json, sys, calendar as cal
from datetime import date, datetime, timedelta
from collections import defaultdict
from pathlib import Path

BASE_DIR = Path(__file__).parent
DATA_DIR = Path("D:/zkn/济南/数据")
TASK_DIR = Path("D:/zkn/济南/任务配置")
OUTPUT_DIR = BASE_DIR / "data"

# ── 工具函数 ──
def strip(s):
    return (s or '').strip().lstrip('\ufeff').strip('"')

def find_file(name_hint):
    if not DATA_DIR.exists(): return None
    for f in sorted(DATA_DIR.glob("*.csv")):
        if f.name.startswith('~$'): continue
        if name_hint in f.name: return f
    return None

def detect_encoding(csv_path):
    for enc in ('utf-8-sig', 'utf-8', 'gbk', 'gb2312', 'gb18030'):
        try:
            with open(csv_path, 'r', encoding=enc) as f: f.readline()
            return enc
        except: continue
    return 'gbk'

def parse_date(d):
    d = strip(d)
    for fmt in ('%Y-%m-%d', '%Y/%m/%d', '%Y/%-m/%-d'):
        try: return datetime.strptime(d, fmt).date()
        except: continue
    return None

STORE_NAME_CANONICAL = {
    '济南中海山湖壹号店': '济南中海山湖壹号店（一）',
    '济南中海山湖壹号店（停用）': '济南中海山湖壹号店（一）',
    '济南万科城店': '济南万科城店（一）',
    '济南万科城店（停用）': '济南万科城店（一）',
}

def canonical_store_name(name):
    name = name.strip()
    return STORE_NAME_CANONICAL.get(name, name)

# ── 加载 targets ──
def load_targets():
    for p in [TASK_DIR / "targets.json", OUTPUT_DIR / "targets.json"]:
        if p.exists():
            with open(p, 'r', encoding='utf-8') as f:
                return json.load(f)
    return {"stores": {}}

# ═══════════════════════════════════════════════════
#  CSV 解析（与 convert.py 一致）
# ═══════════════════════════════════════════════════

def parse_store_csv(csv_path, date_filter=None):
    if not csv_path or not csv_path.exists(): return []
    enc = detect_encoding(csv_path)
    rows = []
    with open(csv_path, 'r', encoding=enc) as f:
        raw = f.read()
        lines = raw.split('\n')
        header_idx = None
        for i, line in enumerate(lines):
            if '门店名称' in line and '实收金额' in line:
                header_idx = i; break
        if header_idx is None: return rows
        reader = csv.DictReader(lines[header_idx:])
        for row in reader:
            d = parse_date(row.get('时间', row.get('日期', '')))
            if not d: continue
            if date_filter:
                if isinstance(date_filter, (list, tuple)):
                    if not (date_filter[0] <= d <= date_filter[1]): continue
                elif d != date_filter: continue
            rows.append({
                'date': d,
                'store': canonical_store_name(strip(row.get('门店名称', ''))),
                'revenue': float(row.get('实收金额', 0) or 0),
                'orders': int(float(row.get('订单数', 0) or 0)),
            })
    return rows

def parse_recharge_csv(csv_path, date_filter=None):
    if not csv_path or not csv_path.exists(): return []
    enc = detect_encoding(csv_path)
    rows = []
    with open(csv_path, 'r', encoding=enc) as f:
        reader = csv.DictReader(f)
        for row in reader:
            d = parse_date(row.get('日期', row.get('时间', '')))
            if not d: continue
            if date_filter:
                if isinstance(date_filter, (list, tuple)):
                    if not (date_filter[0] <= d <= date_filter[1]): continue
                elif d != date_filter: continue
            rows.append({
                'date': d,
                'store': canonical_store_name(strip(row.get('门店名称', ''))),
                'paid': float(row.get('实付金额', 0) or 0),
                'received': float(row.get('到账金额', 0) or 0),
            })
    return rows

def parse_category_csv(csv_path, date_filter=None):
    if not csv_path or not csv_path.exists(): return []
    enc = detect_encoding(csv_path)
    rows = []
    with open(csv_path, 'r', encoding=enc) as f:
        reader = csv.DictReader(f)
        for row in reader:
            d = parse_date(row.get('日期', row.get('时间', '')))
            if not d: continue
            if date_filter:
                if isinstance(date_filter, (list, tuple)):
                    if not (date_filter[0] <= d <= date_filter[1]): continue
                elif d != date_filter: continue
            rows.append({
                'date': d,
                'store': canonical_store_name(strip(row.get('门店名称', ''))),
                'category': strip(row.get('二级类别', '')),
                'revenue': float(row.get('实收金额', 0) or 0),
            })
    return rows

# ═══════════════════════════════════════════════════
#  分析计算（通用 - 接受任意日期范围）
# ═══════════════════════════════════════════════════

def build_analysis(targets, store_rows, rec_rows, cat_rows,
                   prev_store_rows, prev_rec_rows, prev_cat_rows,
                   cur_range, prev_range, period_label):
    """为任意周期生成4个分析模块的数据"""
    target_stores = targets.get('stores', {})
    store_area = {name: info.get('area', '') for name, info in target_stores.items()}
    month_days = cal.monthrange(cur_range[0].year, cur_range[0].month)[1]

    # ── 1. 充值分析 ──
    cur_by_store = defaultdict(lambda: {'paid': 0, 'received': 0})
    for r in rec_rows:
        if cur_range[0] <= r['date'] <= cur_range[1]:
            cur_by_store[r['store']]['paid'] += r['paid']
            cur_by_store[r['store']]['received'] += r['received']

    prev_by_store = defaultdict(lambda: {'paid': 0, 'received': 0})
    for r in prev_rec_rows:
        if prev_range[0] <= r['date'] <= prev_range[1]:
            prev_by_store[r['store']]['paid'] += r['paid']
            prev_by_store[r['store']]['received'] += r['received']

    total_paid = round(sum(v['paid'] for v in cur_by_store.values()), 2)
    total_received = round(sum(v['received'] for v in cur_by_store.values()), 2)
    arrival_rate = round(total_received / total_paid * 100, 2) if total_paid > 0 else 0
    prev_total_paid = round(sum(v['paid'] for v in prev_by_store.values()), 2)
    prev_total_received = round(sum(v['received'] for v in prev_by_store.values()), 2)

    recharge_stores = []
    for name in sorted(cur_by_store.keys()):
        d = cur_by_store[name]
        recharge_stores.append({
            'name': name,
            'area': target_stores.get(name, {}).get('area', ''),
            'paid': round(d['paid'], 2),
            'received': round(d['received'], 2),
            'arrival_rate': round(d['received'] / d['paid'] * 100, 2) if d['paid'] > 0 else 0,
        })
    recharge_stores.sort(key=lambda x: -x['received'])

    recharge_analysis = {
        'total_paid': total_paid,
        'total_received': total_received,
        'arrival_rate': arrival_rate,
        'last_total_paid': prev_total_paid,
        'last_total_received': prev_total_received,
        'stores': recharge_stores,
    }

    # ── 2. 客单价趋势（一区 vs 二区）──
    daily_area = defaultdict(lambda: defaultdict(lambda: {'revenue': 0, 'orders': 0}))
    for r in store_rows:
        area = store_area.get(r['store'], '')
        if area in ('一区', '二区') and cur_range[0] <= r['date'] <= cur_range[1]:
            daily_area[r['date']][area]['revenue'] += r['revenue']
            daily_area[r['date']][area]['orders'] += r['orders']

    dates_sorted = sorted(daily_area.keys())
    avg_bill_trend = {
        'dates': [d.strftime('%m/%d') for d in dates_sorted],
        '一区': [],
        '二区': [],
    }
    for d in dates_sorted:
        for area in ('一区', '二区'):
            data = daily_area[d][area]
            avg = round(data['revenue'] / data['orders'], 2) if data['orders'] > 0 else 0
            avg_bill_trend[area].append(avg)

    # ── 3. 类别结构变化 ──
    cur_by_cat = defaultdict(float)
    for r in cat_rows:
        if cur_range[0] <= r['date'] <= cur_range[1]:
            cur_by_cat[r['category']] += r['revenue']
    cur_total = sum(cur_by_cat.values())

    prev_by_cat = defaultdict(float)
    for r in prev_cat_rows:
        if prev_range[0] <= r['date'] <= prev_range[1]:
            prev_by_cat[r['category']] += r['revenue']
    prev_total = sum(prev_by_cat.values())

    all_cats = sorted(set(list(cur_by_cat.keys()) + list(prev_by_cat.keys())))
    category_change = []
    for cat in all_cats:
        cur_s = cur_by_cat.get(cat, 0)
        prev_s = prev_by_cat.get(cat, 0)
        cur_share = round(cur_s / cur_total * 100, 2) if cur_total > 0 else 0
        prev_share = round(prev_s / prev_total * 100, 2) if prev_total > 0 else 0
        share_change = round(cur_share - prev_share, 2)
        growth = round((cur_s - prev_s) / prev_s * 100, 2) if prev_s > 0 else 0
        category_change.append({
            'name': cat,
            'cur_sales': round(cur_s, 2),
            'prev_sales': round(prev_s, 2),
            'cur_share': cur_share,
            'prev_share': prev_share,
            'share_change': share_change,
            'growth': growth,
        })
    category_change.sort(key=lambda x: -x['cur_sales'])

    # ── 4. 门店健康度雷达（按区域）──
    store_sales = defaultdict(lambda: {'revenue': 0, 'orders': 0})
    for r in store_rows:
        if cur_range[0] <= r['date'] <= cur_range[1]:
            store_sales[r['store']]['revenue'] += r['revenue']
            store_sales[r['store']]['orders'] += r['orders']

    prev_sales = defaultdict(lambda: {'revenue': 0, 'orders': 0})
    for r in prev_store_rows:
        if prev_range[0] <= r['date'] <= prev_range[1]:
            prev_sales[r['store']]['revenue'] += r['revenue']
            prev_sales[r['store']]['orders'] += r['orders']

    # 目标缩放：日报=日均，周报=七天，月报=全月
    days_in_cur = (cur_range[1] - cur_range[0]).days + 1
    if days_in_cur == 1:
        scale = 1.0 / month_days  # 日均
    elif days_in_cur >= 28:
        scale = 1.0               # 月报
    else:
        scale = 7.0 / month_days  # 周报

    area_health = {}
    for name, info in target_stores.items():
        area = info.get('area', '')
        if area not in ('一区', '二区'): continue
        if area not in area_health:
            area_health[area] = {'sales': 0, 'target': 0, 'orders': 0, 'recharge': 0,
                                  'last_sales': 0, 'last_orders': 0, 'cnt': 0}

        s = store_sales.get(name, {'revenue': 0, 'orders': 0})
        ps_data = prev_sales.get(name, {'revenue': 0, 'orders': 0})
        rec = next((x for x in recharge_stores if x['name'] == name), None)
        scaled_target = round(info.get('target', 0) * scale, 2)

        area_health[area]['sales'] += s['revenue']
        area_health[area]['target'] += scaled_target
        area_health[area]['orders'] += s['orders']
        area_health[area]['recharge'] += rec['received'] if rec else 0
        area_health[area]['last_sales'] += ps_data['revenue']
        area_health[area]['last_orders'] += ps_data['orders']
        area_health[area]['cnt'] += 1

    store_health = {}
    for area, d in area_health.items():
        completion = round(d['sales'] / d['target'] * 100, 1) if d['target'] > 0 else 0
        avg_bill = round(d['sales'] / d['orders'], 2) if d['orders'] > 0 else 0
        orders_growth = round((d['orders'] - d['last_orders']) / d['last_orders'] * 100, 1) if d['last_orders'] > 0 else 0
        recharge_ratio = round(d['recharge'] / d['sales'] * 100, 2) if d['sales'] > 0 else 0
        sales_growth = round((d['sales'] - d['last_sales']) / d['last_sales'] * 100, 1) if d['last_sales'] > 0 else 0
        store_health[area] = {
            '完成率': completion,
            '客单价': avg_bill,
            '订单环比': orders_growth,
            '储值占比': recharge_ratio,
            '销售环比': sales_growth,
        }

    return {
        'period': period_label,
        'recharge_analysis': recharge_analysis,
        'avg_bill_trend': avg_bill_trend,
        'category_change': category_change,
        'store_health': store_health,
    }


def run(yesterday=None, modes=('daily', 'weekly', 'monthly')):
    if yesterday is None:
        yesterday = date.today() - timedelta(days=1)

    print("=" * 60)
    print("  分析数据生成器 (日报/周报/月报)")
    print("=" * 60)
    print(f"  基准日期: {yesterday.strftime('%Y-%m-%d')}")

    targets = load_targets()
    print(f"  门店配置: {len(targets.get('stores', {}))} 家")

    # 定位CSV
    cur_store_f = find_file("本月_客单分析报表")
    cur_cat_f   = find_file("本月_类别销售分析")
    cur_rec_f   = find_file("本月_充值销售汇总")
    prev_store_f = find_file("上月_客单分析报表")
    prev_cat_f  = find_file("上月_类别销售分析")
    prev_rec_f  = find_file("上月_充值销售汇总")

    if not cur_store_f:
        print("❌ 本月_客单分析报表.csv 未找到")
        return 1

    # ═══ 加载全部原始数据（不过滤日期，各周期自行切片） ═══
    store_cur  = parse_store_csv(cur_store_f)
    cat_cur    = parse_category_csv(cur_cat_f)
    rec_cur    = parse_recharge_csv(cur_rec_f)
    store_prev = parse_store_csv(prev_store_f) if prev_store_f else []
    cat_prev   = parse_category_csv(prev_cat_f) if prev_cat_f else []
    rec_prev   = parse_recharge_csv(prev_rec_f) if prev_rec_f else []

    print(f"\n  本月_客单分析: {len(store_cur)} 条")
    print(f"  本月_类别销售: {len(cat_cur)} 条")
    print(f"  本月_充值销售: {len(rec_cur)} 条")
    print(f"  上月_客单分析: {len(store_prev)} 条" if store_prev else "  上月_客单分析: 无")
    print(f"  上月_类别销售: {len(cat_prev)} 条" if cat_prev else "  上月_类别销售: 无")
    print(f"  上月_充值销售: {len(rec_prev)} 条" if rec_prev else "  上月_充值销售: 无")

    # ═══ 逐周期计算 ═══
    generated = []
    for mode in modes:
        print(f"\n── {mode} ──")

        if mode == 'daily':
            cur_start = yesterday
            cur_end   = yesterday
            prev_start = yesterday - timedelta(weeks=1)
            prev_end   = yesterday - timedelta(weeks=1)
            label = yesterday.strftime('%Y-%m-%d')

        elif mode == 'weekly':
            wd = yesterday.weekday()
            cur_start = yesterday - timedelta(days=wd)
            cur_end   = yesterday
            prev_start = cur_start - timedelta(weeks=1)
            prev_end   = cur_start - timedelta(days=1)
            label = f"{cur_start.strftime('%m/%d')}-{cur_end.strftime('%m/%d')}"

        elif mode == 'monthly':
            cur_start = yesterday.replace(day=1)
            cur_end   = yesterday
            prev_end   = cur_start - timedelta(days=1)
            prev_start = prev_end.replace(day=1)
            label = f"{cur_start.strftime('%Y年%m月')} 1-{cur_end.day}日"

        else:
            continue

        # 上期数据：优先从本月CSV找，找不到回退到上月
        prev_store_source = store_cur
        prev_cat_source   = cat_cur
        prev_rec_source   = rec_cur
        # 检查上期是否在本月数据中
        prev_in_cur = any(prev_start <= r['date'] <= prev_end for r in store_cur)
        if not prev_in_cur and store_prev:
            prev_store_source = store_prev
            prev_cat_source   = cat_prev
            prev_rec_source   = rec_prev

        print(f"  本期: {cur_start} ~ {cur_end}")
        print(f"  上期: {prev_start} ~ {prev_end}"
              + (" (回退上月)" if not prev_in_cur and store_prev else ""))

        result = build_analysis(
            targets,
            store_cur, rec_cur, cat_cur,
            prev_store_source, prev_rec_source, prev_cat_source,
            (cur_start, cur_end),
            (prev_start, prev_end),
            label,
        )
        result['generated'] = yesterday.strftime('%Y-%m-%d')

        out_path = OUTPUT_DIR / f"analysis_preview_{mode}.json"
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        with open(out_path, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)

        n_stores = len(result['recharge_analysis']['stores'])
        n_dates  = len(result['avg_bill_trend']['dates'])
        n_cats   = len(result['category_change'])
        n_areas  = len(result['store_health'])
        print(f"  ✅ {out_path.name}  充值:{n_stores}店  趋势:{n_dates}天  品类:{n_cats}  雷达:{n_areas}区")
        generated.append(out_path.name)

    print(f"\n{'=' * 60}")
    print(f"  ✅ 共生成 {len(generated)} 个文件: {', '.join(generated)}")
    print("=" * 60)
    return 0


if __name__ == '__main__':
    modes = ['daily', 'weekly', 'monthly']
    for i, a in enumerate(sys.argv):
        if a in ('daily', 'weekly', 'monthly'):
            modes = [a]
        if a == '--date' and i+1 < len(sys.argv):
            try:
                yesterday = datetime.strptime(sys.argv[i+1], '%Y-%m-%d').date()
            except ValueError:
                print(f"❌ 日期格式错误，应为 YYYY-MM-DD")
                exit(1)
    run(modes=modes)
