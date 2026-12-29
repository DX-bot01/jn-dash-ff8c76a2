#!/usr/bin/env python3
r"""
济南区域 · 销售数据转换器 v5.0 (自动切片+环比版)
============================================================
新数据体系:
  D:\zkn\济南\数据\
    ├── 本月_客单分析报表.csv      ← 当月全量(含时间列)
    ├── 本月_类别销售分析.csv      ← 当月品类(含日期列)
    ├── 本月_充值销售汇总.csv      ← 当月储值(含日期列)
    ├── 上月_客单分析报表.csv      ← 上月全量(环比源)
    ├── 上月_类别销售分析.csv      ← 上月品类
    └── 上月_充值销售汇总.csv      ← 上月储值

切片逻辑:
  日报: 昨日 vs 上周同日(同星期)
  周报: 本周一~昨日 vs 上周一~周日
  月报: 本月1日~昨日 vs 上月全量

用法:
  python convert.py                  → 处理全部
  python convert.py --mode daily     → 仅日报
  python convert.py --date 2026-06-15 → 指定"昨日"
============================================================
"""

import csv, json, os, sys, re, statistics
from datetime import date, datetime, timedelta
from collections import defaultdict, Counter
from pathlib import Path

# ═══ 路径配置 ═══
BASE_DIR   = Path(__file__).parent
import os as _os
DATA_DIR   = Path(_os.environ.get('ZKN_DATA_DIR') or "D:/zkn/济南/数据")
TASK_DIR   = Path(_os.environ.get('ZKN_TASK_DIR') or "D:/zkn/济南/任务配置")
OUTPUT_DIR = BASE_DIR / "data"
HISTORY    = OUTPUT_DIR / "history"

# 默认: 昨日
DEFAULT_YESTERDAY = date.today() - timedelta(days=1)

# ═══════════════════════════════════════════════════
#  工具函数
# ═══════════════════════════════════════════════════

def strip(s):
    return (s or '').strip().lstrip('\ufeff').strip('"')

def find_file(name_hint):
    """在 DATA_DIR 中查找文件。
    ⚠️ 必须「前缀优先」：否则 hint='上月_客单分析报表' 会被 '上上月_客单分析报表' 抢先命中
       （子串包含 + 排序在前），导致上月数据被读成上上月。"""
    if not DATA_DIR.exists():
        return None
    cands = [f for f in sorted(DATA_DIR.glob("*.csv")) if not f.name.startswith('~$')]
    for f in cands:                       # 1) 前缀精确匹配
        if f.name.startswith(name_hint):
            return f
    for f in cands:                       # 2) 退化为包含匹配
        if name_hint in f.name:
            return f
    return None


# ═══════════════════════════════════════════════════
#  数据源发现：按「表头识别类型 + 日期归月」，文件名不再承担语义
#  （2026-10-04 起推荐命名： 2026-10_客单分析报表.csv / 2026-10_类别销售分析.csv ...）
#  同时兼容旧的 本月_/上月_/上上月_ 命名
# ═══════════════════════════════════════════════════

SRC_KINDS = ('store', 'cat', 'l3', 'rec', 'prod', 'hourly')
SRC_LABEL = {'store': '客单分析报表', 'cat': '类别销售分析', 'l3': '三级类别毛利分析',
             'rec': '充值销售汇总', 'prod': '商品销售分析', 'hourly': '商品时段销售分析'}


def sniff_kind(path):
    """按表头识别报表类型；识别不了返回 None"""
    try:
        enc = detect_encoding(path)
        with open(path, 'r', encoding=enc, errors='replace') as f:
            head = [f.readline() for _ in range(4)]
    except Exception:
        return None
    txt = '\n'.join(head[:3])
    if '小时' in txt:
        return 'hourly'
    if 'sku货号' in txt or 'SKU货号' in txt:
        return 'prod'
    # ⚠️ 必须排在 'cat' 之前：三级表同时含「二级类别」列，否则会被误判成二级表
    if '三级类别' in txt:
        return 'l3'
    if '二级类别' in txt:
        return 'cat'
    if '到账金额' in txt:
        return 'rec'
    if '门店名称' in txt and '客单价' in txt:
        return 'store'
    return None


def file_month(path):
    """从文件名提取 (年,月)；如 2026-10_客单分析报表.csv / 本月_…（无则 None）"""
    m = re.search(r'(20\d{2})[-_/年]?(0?[1-9]|1[0-2])[月_-]', path.name)
    if m:
        return (int(m.group(1)), int(m.group(2)))
    m = re.search(r'(20\d{2})[-_/](0[1-9]|1[0-2])\b', path.name)
    if m:
        return (int(m.group(1)), int(m.group(2)))
    return None


def _content_month(path, kind):
    """按内容日期归月（取众数）"""
    try:
        if kind == 'store':
            rows = parse_store_csv(path)
        elif kind == 'cat':
            rows = parse_category_csv(path)
        elif kind == 'l3':
            rows = parse_l3_csv(path)
        elif kind == 'rec':
            rows = parse_recharge_csv(path)
        elif kind == 'prod':
            rows = load_product_csv(path)
        else:
            return None
    except Exception:
        return None
    if not rows:
        return None
    c = Counter((r['date'].year, r['date'].month) for r in rows)
    return c.most_common(1)[0][0]


def csv_receipt_total(path):
    """轻量读取「实收金额」列合计（时段表无日期列时用于归月匹配）"""
    try:
        enc = detect_encoding(path)
        total = 0.0
        with open(path, 'r', encoding=enc, errors='replace') as f:
            f.readline()                      # 标题行「商品时段销售分析」
            rd = csv.DictReader(f)
            for row in rd:
                try:
                    total += float((row.get('实收金额') or '0').strip() or 0)
                except Exception:
                    pass
        return total
    except Exception:
        return 0.0


def month_source_index():
    """扫描数据盘 → {(年,月): {kind: Path}}
    优先级：文件名含月份 > 内容日期众数；时段表（无日期列）按「实收合计 ≈ 该月客单合计」匹配"""
    idx = defaultdict(dict)
    hourly_pending = []
    if not DATA_DIR.exists():
        return idx
    # 带月份的文件名优先级更高（排在后面 → 覆盖前面的同月同类型文件）
    for f in sorted(DATA_DIR.glob("*.csv"), key=lambda p: (file_month(p) is not None, p.name)):
        if f.name.startswith('~$'):
            continue
        kind = sniff_kind(f)
        if not kind:
            continue
        ym = file_month(f)
        if kind == 'hourly':
            hourly_pending.append((f, ym))
            continue
        if ym is None:
            ym = _content_month(f, kind)
        if ym:
            idx[ym][kind] = f                 # 后写入覆盖（sorted 保证确定）
    if hourly_pending:
        totals = {}
        for ym, kinds in idx.items():
            if kinds.get('store'):
                totals[ym] = sum(r['revenue'] for r in parse_store_csv(kinds['store']))
        for f, ym in hourly_pending:
            if ym and ym in idx:
                idx[ym]['hourly'] = f
                continue
            ht = csv_receipt_total(f)
            if not totals or ht <= 0:
                continue
            best = min(totals, key=lambda k: abs(totals[k] - ht))
            if abs(totals[best] - ht) <= max(1.0, totals[best] * 0.01):
                idx[best]['hourly'] = f
    return idx

def detect_encoding(csv_path):
    for enc in ('utf-8-sig', 'utf-8', 'gbk', 'gb2312', 'gb18030'):
        try:
            with open(csv_path, 'r', encoding=enc) as f:
                f.readline()
            return enc
        except (UnicodeDecodeError, UnicodeError):
            continue
    return 'gbk'

def parse_date(d):
    """解析日期: 2026-06-01 或 2026/6/1"""
    d = strip(d)
    for fmt in ('%Y-%m-%d', '%Y/%m/%d', '%Y/%-m/%-d'):
        try:
            return datetime.strptime(d, fmt).date()
        except ValueError:
            continue
    return None

def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        # 紧凑输出（不缩进）：体积约为 indent=2 的 55%，前端解析更快
        json.dump(data, f, ensure_ascii=False, separators=(',', ':'))

def fmt_money(v):
    return round(v, 2)

# 闭店/剔除门店：不计入任务、销售、品类、储值、时段等经营口径
EXCLUDED_STORES = {
    '济南梦世界店',
}

# ═══════════════════════════════════════════════════
#  Target 配置
# ═══════════════════════════════════════════════════

def load_targets():
    for p in [TASK_DIR / "targets.json", OUTPUT_DIR / "targets.json"]:
        if p.exists():
            with open(p, 'r', encoding='utf-8') as f:
                return json.load(f)
    return {"month_target": 0, "stores": {}}

def load_targets_for_month(ym):
    """按月份加载历史任务口径（月报两月环比用）。
    ym 形如 '2026-09'；依次尝试 任务配置/targets-<ym>.json、data/targets-<ym>.json。
    找不到返回 None（由调用方回退到当前 targets）。"""
    for p in [TASK_DIR / f"targets-{ym}.json", OUTPUT_DIR / f"targets-{ym}.json"]:
        if p.exists():
            try:
                with open(p, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception:
                return None
    return None

def ym_key(d):
    return (d.year, d.month)

def ym_str(k):
    return f"{k[0]:04d}-{k[1]:02d}"

def prev_ym_key(k):
    return (k[0] - 1, 12) if k[1] == 1 else (k[0], k[1] - 1)

def month_range(k):
    import calendar
    return date(k[0], k[1], 1), date(k[0], k[1], calendar.monthrange(k[0], k[1])[1])

# 门店名称归一化: CSV中同店异名映射到标准名
# 规则: '旧名/停用名' -> '标准名（与targets.json保持一致）'
# 新增同店合并规则时，直接在此追加即可
# ⚠️ 维护方式（换月只需改下面 31 个标准名）：
#   标准名 = 当月任务表《门店名称》列的原始写法（不带（一）后缀；梁王新城带「店」字）
#   程序自动为每个标准名生成 CSV 常见变体映射，避免手写上百行、遗漏变体导致目标重复计入
CANONICAL_BASE_NAMES = [
    '济南海信九麓府店',
    '济南鲁建小区店',
    '济南白马南路店',
    '济南绿地国际花都店',
    '济南文贤居店',
    '济南伟东新都店',
    '济南袁柳小区店',
    '济南文庄新居店',
    '济南阳光佳园店',
    '济南御山首府店',
    '济南御景台店',
    '济南仁华居店',
    '济南中海云著店',
    '济南中海山湖壹号店',
    '济南狮子张店',
    '济南春华居店',
    '济南北徐花园店',
    '济南香溢紫郡店',
    '济南香溢澜庭店',
    '济南天鸿万卷府店',
    '济南天鸿万象东方店',
    '济南梁王新城店',
    '济南中建新悦城店',
    '济南保利和塘悦色店',
    '济南祥泰城店',
    '济南万科城店',
    '济南祝甸东方花园店',
    '济南城投伴山居店',
    '济南泰悦赫府店',
    '济南锦绣泉城店',
    '济南南全福店',
]

STORE_NAME_CANONICAL = {}
for _n in CANONICAL_BASE_NAMES:
    STORE_NAME_CANONICAL[_n] = _n
    for _suf in ('（一）', '（二）', '（停用）', '（一）（停用）', '（二）（停用）'):
        STORE_NAME_CANONICAL[_n + _suf] = _n
    # ERP 有时缺「店」字（如「济南梁王新城」）
    if _n.endswith('店'):
        STORE_NAME_CANONICAL[_n[:-1]] = _n

# 个别特殊映射（ERP 写法与任务表差异较大时在此单独补）
# 伴山居「切店」：2026-11-12 起 ERP 换主体重新建档，老档案停用、去掉「城投」二字并挂「（一）」。
# 三种名字日期首尾接续（11/01-11/11 → 11/12-11/18 停用 → 11/18-11/22 新主体），是同一家店，
# 必须归一到同一个任务目标，否则会多出第 32 家店 → 落进「其他」区并套用默认 ¥120,000 目标。
STORE_NAME_CANONICAL.update({
    # 香溢紫郡「切店」：2026-12-28 起 ERP 出现「济南香溢紫郡店（二）」——同日销售落在（二）、
    # 月累计在标准名下，两条并存 → monthly.json 重复一行（目标 197,802.06 被计两次）。
    # （二）已由上面后缀循环归一到标准名，这里再显式兜底，防后续出现「（二）（停用）」等组合。
    '济南香溢紫郡店（二）': '济南香溢紫郡店',
    '济南香溢紫郡店（二）（停用）': '济南香溢紫郡店',
    # 市南全福：ERP 建档名为「济南市南全福店」，实际门店名「南全福店」（L 2026-12-13 指正）
    '济南市南全福店': '济南南全福店',
    '济南市南全福店（一）': '济南南全福店',
    '济南市南全福店（停用）': '济南南全福店',
    '济南梁王新城': '济南梁王新城店',
    '济南伴山居店': '济南城投伴山居店',
    '济南伴山居店（一）': '济南城投伴山居店',
    '济南伴山居店（停用）': '济南城投伴山居店',
    '济南伴山居店（一）（停用）': '济南城投伴山居店',
    '济南伴山居': '济南城投伴山居店',
    # 闭店门店：先归一到统一名，再由 EXCLUDED_STORES 整体剔除
    '济南梦世界店': '济南梦世界店',
    '济南梦世界店（停用）': '济南梦世界店',
    '济南梦世界店（一）': '济南梦世界店',
    '济南梦世界店（一）（停用）': '济南梦世界店',
})

# 某些门店在 CSV 里会同时出现标准名、（一）、（停用）等多个形态，
# 但任务表口径只保留一个最终展示名；下面这层后处理会把聚合后的门店名
# 统一到任务表所用的最终展示名，避免同一门店在 monthly.json 中重复显示。
# 展示名 = 标准名本身（2026-10 起：任务表用什么名，仪表盘就显示什么名，
# 避免「（一）」后缀造成门店明细与任务表对不上）
DISPLAY_NAME_CANONICAL = {}

def display_store_name(name):
    return DISPLAY_NAME_CANONICAL.get(name, name)

def canonical_store_name(name):
    """将CSV中的门店名称映射到标准名称"""
    name = name.strip()
    if name in STORE_NAME_CANONICAL:
        return STORE_NAME_CANONICAL[name]
    return name

def is_excluded_store(name):
    return canonical_store_name(name) in EXCLUDED_STORES

def normalize_name(n):
    n = re.sub(r'^济南市?', '', n.strip())
    n = re.sub(r'店$', '', n)
    return n.strip()

def match_store(csv_name, targets_map):
    if csv_name in targets_map:
        return csv_name
    n = normalize_name(csv_name)
    for k in targets_map:
        if normalize_name(k) == n:
            return k
    for k in targets_map:
        nk = normalize_name(k)
        if n in nk or nk in n:
            return k
    return None

# ═══════════════════════════════════════════════════
#  CSV 解析 (本月 / 上月通用)
# ═══════════════════════════════════════════════════

def parse_store_csv(csv_path, date_filter=None):
    """
    解析 客单分析报表.csv
    标题行 + 表头: 时间,机构名称,门店编号,门店名称,门店类型,销售数量,销售金额,实收金额,订单数,客单价
    返回: [{date, store, qty, sales_amount, revenue, orders, avg_ticket}]
    """
    if not csv_path or not csv_path.exists():
        return []
    enc = detect_encoding(csv_path)
    rows = []

    with open(csv_path, 'r', encoding=enc) as f:
        raw = f.read()
        # 找表头行
        lines = raw.split('\n')
        header_idx = None
        for i, line in enumerate(lines):
            if '门店名称' in line and '实收金额' in line:
                header_idx = i
                break
        if header_idx is None:
            return rows

        reader = csv.DictReader(lines[header_idx:])
        for row in reader:
            d = parse_date(row.get('时间', row.get('日期', '')))
            if not d:
                continue
            if date_filter:
                if isinstance(date_filter, (list, tuple)):
                    if not (date_filter[0] <= d <= date_filter[1]):
                        continue
                elif d != date_filter:
                    continue

            store = canonical_store_name(strip(row.get('门店名称', '')))
            if store in EXCLUDED_STORES:
                continue

            rows.append({
                'date':       d,
                'store':      store,
                'qty':        float(row.get('销售数量', 0) or 0),
                'sales_amount': float(row.get('销售金额', 0) or 0),
                'revenue':    float(row.get('实收金额', 0) or 0),
                'orders':     int(float(row.get('订单数', 0) or 0)),
                'avg_ticket': float(row.get('客单价', 0) or 0),
            })
    return rows

def parse_category_csv(csv_path, date_filter=None):
    """
    解析 类别销售分析.csv
    表头: 日期,门店名称,门店编号,二级类别,销售数量,销售金额,实收金额,...
    返回: [{date, store, category, qty, revenue}]
    """
    if not csv_path or not csv_path.exists():
        return []
    enc = detect_encoding(csv_path)
    rows = []

    with open(csv_path, 'r', encoding=enc) as f:
        reader = csv.DictReader(f)
        for row in reader:
            d = parse_date(row.get('日期', row.get('时间', '')))
            if not d:
                continue
            if date_filter:
                if isinstance(date_filter, (list, tuple)):
                    if not (date_filter[0] <= d <= date_filter[1]):
                        continue
                elif d != date_filter:
                    continue

            store = canonical_store_name(strip(row.get('门店名称', '')))
            if store in EXCLUDED_STORES:
                continue

            rows.append({
                'date':         d,
                'store':        store,
                'category':     strip(row.get('二级类别', '')),
                'qty':          float(row.get('销售数量', 0) or 0),
                'revenue':      float(row.get('实收金额', 0) or 0),
                'sales_amount': float(row.get('销售金额', 0) or 0),
                'cost':         float(row.get('销售成本', 0) or 0),
                'profit':       float(row.get('毛利金额', 0) or 0),
                'margin':       float(row.get('毛利率(%)', 0) or 0),
            })
    return rows

def parse_recharge_csv(csv_path, date_filter=None):
    """
    解析 充值销售汇总.csv
    表头: 日期,门店编号,门店名称,实付金额,到账金额
    返回: [{date, store, paid, received}]
    """
    if not csv_path or not csv_path.exists():
        return []
    enc = detect_encoding(csv_path)
    rows = []

    with open(csv_path, 'r', encoding=enc) as f:
        reader = csv.DictReader(f)
        # 格式校验：充值CSV必须含 实付金额/到账金额 列；若导出成了其他报表（如类别销售）则跳过并告警
        fields = reader.fieldnames or []
        if '到账金额' not in fields and '实付金额' not in fields:
            print(f"│  ⚠️ 充值CSV格式异常（缺少 实付金额/到账金额 列），疑似导出成其他报表！已跳过充值数据: {csv_path.name}")
            return []
        for row in reader:
            d = parse_date(row.get('日期', row.get('时间', '')))
            if not d:
                continue
            if date_filter:
                if isinstance(date_filter, (list, tuple)):
                    if not (date_filter[0] <= d <= date_filter[1]):
                        continue
                elif d != date_filter:
                    continue

            store = canonical_store_name(strip(row.get('门店名称', '')))
            if store in EXCLUDED_STORES:
                continue

            rows.append({
                'date':     d,
                'store':    store,
                'paid':     float(row.get('实付金额', 0) or 0),
                'received': float(row.get('到账金额', 0) or 0),
            })
    return rows

# ═══════════════════════════════════════════════════
#  聚合 & 计算
# ═══════════════════════════════════════════════════

def prep_slot_names(targets):
    """筹开区占位门店按 新店1-9 的数字顺序返回"""
    slots = []
    for name, t in targets.get('stores', {}).items():
        if t.get('area') != '筹开区':
            continue
        m = re.search(r'(?:新店|筹备新店)0*(\d+)', name)
        order = int(m.group(1)) if m else 999
        slots.append((order, name))
    return [name for _, name in sorted(slots)]


def agg_stores(store_rows, targets):
    """按门店聚合销售；未配置的新门店自动调入筹开区，占用新店占位目标"""
    m = defaultdict(lambda: {'sales': 0, 'qty': 0, 'orders': 0})
    for r in store_rows:
        m[r['store']]['sales']  += r['revenue']
        m[r['store']]['qty']    += r['qty']
        m[r['store']]['orders'] += r['orders']

    stores = []
    targets_stores = targets.get('stores', {})
    prep_slots = prep_slot_names(targets)
    used_targets = set()
    consumed_prep_slots = []
    _dup_targets = {}

    def next_free_prep_slot():
        for slot in prep_slots:
            if slot not in consumed_prep_slots and slot not in used_targets:
                consumed_prep_slots.append(slot)
                return slot
        return None

    for name, d in m.items():
        mk = match_store(name, targets_stores)
        if mk:
            if mk in used_targets:
                # 同一任务目标被多个CSV名称命中 → 该门店存在未合并的名称变体，目标会被重复计入
                _dup_targets.setdefault(mk, []).append(name)
            used_targets.add(mk)
            t = targets_stores.get(mk, {})
            area = t.get('area', '')
            target = t.get('target', targets.get('default_store_target', 120000))
            sprint = t.get('sprint', 0)
        else:
            # 后续CSV里出现不属于一区/二区的真实新店时，自动调入筹开区，优先占用新店1、再新店2...
            slot = next_free_prep_slot()
            t = targets_stores.get(slot, {}) if slot else {}
            area = '筹开区' if slot else ''
            target = t.get('target', targets.get('default_store_target', 120000))
            sprint = t.get('sprint', target if slot else 0)
            if slot:
                used_targets.add(slot)

        stores.append({
            'name':      name,
            'area':      area,
            'sales':     fmt_money(d['sales']),
            'target':    target,
            'sprint':    sprint,
            'customers': d['orders'],
            'avg_bill':  fmt_money(d['sales'] / d['orders']) if d['orders'] > 0 else 0,
        })

    # 补齐已配置但本月无销售的门店（显示0销售）：目标统计完整，排名表显示全部配置门店
    for name, t in targets_stores.items():
        if name in used_targets:
            continue
        stores.append({
            'name':      name,
            'area':      t.get('area', ''),
            'sales':     0,
            'target':    t.get('target', targets.get('default_store_target', 120000)),
            'sprint':    t.get('sprint', t.get('target', targets.get('default_store_target', 120000))),
            'customers': 0,
            'avg_bill':  0,
        })

    # ⚠️ 重复目标检测：同一任务目标被多个CSV名称命中 → 名称变体未合并，目标会被重复计入
    if _dup_targets:
        for mk, names in _dup_targets.items():
            print(f"│  ⚠️ 目标重复计入告警: 「{mk}」被 {len(names)+1} 个CSV名称命中 → {names}")
        print(f"│  ⚠️ 共 {len(_dup_targets)} 家门店存在未合并的名称变体，请在 STORE_NAME_CANONICAL 追加映射！")
    return stores

def agg_categories(cat_rows):
    """按二级类别聚合（含销量，供量价拆解）"""
    m = defaultdict(lambda: {'sales': 0, 'qty': 0})
    for r in cat_rows:
        m[r['category']]['sales'] += r['revenue']
        m[r['category']]['qty']   += r.get('qty', 0)

    total = sum(c['sales'] for c in m.values())
    return sorted([
        {'name': n, 'sales': fmt_money(d['sales']), 'qty': round(d['qty'], 2),
         'share': round(d['sales']/total*100, 1) if total > 0 else 0}
        for n, d in m.items()
    ], key=lambda x: -x['sales'])

def agg_category_profit(cat_rows):
    """按二级类别聚合利润数据：实收金额、销售成本、毛利金额、毛利率"""
    m = defaultdict(lambda: {'revenue': 0, 'cost': 0, 'profit': 0, 'sales_amount': 0})
    for r in cat_rows:
        m[r['category']]['revenue']      += r['revenue']
        m[r['category']]['sales_amount'] += r['sales_amount']
        m[r['category']]['cost']         += r['cost']
        m[r['category']]['profit']       += r['profit']

    result = []
    for n, d in m.items():
        revenue = d['revenue']
        cost    = d['cost']
        profit  = d['profit']
        # 用累计数据重算毛利率（比CSV每行的平均值更准）
        margin  = round(profit / revenue * 100, 2) if revenue > 0 else 0
        result.append({
            'name':    n,
            'revenue': round(revenue, 2),
            'cost':    round(cost, 2),
            'profit':  round(profit, 2),
            'margin':  margin,
        })
    # 按利润降序
    return sorted(result, key=lambda x: -x['profit'])

def parse_l3_csv(csv_path, date_filter=None):
    """
    解析《门店毛利率分析》三级类别表
    表头: 日期,门店名称,门店编号,二级类别,三级类别,销售数量,销售金额,实收金额,...,销售成本,毛利金额,毛利率(%)
    返回: [{date, store, cat2, cat3, qty, revenue, cost, profit}]
    """
    if not csv_path or not Path(csv_path).exists():
        return []
    csv_path = Path(csv_path)
    enc = detect_encoding(csv_path)
    rows = []

    with open(csv_path, 'r', encoding=enc, errors='replace') as f:
        reader = csv.DictReader(f)
        for row in reader:
            d = parse_date(row.get('日期', row.get('时间', '')))
            if not d:
                continue
            if date_filter:
                if isinstance(date_filter, (list, tuple)):
                    if not (date_filter[0] <= d <= date_filter[1]):
                        continue
                elif d != date_filter:
                    continue

            c3 = strip(row.get('三级类别', ''))
            if not c3:
                continue
            store = canonical_store_name(strip(row.get('门店名称', '')))
            if store in EXCLUDED_STORES:
                continue

            rows.append({
                'date':    d,
                'store':   store,
                'cat2':    strip(row.get('二级类别', '')),
                'cat3':    c3,
                'qty':     float(row.get('销售数量', 0) or 0),
                'revenue': float(row.get('实收金额', 0) or 0),
                'cost':    float(row.get('销售成本', 0) or 0),
                'profit':  float(row.get('毛利金额', 0) or 0),
            })
    return rows


def agg_l3_breakdown(cur_rows, prev_rows=None):
    """三级类别聚合：实收/成本/毛利/毛利率 + 占比 + 环比 + 结构变动"""
    def _agg(rows):
        m = defaultdict(lambda: {'revenue': 0.0, 'cost': 0.0, 'profit': 0.0, 'qty': 0.0, 'parent': ''})
        for r in rows:
            v = m[r['cat3']]
            v['revenue'] += r['revenue']
            v['cost']    += r['cost']
            v['profit']  += r['profit']
            v['qty']     += r['qty']
            v['parent']   = r['cat2']
        return m

    cur  = _agg(cur_rows or [])
    prev = _agg(prev_rows or [])
    tot  = sum(v['revenue'] for v in cur.values())
    ptot = sum(v['revenue'] for v in prev.values())

    out = []
    for name, v in cur.items():
        p = prev.get(name, {})
        rev, cost, profit = v['revenue'], v['cost'], v['profit']
        prev_rev    = p.get('revenue', 0.0)
        prev_profit = p.get('profit', 0.0)
        margin      = round(profit / rev * 100, 2) if rev > 0 else 0.0
        prev_margin = round(prev_profit / prev_rev * 100, 2) if prev_rev > 0 else 0.0
        share       = round(rev / tot * 100, 2) if tot > 0 else 0.0
        prev_share  = round(prev_rev / ptot * 100, 2) if ptot > 0 else 0.0

        out.append({
            'name':         name,
            'parent':       v['parent'],
            'revenue':      round(rev, 2),
            'cost':         round(cost, 2),
            'profit':       round(profit, 2),
            'margin':       margin,
            'qty':          round(v['qty'], 2),
            'share':        share,
            'last_revenue': round(prev_rev, 2),
            'last_profit':  round(prev_profit, 2),
            'last_margin':  prev_margin,
            'last_share':   prev_share,
            'growth':       round((rev / prev_rev - 1) * 100, 2) if prev_rev > 0 else None,
            'profit_chg':   round(profit - prev_profit, 2),
            'margin_diff':  round(margin - prev_margin, 2) if prev_rev > 0 else None,
            'share_diff':   round(share - prev_share, 2),
            'is_new':       prev_rev <= 0,
        })

    out.sort(key=lambda x: -x['revenue'])
    return out


def agg_recharge(rec_rows):
    """按门店聚合储值"""
    m = defaultdict(float)
    for r in rec_rows:
        m[r['store']] += r['received']
    total = round(sum(m.values()), 2)
    return {'stores': {k: round(v, 2) for k, v in m.items()}, 'total': total}

def configured_area_counts(targets):
    """按 targets.json 统计经营分区门店数；筹开区只参与目标，不参与顶部经营门店数展示"""
    counts = defaultdict(int)
    for _, t in targets.get('stores', {}).items():
        area = t.get('area', '')
        if not area or area == '筹开区':
            continue
        counts[area] += 1
    return counts


def operating_store_count(targets):
    """最新经营门店数：一区+二区，不含筹开区目标占位店"""
    return sum(configured_area_counts(targets).values())


def agg_areas(stores, targets):
    """按区域聚合销售；经营区按配置计数，筹开区显示新店占位用于目标追踪"""
    operating_counts = configured_area_counts(targets)
    meta_areas = targets.get('_meta', {}).get('areas', {})
    configured_counts = defaultdict(int)
    for _, t in targets.get('stores', {}).items():
        area = t.get('area', '')
        if area:
            configured_counts[area] += 1

    m = defaultdict(lambda: {'sales': 0, 'active_count': 0, 'target': 0, 'sprint_target': 0})

    # 先按配置创建区域，保证筹开区即使 0 销售也能展示为 新店1-9
    for area in configured_counts:
        m[area]

    for s in stores:
        a = s.get('area', '其他') or '其他'
        m[a]['sales']  += s['sales']
        if s.get('sales', 0) > 0 or a != '筹开区':
            m[a]['active_count'] += 1
        m[a]['target'] += s.get('target', 0)
        m[a]['sprint_target'] += s.get('sprint', 0)

    order_map = {'一区': 1, '二区': 2, '三区': 3, '四区': 4}
    return sorted([{
        'name': n,
        'manager': meta_areas.get(n, {}).get('manager', ''),
        'color':   meta_areas.get(n, {}).get('color', '#2563eb'),
        'sales':   fmt_money(d['sales']),
        'stores':  configured_counts.get(n, operating_counts.get(n, d['active_count'])),
        'active_stores': d['active_count'],
        'target':  d['target'],
        'sprint_target': d['sprint_target'],
    } for n, d in m.items()], key=lambda x: (order_map.get(x['name'], 99), -x['sales']))

def calc_ranks(stores, prev_stores):
    """计算排名变化"""
    if prev_stores:
        pm = {ps['name']: i+1 for i, ps in enumerate(prev_stores)}
        for s in stores:
            s['prev_rank'] = pm.get(s['name'], len(stores))
    else:
        for i, s in enumerate(stores):
            s['prev_rank'] = i+1

def enrich_stores(stores, prev_stores, rec_by_store, prev_rec_by_store):
    """合并上期销售/订单/客单价、储值数据、运营建议到每个门店"""
    prev_map = {}
    for ps in prev_stores:
        prev_map[ps['name']] = ps

    for s in stores:
        ps = prev_map.get(s['name'], {})
        s['last_sales']     = ps.get('sales', 0)
        s['last_orders']    = ps.get('customers', 0)
        s['last_avg_bill']  = round(ps.get('avg_bill', 0), 2) if ps.get('avg_bill', 0) else 0
        s['recharge']       = round(rec_by_store.get(s['name'], 0), 2)
        s['last_recharge']  = round(prev_rec_by_store.get(s['name'], 0), 2)

        # 智能建议
        suggestions = []
        rate = (s['sales'] / s['target'] * 100) if s['target'] > 0 else 0

        # 筹开门店（已下任务但零销售，如新店未开业）→ 单列状态，不做完成率/储值预警
        s['status'] = '筹开' if (s['target'] > 0 and not (s['sales'] > 0)) else '在营'
        if s['status'] == '筹开':
            s['suggestions'] = ['⏳ 筹开中，待开业', '任务 ¥%s 已计入全盘跟踪' % format(s['target'], ',.0f')]
            continue

        # 完成率预警
        if rate < 50:
            suggestions.append('🔴 完成率<50%，紧急跟进')
        elif rate < 70:
            suggestions.append('🟠 完成率偏低')
        elif rate < 85:
            suggestions.append('🟡 需要提速')
        else:
            suggestions.append('🟢 节奏正常')

        # 环比预警
        last_s = s.get('last_sales', 0)
        if last_s > 0:
            growth = (s['sales'] - last_s) / last_s * 100
            if growth < -30:
                suggestions.append('📉 环比大跌')
            elif growth < -15:
                suggestions.append('📉 环比下滑')

        # 客单价
        if s.get('avg_bill', 99) < 11 and s.get('customers', 0) > 0:
            suggestions.append('客单价<¥11')

        # 储值转化
        rec_ratio = (s['recharge'] / s['sales'] * 100) if s['sales'] > 0 else 0
        if rec_ratio < 1.5:
            suggestions.append('储值转化弱')

        s['suggestions'] = suggestions

def collect_store_recharge(rec_rows, date_range):
    """按门店聚合储值（指定日期范围）"""
    m = defaultdict(float)
    for r in rec_rows:
        if date_range[0] <= r['date'] <= date_range[1]:
            m[r['store']] += r['received']
    return m

def build_trend(store_rows, target_amount):
    """
    从每日明细构建趋势数据
    返回: {dates, sales_amounts, completion_rates, daily_targets}
    """
    daily_sales = defaultdict(float)
    for r in store_rows:
        daily_sales[r['date']] += r['revenue']

    ds = sorted(daily_sales.keys())
    if not ds:
        return {'dates': [], 'sales_amounts': [], 'completion_rates': [], 'daily_targets': []}

    # 计算日均目标 = 月目标 / 月天数
    if ds:
        month_days = max(
            calendar_month_days(ds[0]),
            len(ds)
        )
    else:
        month_days = 30
    daily_target = round(target_amount / month_days, 2) if month_days else 0

    dates = sorted(ds)
    return {
        'dates':            [d.strftime('%m/%d') for d in dates],
        'sales_amounts':    [fmt_money(daily_sales[d]) for d in dates],
        'completion_rates': [round(daily_sales[d]/daily_target*100, 1) if daily_target else 0 for d in dates],
        'daily_targets':    [daily_target] * len(dates),
    }

def calendar_month_days(d):
    import calendar
    return calendar.monthrange(d.year, d.month)[1]

def load_hourly_csv(csv_path, targets_map):
    """
    加载商品时段销售分析CSV，按小时聚合全部门店实收金额。
    CSV格式: 小时,门店编号,门店名称,销售数量,销售金额,实收金额,订单数,客单价
    返回: [{hour, hour_label, amount, pct, orders} ...] 排序按 00时~23时
    """
    if not csv_path.exists():
        print(f"│  ⚠️  时段CSV未找到: {csv_path}")
        return None

    from collections import defaultdict
    hourly = defaultdict(lambda: {'amount': 0.0, 'orders': 0})
    total = 0.0

    # 自动检测编码（总部系统可能导出 GBK 或 UTF-8-BOM）
    _enc = 'utf-8-sig'
    try:
        with open(csv_path, 'rb') as _fb:
            _raw = _fb.read(4)
        if not _raw.startswith(b'\xef\xbb\xbf') and not _raw.startswith(b'\xff\xfe') and not _raw.startswith(b'\xfe\xff'):
            _enc = 'gbk'
    except Exception:
        pass

    with open(csv_path, 'r', encoding=_enc, errors='replace') as f:
        f.readline()  # 跳过标题行 "商品时段销售分析"
        reader = csv.DictReader(f)
        for row in reader:
            hour_raw = row.get('小时', '').strip()
            store_raw = row.get('门店名称', '').strip()
            receipt_str = row.get('实收金额', '0').strip()
            orders_str = row.get('订单数', '0').strip()

            if not hour_raw or '时' not in hour_raw:
                continue

            store = canonical_store_name(store_raw)
            if store in EXCLUDED_STORES:
                continue
            # 只统计已配置门店（模糊匹配，兼容（一）等名称变体）
            if not match_store(store, targets_map):
                continue

            try:
                amount = float(receipt_str)
                orders = int(float(orders_str))
            except (ValueError, TypeError):
                continue

            hourly[hour_raw]['amount'] += amount
            hourly[hour_raw]['orders'] += orders
            total += amount

    if total == 0:
        return None

    # 按小时排序 (00时, 01时, ..., 23时)
    def sort_key(h):
        try:
            return int(h.replace('时', ''))
        except:
            return 99

    result = []
    for h in sorted(hourly.keys(), key=sort_key):
        d = hourly[h]
        hour_num = sort_key(h)
        result.append({
            'hour': hour_num,
            'hour_label': h,
            'amount': round(d['amount'], 2),
            'pct': round(d['amount'] / total * 100, 2),
            'orders': d['orders']
        })

    print(f"│  时段销售: {len(result)} 小时, 总实收 ¥{total:,.0f}")
    return result


def load_product_csv(csv_path):
    """
    加载商品销售分析CSV（每日商品销售明细）。
    CSV 列: 日期, sku货号, 商品名称, 商品条码, 销售数量, 销售金额, 实收金额, ...
    返回: [{date, sku, name, receipt, amount, qty}] 全部行，按日期排序
    """
    if not csv_path.exists():
        return []

    encoding = detect_encoding(csv_path)

    rows = []
    with open(csv_path, 'r', encoding=encoding, errors='replace') as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames or []
        # 格式校验：商品销售CSV必须含 商品名称/sku货号 列；若导出成了其他报表（如类别销售）则跳过并告警
        if not any(k in fields for k in ('商品名称', '品名')) or not any(k in fields for k in ('sku货号', 'SKU货号', 'sku')):
            print(f"│  ⚠️ 商品销售CSV格式异常（缺少 商品名称/sku货号 列），疑似导出成其他报表！已跳过: {csv_path.name}")
            return []
        for row in reader:
            date_str = (row.get('日期') or row.get('时间') or '').strip()
            sku      = (row.get('sku货号') or row.get('SKU货号') or row.get('sku') or '').strip()
            name     = (row.get('商品名称') or row.get('品名') or '').strip()
            receipt_str = (row.get('实收金额') or row.get('实收') or '0').strip()
            amount_str  = (row.get('销售金额') or row.get('销售额') or '0').strip()
            qty_str     = (row.get('销售数量') or row.get('数量') or '0').strip()

            if not date_str or not name:
                continue
            try:
                d = parse_date(date_str)
                if not d:
                    continue
                receipt = float(receipt_str)
                amount  = float(amount_str)
                qty     = int(float(qty_str))
            except (ValueError, TypeError):
                continue

            rows.append({
                'date':    d,
                'sku':     sku,
                'name':    name,
                'receipt': receipt,
                'amount':  amount,
                'qty':     qty,
            })

    print(f"│  商品销售: {csv_path.name} → {len(rows)} 行")
    return rows


def build_product_top50(cur_rows, prev_rows, cur_range, prev_range):
    """
    按商品聚合实收金额 → Top50 排名 → 匹配上期环比。
    cur_rows / prev_rows: load_product_csv() 返回的列表
    cur_range / prev_range: (start_date, end_date)
    返回: [{rank, name, sku, cur_receipt, cur_amount, prev_receipt, prev_amount, change, change_pct}]
    """
    from collections import defaultdict

    # 聚合键：优先 SKU 货号
    # ⚠️ 商品名跨期会变写法（「5KG」→「5kg」、「精品500ml」→「精品瓶500ml」、「老雪640ml」→「老雪瓶640ml」），
    #    用名称做聚合键会把同一商品判成两条，且环比直接丢失（2026-09-21 修复，实测 4/4 变体 SKU 与条码完全一致）
    def pkey(r):
        sku = (r.get('sku') or '').strip()
        return sku if sku else 'NAME:' + (r.get('name') or '').strip()

    # 本期聚合
    cur_agg = defaultdict(lambda: {'receipt': 0.0, 'amount': 0.0, 'qty': 0, 'name': '', 'sku': ''})
    for r in cur_rows:
        if cur_range[0] <= r['date'] <= cur_range[1]:
            a = cur_agg[pkey(r)]
            a['receipt'] += r['receipt']
            a['amount']  += r['amount']
            a['qty']     += r['qty']
            a['name']     = r['name']     # 展示用：取本期最新名称
            a['sku']      = r['sku']

    if not cur_agg:
        return []

    # 上期聚合（用同一 key，保证跨期可比）
    prev_agg = defaultdict(lambda: {'receipt': 0.0, 'amount': 0.0, 'qty': 0})
    for r in prev_rows:
        if prev_range[0] <= r['date'] <= prev_range[1]:
            a = prev_agg[pkey(r)]
            a['receipt'] += r['receipt']
            a['amount']  += r['amount']
            a['qty']     += r['qty']

    # 按实收金额降序 → Top50
    sorted_items = sorted(cur_agg.items(), key=lambda x: -x[1]['receipt'])

    # 期内商品合计 → 单品「贡献率」分母（自洽：全品贡献率合计 100%）
    cur_total_p  = sum(v['receipt'] for v in cur_agg.values())
    prev_total_p = sum(v['receipt'] for v in prev_agg.values())

    result = []
    for rank, (k, cur) in enumerate(sorted_items[:50], 1):
        prev = prev_agg.get(k, {'receipt': 0.0, 'amount': 0.0, 'qty': 0})
        name = cur['name']
        sku  = cur['sku']
        cur_r = round(cur['receipt'], 2)
        prev_r = round(prev['receipt'], 2)
        change = round(cur_r - prev_r, 2)

        # 环比百分比
        if prev_r > 0:
            pct = round((cur_r - prev_r) / prev_r * 100, 2)
        elif cur_r > 0:
            pct = 100.0  # 新增商品
        else:
            pct = 0.0

        # 贡献率（金额口径）：单店日均不可比时，用贡献率看单品结构变化
        cur_c  = round(cur_r  / cur_total_p  * 100, 3) if cur_total_p  else 0.0
        prev_c = round(prev_r / prev_total_p * 100, 3) if prev_total_p else 0.0

        result.append({
            'rank':        rank,
            'name':        name,
            'sku':         sku,
            'cur_receipt': cur_r,
            'cur_amount':  round(cur['amount'], 2),
            'cur_qty':     cur['qty'],
            'prev_receipt': prev_r,
            'prev_amount':  round(prev['amount'], 2),
            'prev_qty':    prev['qty'],
            'change':      change,
            'change_pct':  pct,
            'cur_contrib':  cur_c,
            'prev_contrib': prev_c,
            'contrib_diff': round(cur_c - prev_c, 3),
        })

    return result


def build_daily_revenue(cur_store_rows, cur_range, prev_store_rows, prev_range, is_weekly=False):
    """
    生成按日实收金额对比数据，用于周报/月报日对比图表
    cur_store_rows: 本期所有行（含revenue/date字段）
    prev_store_rows: 上期所有行
    返回: {dates, cur_revenue, prev_revenue}
    """
    from collections import defaultdict
    
    cur_daily = defaultdict(float)
    for r in cur_store_rows:
        if cur_range[0] <= r['date'] <= cur_range[1]:
            cur_daily[r['date']] += r['revenue']
    
    prev_daily = defaultdict(float)
    for r in prev_store_rows:
        if prev_range[0] <= r['date'] <= prev_range[1]:
            prev_daily[r['date']] += r['revenue']
    
    if is_weekly:
        # 周报: 周一~周日, 对齐星期
        weekdays = ['一','二','三','四','五','六','日']
        dates_cur = [cur_range[0] + timedelta(days=i) for i in range(7)]
        dates_prev = [prev_range[0] + timedelta(days=i) for i in range(7)]
        
        labels = ['周' + w for w in weekdays]
        cur_vals = [round(cur_daily.get(d, 0), 2) for d in dates_cur]
        prev_vals = [round(prev_daily.get(d, 0), 2) for d in dates_prev]
    else:
        # 月报: 1日~昨日, 按日期对齐
        labels = []
        cur_vals = []
        prev_vals = []
        d = cur_range[0]
        while d <= cur_range[1]:
            labels.append(d.strftime('%m/%d'))
            try:
                prev_d = d.replace(month=prev_range[0].month, year=prev_range[0].year)
                prev_val = prev_daily.get(prev_d, 0)
            except ValueError:
                # 上月没有对应日期（如 7/31 对 6/31），环比值按 0 处理，避免月底报错
                prev_val = 0
            cur_vals.append(round(cur_daily.get(d, 0), 2))
            prev_vals.append(round(prev_val, 2))
            d += timedelta(days=1)
    
    return {
        'labels': labels,
        'cur': cur_vals,
        'prev': prev_vals,
    }


def build_daily_track(store_rows, cur_range, targets, month_label=None):
    """
    日任务跟踪：区域级 + 门店级，逐日「应达 / 实际 / 达成率」
    store_rows : 本期所有行（含 store / date / revenue）
    cur_range  : (本月起始日, 本月截止日)
    targets    : targets.json 内容（stores: {name: {target, area, sprint}}, _meta.areas）
    返回: {month, month_days, labels, elapsed_days, areas:[...], stores:[...]}
    """
    import calendar
    from collections import defaultdict

    ms, me = cur_range
    month_days = calendar.monthrange(ms.year, ms.month)[1]

    # 门店 → 区域 / 月任务
    tstores = targets.get('stores', {})
    areas_meta = (targets.get('_meta') or {}).get('areas', {})
    store_area = {k: (v.get('area') or '') for k, v in tstores.items()}
    store_task = {k: float(v.get('target') or 0) for k, v in tstores.items()}

    # 逐日：门店 × 日期
    daily = defaultdict(float)                 # (store, date) -> revenue
    for r in store_rows:
        if ms <= r['date'] <= me:
            daily[(r['store'], r['date'])] += r['revenue']

    dates = []
    d = ms
    while d <= me:
        dates.append(d)
        d += timedelta(days=1)
    labels = [x.strftime('%m/%d') for x in dates]

    def series_of(store_name):
        return [round(daily.get((store_name, x), 0), 2) for x in dates]

    # ---------- 门店级 ----------
    stores_out = []
    for name in sorted(tstores.keys()):
        mt = store_task.get(name, 0)
        if mt <= 0:
            continue
        dt_ = mt / month_days
        ser = series_of(name)
        elapsed = sum(1 for v in ser if v > 0)          # 有数据的天数
        cum = round(sum(ser), 2)
        cum_tgt = round(dt_ * elapsed, 2)
        stores_out.append({
            'name': name,
            'area': store_area.get(name, ''),
            'month_target': round(mt, 2),
            'day_target': round(dt_, 2),
            'daily': ser,
            'elapsed': elapsed,
            'cum': cum,
            'cum_target': cum_tgt,
            'rate': round(cum / cum_tgt * 100, 2) if cum_tgt else 0,
            'gap': round(cum - cum_tgt, 2),
        })

    # ---------- 区域级 ----------
    area_order = list(areas_meta.keys()) or ['一区', '二区', '三区', '四区']
    areas_out = []
    for a in area_order:
        members = [x for x in stores_out if x['area'] == a]
        if not members:
            continue
        mt = sum(x['month_target'] for x in members)
        ser = [round(sum(x['daily'][i] for x in members), 2) for i in range(len(dates))]
        dt_ = mt / month_days
        elapsed = sum(1 for v in ser if v > 0)
        cum = round(sum(ser), 2)
        cum_tgt = round(dt_ * elapsed, 2)
        areas_out.append({
            'name': a,
            'manager': (areas_meta.get(a) or {}).get('manager', ''),
            'stores': len(members),
            'month_target': round(mt, 2),
            'day_target': round(dt_, 2),
            'daily': ser,
            'elapsed': elapsed,
            'cum': cum,
            'cum_target': cum_tgt,
            'rate': round(cum / cum_tgt * 100, 2) if cum_tgt else 0,
            'gap': round(cum - cum_tgt, 2),
        })

    # 整体（2026-12-19 L 指定：全盘总任务优先 targets.month_target，分区/门店任务不变）
    tot_mt = sum(x['month_target'] for x in stores_out)
    tot_ser = [round(sum(x['daily'][i] for x in stores_out), 2) for i in range(len(dates))]
    tot_elapsed = sum(1 for v in tot_ser if v > 0)
    tot_cum = round(sum(tot_ser), 2)
    # 应达按各店实际在营天数加权（未开业门店 elapsed=0 不计入），否则新店会虚增分母、压低头部完成度
    tot_cum_tgt = round(sum(x['cum_target'] for x in stores_out), 2)
    _tot_mt_task = float(targets.get('month_target') or 0) or tot_mt
    total = {
        'month_target': round(_tot_mt_task, 2),
        'day_target': round(_tot_mt_task / month_days, 2),
        'daily': tot_ser,
        'elapsed': tot_elapsed,
        'cum': tot_cum,
        'cum_target': tot_cum_tgt,
        'rate': round(tot_cum / tot_cum_tgt * 100, 2) if tot_cum_tgt else 0,
        'gap': round(tot_cum - tot_cum_tgt, 2),
    }

    return {
        'month': month_label or ms.strftime('%Y-%m'),
        'month_days': month_days,
        'labels': labels,
        'elapsed_days': tot_elapsed,
        'areas': areas_out,
        'stores': stores_out,
        'total': total,
    }


def build_area_analytics(targets, store_cur, store_prev, cat_cur, cat_prev,
                         l3_cur, l3_prev, date_range_cur, date_range_prev,
                         trend_target, is_weekly=False):
    """
    为四区生成「带门店维度」的分析切片 areaData，供前端切区时跟随。
    数据源（原始 CSV 自带门店列）：客单报表(趋势/日营收)、类别销售、三级类别。
    返回: {area: {total_sales, last_period_sales, month_completed,
                  category_breakdown, category_profit, l3_breakdown, trend, daily_revenue}}
    ⚠️ 单品 Top50 的源表(商品销售分析.csv)无门店列，无法切片，故不在此列。
    """
    tstores = targets.get('stores', {})

    def sarea(store):
        mk = match_store(store, tstores)
        if mk and mk in tstores:
            return tstores[mk].get('area', '') or ''
        return ''

    def pick(rows, area):
        return [r for r in (rows or []) if sarea(r.get('store', '')) == area]

    # 区域全集（按 targets 配置，排除筹开区占位）
    areas = []
    for t in tstores.values():
        a = t.get('area', '')
        if a and a != '筹开区' and a not in areas:
            areas.append(a)

    # 各区全月目标占比（用于区域趋势完成率，使完成率口径可比）
    area_full = {a: 0.0 for a in areas}
    for t in tstores.values():
        a = t.get('area', '')
        if a in area_full:
            area_full[a] += t.get('target', 0) or 0
    full_sum = sum(area_full.values())

    out = {}
    for area in areas:
        scur  = pick(store_cur, area)
        sprev = pick(store_prev, area)
        ccur  = pick(cat_cur, area)
        cprev = pick(cat_prev, area)
        lcur  = pick(l3_cur, area)
        lprev = pick(l3_prev, area)
        if not scur:
            continue

        total_sales = round(sum(r['revenue'] for r in scur), 2)
        last_sales  = round(sum(r['revenue'] for r in sprev), 2)

        # ── 品类结构（含环比 + 量价拆解，字段与全盘口径完全一致）──
        cats      = agg_categories(ccur)
        prev_cats = agg_categories(cprev) if cprev else []
        pmap   = {c['name']: c['sales'] for c in prev_cats}
        pshare = {c['name']: c['share'] for c in prev_cats}
        pqty   = {c['name']: c.get('qty', 0) for c in prev_cats}
        for c in cats:
            c['last_sales'] = pmap.get(c['name'], 0)
            c['last_share'] = pshare.get(c['name'], 0)
            c['last_qty']   = pqty.get(c['name'], 0)
            c['share_diff']  = round(c['share'] - c['last_share'], 2)
            c['share_ratio'] = round(c['share'] / c['last_share'], 3) if c['last_share'] else None
            _lq, _cq = c['last_qty'], c.get('qty', 0)
            _ls, _cs = c['last_sales'], c['sales']
            if _lq > 0 and _ls > 0 and _cq > 0:
                _lp, _cp = _ls / _lq, _cs / _cq
                c['last_price']  = round(_lp, 3)
                c['price']       = round(_cp, 3)
                c['qty_effect']  = round((_cq - _lq) * _lp, 2)
                c['price_effect']= round(_lq * (_cp - _lp), 2)
                c['qty_chg']     = round((_cq / _lq - 1) * 100, 2)
                c['price_chg']   = round((_cp / _lp - 1) * 100, 2)
                _qe, _pe = c['qty_effect'], c['price_effect']
                if _cs >= _ls:
                    if _qe > 0 and _pe > 0: c['driver'] = '量价双增'
                    elif _qe > 0:           c['driver'] = '量增'
                    else:                   c['driver'] = '价增'
                else:
                    if _qe < 0 and _pe < 0:
                        c['driver'] = '量价双跌'
                        c['driver_main'] = '量' if abs(_qe) >= abs(_pe) else '价'
                    elif _qe < 0: c['driver'] = '量跌'
                    else:         c['driver'] = '价跌'
            else:
                c['price'] = c['last_price'] = None
                c['qty_effect'] = c['price_effect'] = None
                c['qty_chg'] = c['price_chg'] = None
                c['driver'] = '新增' if _lq == 0 else None

        # ── 品类毛利（含环比）──
        cp   = agg_category_profit(ccur)
        pcp  = agg_category_profit(cprev) if cprev else []
        ppm  = {p['name']: p for p in pcp}
        for x in cp:
            pp = ppm.get(x['name'], {})
            x['last_revenue'] = pp.get('revenue', 0)
            x['last_cost']    = pp.get('cost', 0)
            x['last_profit']  = pp.get('profit', 0)
            x['last_margin']  = pp.get('margin', 0)

        # ── 三级类别（含环比/结构变动）──
        l3 = agg_l3_breakdown(lcur, lprev) if lcur else []

        # ── 趋势：区域目标按全月任务占比缩放，完成率口径可比 ──
        ratio = area_full.get(area, 0) / full_sum if full_sum else 0
        area_trend_target = round(trend_target * ratio, 2) if trend_target else 0
        trend = build_trend(scur, area_trend_target)

        # ── 日营收对比 ──
        dr = build_daily_revenue(scur, date_range_cur, sprev, date_range_prev, is_weekly=is_weekly)

        out[area] = {
            'total_sales':       total_sales,
            'last_period_sales': last_sales,
            'month_completed':   total_sales,
            'category_breakdown': cats,
            'category_profit':   cp,
            'l3_breakdown':      l3,
            'trend':             trend,
            'daily_revenue':     dr,
        }
    return out


def load_hourly_by_area(csv_path, targets_map):
    """
    商品时段销售分析 → 按区域聚合（源 CSV 自带门店列）。
    返回 {area: [{hour, hour_label, amount, pct, orders}...]}；无数据返回 {}。
    """
    if not csv_path.exists():
        return {}
    from collections import defaultdict
    hourly = defaultdict(lambda: defaultdict(lambda: {'amount': 0.0, 'orders': 0}))
    area_total = defaultdict(float)

    _enc = 'utf-8-sig'
    try:
        with open(csv_path, 'rb') as _fb:
            _raw = _fb.read(4)
        if not _raw.startswith(b'\xef\xbb\xbf') and not _raw.startswith(b'\xff\xfe') and not _raw.startswith(b'\xfe\xff'):
            _enc = 'gbk'
    except Exception:
        pass

    def sarea(store):
        mk = match_store(store, targets_map)
        if mk and mk in targets_map:
            return targets_map[mk].get('area', '') or ''
        return ''

    with open(csv_path, 'r', encoding=_enc, errors='replace') as f:
        f.readline()  # 跳过标题行
        reader = csv.DictReader(f)
        for row in reader:
            hour_raw = row.get('小时', '').strip()
            store_raw = row.get('门店名称', '').strip()
            if not hour_raw or '时' not in hour_raw:
                continue
            store = canonical_store_name(store_raw)
            if store in EXCLUDED_STORES:
                continue
            mk = match_store(store, targets_map)
            if not mk:
                continue
            area = targets_map[mk].get('area', '') or ''
            if not area or area == '筹开区':
                continue
            try:
                amount = float(row.get('实收金额', '0').strip())
                orders = int(float(row.get('订单数', '0').strip()))
            except (ValueError, TypeError):
                continue
            hourly[area][hour_raw]['amount'] += amount
            hourly[area][hour_raw]['orders'] += orders
            area_total[area] += amount

    if not any(area_total.values()):
        return {}

    def sort_key(h):
        try:
            return int(h.replace('时', ''))
        except Exception:
            return 99

    out = {}
    for area, hmap in hourly.items():
        if area_total[area] <= 0:
            continue
        arr = []
        for h in sorted(hmap.keys(), key=sort_key):
            d = hmap[h]
            arr.append({
                'hour': sort_key(h),
                'hour_label': h,
                'amount': round(d['amount'], 2),
                'pct': round(d['amount'] / area_total[area] * 100, 2),
                'orders': d['orders'],
            })
        out[area] = arr
    return out


# ═══════════════════════════════════════════════════
#  主流程
# ═══════════════════════════════════════════════════

def build_period(yesterday, targets, store_cur, store_prev,
                 cat_cur, cat_prev, rec_cur, rec_prev,
                 date_range_cur, date_range_prev, label_cur, label_prev,
                 is_month=False, is_day=False, l3_cur=None, l3_prev=None):
    """
    通用周期计算
    """
    # 本期
    cur_store_rows   = [r for r in store_cur if (date_range_cur[0] <= r['date'] <= date_range_cur[1])]
    cur_cat_rows     = [r for r in cat_cur   if (date_range_cur[0] <= r['date'] <= date_range_cur[1])]
    cur_rec_rows     = [r for r in rec_cur   if (date_range_cur[0] <= r['date'] <= date_range_cur[1])]

    # 上期
    prev_store_rows  = [r for r in store_prev if (date_range_prev[0] <= r['date'] <= date_range_prev[1])] if store_prev else []
    prev_cat_rows    = [r for r in cat_prev   if (date_range_prev[0] <= r['date'] <= date_range_prev[1])] if cat_prev else []
    prev_rec_rows    = [r for r in rec_prev   if (date_range_prev[0] <= r['date'] <= date_range_prev[1])] if rec_prev else []

    # 三级类别（独立 CSV，可能缺件 → 前端自动隐藏该板块）
    cur_l3_rows  = [r for r in l3_cur  if (date_range_cur[0]  <= r['date'] <= date_range_cur[1])]  if l3_cur  else []
    prev_l3_rows = [r for r in l3_prev if (date_range_prev[0] <= r['date'] <= date_range_prev[1])] if l3_prev else []

    # 聚合门店
    stores      = agg_stores(cur_store_rows, targets)
    prev_stores = agg_stores(prev_store_rows, targets) if prev_store_rows else []
    calc_ranks(stores, prev_stores)

    # 门店目标按周期缩放: 日报=日均  周报=七天  月报=全月(不缩放)
    days_in_cur = (date_range_cur[1] - date_range_cur[0]).days + 1
    month_days  = calendar_month_days(date_range_cur[1])
    if is_day:
        scale = 1.0 / month_days       # 日均
    elif is_month:
        scale = 1.0                    # 月报: 门店目标已是全月值，无需缩放
    else:
        scale = 7.0 / month_days       # 七天
    if scale != 1.0:
        for s in stores:
            s['target'] = round(s['target'] * scale, 2)
            s['sprint'] = round(s.get('sprint', 0) * scale, 2)
        for s in prev_stores:
            s['target'] = round(s['target'] * scale, 2)
            s['sprint'] = round(s.get('sprint', 0) * scale, 2)

    # 门店数据增强: 上期对比 + 储值 + 建议
    rec_by_store      = collect_store_recharge(rec_cur, date_range_cur)
    prev_rec_by_store = collect_store_recharge(rec_prev, date_range_prev) if rec_prev else defaultdict(float)
    enrich_stores(stores, prev_stores, rec_by_store, prev_rec_by_store)

    # 聚合品类
    cats      = agg_categories(cur_cat_rows)
    prev_cats = agg_categories(prev_cat_rows) if prev_cat_rows else []
    # 品类环比
    prev_map = {c['name']: c['sales'] for c in prev_cats}
    prev_share_map = {c['name']: c['share'] for c in prev_cats}
    prev_qty_map = {c['name']: c.get('qty', 0) for c in prev_cats}
    for c in cats:
        c['last_sales'] = prev_map.get(c['name'], 0)
        c['last_share'] = prev_share_map.get(c['name'], 0)
        c['last_qty']   = prev_qty_map.get(c['name'], 0)
        # 占比口径对比（店数/天数不同时，占比最可比）
        c['share_diff']  = round(c['share'] - c['last_share'], 2)                              # 百分点变化 (pp)
        c['share_ratio'] = round(c['share'] / c['last_share'], 3) if c['last_share'] else None  # 占比比值
        # ── 量价拆解：销售额变化 = 销量效应 + 单价效应 ──
        _lq, _cq = c['last_qty'], c.get('qty', 0)
        _ls, _cs = c['last_sales'], c['sales']
        if _lq > 0 and _ls > 0 and _cq > 0:
            _lp, _cp = _ls / _lq, _cs / _cq                       # 单位实收（元/件）
            c['last_price'] = round(_lp, 3)
            c['price'] = round(_cp, 3)
            c['qty_effect']   = round((_cq - _lq) * _lp, 2)        # 销量效应
            c['price_effect'] = round(_lq * (_cp - _lp), 2)        # 单价效应
            c['qty_chg']   = round((_cq / _lq - 1) * 100, 2) if _lq else None
            c['price_chg'] = round((_cp / _lp - 1) * 100, 2) if _lp else None
            # 判定主导因素：只看「推动变化方向」的那一项，不能拿绝对值硬比
            #   （例：冻品 销量 -43% 但单价 +43.5%，实收跌 → 主导是「量跌」，不是「价跌」）
            _qe, _pe = c['qty_effect'], c['price_effect']
            if _cs >= _ls:                       # 增长
                if _qe > 0 and _pe > 0: c['driver'] = '量价双增'
                elif _qe > 0:           c['driver'] = '量增'
                else:                   c['driver'] = '价增'
            else:                                # 下滑
                if _qe < 0 and _pe < 0:
                    c['driver'] = '量价双跌'
                    c['driver_main'] = '量' if abs(_qe) >= abs(_pe) else '价'
                elif _qe < 0:           c['driver'] = '量跌'
                else:                   c['driver'] = '价跌'
        else:
            c['price'] = c['last_price'] = None
            c['qty_effect'] = c['price_effect'] = None
            c['qty_chg'] = c['price_chg'] = None
            c['driver'] = '新增' if _lq == 0 else None

    # 品类利润分析（含上期对比）
    cat_profit      = agg_category_profit(cur_cat_rows)
    prev_cat_profit = agg_category_profit(prev_cat_rows) if prev_cat_rows else []
    prev_profit_map = {p['name']: p for p in prev_cat_profit}
    for cp in cat_profit:
        pp = prev_profit_map.get(cp['name'], {})
        cp['last_revenue'] = pp.get('revenue', 0)
        cp['last_cost']    = pp.get('cost', 0)
        cp['last_profit']  = pp.get('profit', 0)
        cp['last_margin']  = pp.get('margin', 0)

    # 充值明细（按门店到账金额排名，含环比）
    recharge_detail = []
    if cur_rec_rows:
        store_rec = {}
        for r in cur_rec_rows:
            store_rec[r['store']] = store_rec.get(r['store'], 0) + r['received']
        store_prev_rec = {}
        if prev_rec_rows:
            for r in prev_rec_rows:
                store_prev_rec[r['store']] = store_prev_rec.get(r['store'], 0) + r['received']
        for s_name, received in store_rec.items():
            last_rec = store_prev_rec.get(s_name, 0)
            # 匹配区域
            store_area = ''
            mk = match_store(s_name, targets.get('stores', {}))
            if mk and mk in targets.get('stores', {}):
                store_area = targets['stores'][mk].get('area', '')
            recharge_detail.append({
                'store':    s_name,
                'area':     store_area,
                'received': round(received, 2),
                'last_received': round(last_rec, 2),
            })
        recharge_detail.sort(key=lambda x: -x['received'])

    # 聚合储值
    recharge      = agg_recharge(cur_rec_rows)
    prev_recharge = agg_recharge(prev_rec_rows) if prev_rec_rows else {'total': 0}

    # 聚合区域
    areas      = agg_areas(stores, targets)
    prev_areas = agg_areas(prev_stores, targets) if prev_stores else []
    prev_area_map = {a['name']: a['sales'] for a in prev_areas}
    for a in areas:
        a['last_sales'] = prev_area_map.get(a['name'], 0)

    # KPI
    total    = round(sum(s['sales'] for s in stores), 2)
    prev_total = round(sum(s['sales'] for s in prev_stores), 2) if prev_stores else 0
    customers = sum(s['customers'] for s in stores)
    avg_bill = round(total/customers, 2) if customers > 0 else 0
    prev_customers = sum(s['customers'] for s in prev_stores) if prev_stores else 0
    prev_avg_bill  = round(prev_total/prev_customers, 2) if prev_customers > 0 else 0

    # ══ 因子分解：销售额 = 客流 × 客单价（加法分解：客流效应 + 客单效应 + 交叉项）══
    _A0 = (prev_total / prev_customers) if prev_customers > 0 else 0.0   # 上期客单价（未取整）
    _A1 = (total / customers) if customers > 0 else 0.0                  # 本期客单价（未取整）
    _dq = customers - prev_customers
    _da = _A1 - _A0
    factor = {
        'cur_customers':  customers,
        'prev_customers': prev_customers,
        'cur_avg':        round(_A1, 4),
        'prev_avg':       round(_A0, 4),
        'cust_chg':       round(_dq / prev_customers * 100, 2) if prev_customers else None,
        'avg_chg':        round((_A1 / _A0 - 1) * 100, 2) if _A0 else None,
        'qty_effect':     round(_dq * _A0, 2),        # 客流效应（元）
        'price_effect':   round(prev_customers * _da, 2),  # 客单效应（元）
        'cross_effect':   round(_dq * _da, 2),        # 交叉项（元）
        'delta':          round(total - prev_total, 2),
        'total':          round(total, 2),
        'prev_total':     round(prev_total, 2),
        'sales_chg':      round((total / prev_total - 1) * 100, 2) if prev_total else None,
    }

    # ══ 一次性大单：某门店某日 客单价 ≥ 该店本期日中位数×1.8 且 实收 ≥ 该店日中位数×2 ══
    _by_sd = defaultdict(lambda: {'rev': 0.0, 'ord': 0})
    for r in cur_store_rows:
        k = (r['store'], r['date'])
        _by_sd[k]['rev'] += r['revenue']
        _by_sd[k]['ord'] += r['orders']
    _per_store = defaultdict(list)
    for (_st, _d), _v in _by_sd.items():
        _per_store[_st].append((_d, _v['rev'], _v['ord']))
    bulk_orders = []
    for _st, _lst in _per_store.items():
        if len(_lst) < 5:                      # 样本天数太少，不做判定
            continue
        _bills = sorted(v[1] / v[2] for v in _lst if v[2] > 0)
        _revs  = sorted(v[1] for v in _lst)
        if not _bills or not _revs:
            continue
        _mb = statistics.median(_bills)
        _mr = statistics.median(_revs)
        for _d, _rev, _o in _lst:
            if _o <= 0 or _mb <= 0 or _mr <= 0:
                continue
            _ab = _rev / _o
            if _ab >= _mb * 1.8 and _rev >= _mr * 2:
                bulk_orders.append({
                    'store': _st, 'date': _d.strftime('%m/%d'),
                    'revenue': round(_rev, 2), 'orders': _o,
                    'avg_bill': round(_ab, 2), 'med_bill': round(_mb, 2),
                    'ratio': round(_ab / _mb, 2),
                    'excess': round(_rev - _mr, 2),      # 超出日常水平的「一次性」部分
                })
    bulk_orders.sort(key=lambda x: -x['excess'])

    # ══ 门店健康度评分（100 分制，四维分档，可解释）══
    #   达成率 40 · 客流趋势 25 · 客单价 20 · 储值占比 15
    def _score_rate(r):
        return 40 if r >= 100 else 32 if r >= 90 else 24 if r >= 80 else 14 if r >= 70 else 6

    def _score_cust(g):
        if g is None: return 12
        return 25 if g >= 3 else 20 if g >= 0 else 14 if g >= -5 else 8 if g >= -10 else 2

    def _score_avg(g):
        if g is None: return 10
        return 20 if g >= 3 else 16 if g >= 0 else 11 if g >= -3 else 6

    def _score_rec(ratio):
        return 15 if ratio >= 10 else 11 if ratio >= 6 else 7 if ratio >= 3 else 3

    for s in stores:
        if (s.get('target') or 0) <= 0 or s.get('status') == '筹开':
            # 未下任务 / 筹开未开业：不参与健康度评分（避免零销售被打 D 级拉低整盘观感）
            s['health'] = None
            continue
        # 达成率按「已过天数的应达目标」算（与日任务跟踪同口径），否则月中会被全月目标压低
        _due = s['target'] * (days_in_cur / month_days) if month_days else s['target']
        _r = (s['sales'] / _due * 100) if _due else 0
        _lc = s.get('last_orders') or 0
        _cc = s.get('customers') or 0
        _g  = ((_cc / _lc - 1) * 100) if _lc else None
        _pc = s.get('last_avg_bill') or 0
        _ga = ((s.get('avg_bill') or 0) / _pc - 1) * 100 if _pc else None
        _rr = ((s.get('recharge') or 0) / s['sales'] * 100) if s['sales'] else 0
        _sc = {'rate': _score_rate(_r), 'cust': _score_cust(_g),
               'avg': _score_avg(_ga), 'rec': _score_rec(_rr)}
        _tot = sum(_sc.values())
        s['health'] = {
            'score': _tot,
            'grade': 'A' if _tot >= 85 else 'B' if _tot >= 70 else 'C' if _tot >= 55 else 'D',
            'parts': _sc,
            'cust_chg': round(_g, 2) if _g is not None else None,
            'avg_chg':  round(_ga, 2) if _ga is not None else None,
            'rec_ratio': round(_rr, 2),
        }

    # 达标门店（完成率 >= 85%）- 基础任务
    achieved = sum(1 for s in stores if s['target'] > 0 and s['sales'] >= s['target'] * 0.85)
    prev_achieved = sum(1 for s in prev_stores if s['target'] > 0 and s['sales'] >= s['target'] * 0.85) if prev_stores else 0
    # 冲刺达标门店
    sprint_achieved = sum(1 for s in stores if s.get('sprint', 0) > 0 and s['sales'] >= s['sprint'] * 0.85)
    prev_sprint_achieved = sum(1 for s in prev_stores if s.get('sprint', 0) > 0 and s['sales'] >= s['sprint'] * 0.85) if prev_stores else 0

    # KPI 目标金额: 月报用全月门店目标合计(从targets.json实时计算)
    target_amount = sum(s['target'] for s in stores)
    sprint_amount = sum(s.get('sprint', 0) for s in stores)
    full_month_target = 0
    full_month_sprint = 0
    if is_month:
        # 2026-12-19 L 指定：全盘总任务以 targets.month_target 为准（分区/门店 task 不变）
        full_month_target = float(targets.get('month_target') or 0) or sum(t.get('target', 0) for t in targets.get('stores', {}).values())
        full_month_sprint = float(targets.get('month_sprint_target') or 0) or sum(t.get('sprint', 0) for t in targets.get('stores', {}).values())
        if full_month_target > 0:
            target_amount = round(full_month_target, 2)
        if full_month_sprint > 0:
            sprint_amount = round(full_month_sprint, 2)

    # 趋势
    trend_target = full_month_target if is_month else targets.get('month_target', 0)
    trend = build_trend(store_cur, trend_target)

    # ── 区域切片数据 areaData：带门店维度的数据源按四区预聚合，供前端切区跟随 ──
    # 数据源：客单报表(store)/类别销售(cat)/三级类别(l3)，均自带门店列。
    # 单品 Top50 源表无门店列，无法切片（前端保持全盘并标注）。
    _is_weekly = (not is_month and not is_day)
    area_data = build_area_analytics(
        targets, cur_store_rows, prev_store_rows, cur_cat_rows, prev_cat_rows,
        cur_l3_rows, prev_l3_rows, date_range_cur, date_range_prev,
        trend_target, is_weekly=_is_weekly)

    # 月末缺口
    month_target        = full_month_target if is_month else targets.get('month_target', 0)
    month_sprint_target = full_month_sprint if is_month else targets.get('month_sprint_target', 0)
    month_completed     = sum(r['revenue'] for r in store_cur)  # 全月累计
    day = yesterday.day if yesterday else date.today().day
    # 剩余天数：以「实际数据截止日」为基准（完整月=月末→0；月中=当月剩余天数）
    month_remaining_days = max(calendar_month_days(yesterday) - yesterday.day, 0) if yesterday else 30

    result = {
        'date':          label_cur,
        'compare_date':  label_prev,
        'is_month':      is_month,

        # KPI
        'total_sales':           total,
        'last_period_sales':     prev_total,
        'target_amount':         target_amount,
        'sprint_amount':         sprint_amount,
        'avg_bill':              avg_bill,
        'last_period_avg_bill':  prev_avg_bill,
        'total_customers':       customers,
        'last_period_customers': prev_customers,
        'month_days':            calendar_month_days(yesterday) if yesterday else 30,
        'factor':                factor,
        'bulk_orders':           bulk_orders,
        'achieved_stores':       achieved,
        'last_period_achieved':  prev_achieved,
        'sprint_achieved':       sprint_achieved,
        'last_sprint_achieved':  prev_sprint_achieved,
        'total_stores':          operating_store_count(targets),
        'active_total_stores':   len(stores),

        # 缺口
        'month_target':        month_target,
        'month_sprint_target': month_sprint_target,
        'month_completed':     round(month_completed, 2),
        'month_remaining_days': month_remaining_days,

        # 明细
        'stores':  stores,
        'areas':   areas,
        'category_breakdown': cats,
        'recharge': {
            'current': recharge['total'],
            'last':    prev_recharge['total'],
        },
        'category_profit':  cat_profit,
        'l3_breakdown':     agg_l3_breakdown(cur_l3_rows, prev_l3_rows) if cur_l3_rows else [],
        'recharge_detail':  recharge_detail,
        'trend': trend,
        'daily_revenue': None,  # 由外层fill
        'product_top50': None,  # 由外层fill → build_product_top50
        'areaData': area_data,  # 区域切片（品类/毛利/三级/趋势/日营收）；时段由外层补
    }

    return result


def run(yesterday=None):
    if yesterday is None:
        yesterday = DEFAULT_YESTERDAY

    print("=" * 60)
    print("  济南区域 · 销售数据转换器 v5.0 (自动切片)")
    print("=" * 60)
    print(f"  数据盘:  {DATA_DIR}")
    print(f"  昨日:    {yesterday.strftime('%Y-%m-%d')}")

    # ═══ 加载 targets ═══
    targets = load_targets()
    print(f"  门店配置: {len(targets.get('stores', {}))} 家")

    # ═══ 定位数据源（按月份自动识别；文件名只用于取月份，不承担语义）═══
    idx = month_source_index()
    months = sorted(k for k in idx if 'store' in idx[k])
    if not months:
        print(f"\n  ❌ 未在 {DATA_DIR} 找到任何「客单分析报表」CSV")
        print(f"  建议命名: 2026-10_客单分析报表.csv / 2026-10_类别销售分析.csv / "
              f"2026-10_充值销售汇总.csv / 2026-10_商品时段销售分析.csv / 2026-10_商品销售分析.csv")
        return 1
    cur_ym   = months[-1]
    prev_ym  = months[-2] if len(months) >= 2 else None
    prev2_ym = months[-3] if len(months) >= 3 else None

    # ⚠️ 任务口径必须与数据月份同月：有 targets-<ym>.json 就切过去，否则用 targets.json 兜底
    _t_m = load_targets_for_month(ym_str(cur_ym))
    if _t_m:
        targets = _t_m
        print(f"│  任务口径: targets-{ym_str(cur_ym)}.json   月任务 ¥{targets.get('month_target', 0):,.2f}"
              f"（{len(targets.get('stores', {}))} 家 / {targets.get('_meta', {}).get('month_days', '?')} 天）")
    else:
        print(f"│  ⚠️ 未找到 targets-{ym_str(cur_ym)}.json，沿用 targets.json（月任务 ¥{targets.get('month_target', 0):,.2f}）")

    def _src(ym, kind):
        return (idx.get(ym) or {}).get(kind) if ym else None

    cur_store_f,   cur_cat_f,   cur_rec_f,   cur_prod_f   = (_src(cur_ym,  'store'),   _src(cur_ym,  'cat'),   _src(cur_ym,  'rec'),   _src(cur_ym,  'prod'))
    prev_store_f,  prev_cat_f,  prev_rec_f,  prev_prod_f  = (_src(prev_ym, 'store'),  _src(prev_ym, 'cat'),  _src(prev_ym, 'rec'),  _src(prev_ym, 'prod'))
    prev2_store_f, prev2_cat_f, prev2_rec_f, prev2_prod_f = (_src(prev2_ym,'store'),  _src(prev2_ym,'cat'),  _src(prev2_ym,'rec'),  _src(prev2_ym,'prod'))
    # 三级类别（可选件：缺失时板块自动隐藏，不影响主流程）
    cur_l3_f, prev_l3_f, prev2_l3_f = (_src(cur_ym,'l3'), _src(prev_ym,'l3'), _src(prev2_ym,'l3'))

    _ymlist = ' / '.join(ym_str(m) for m in months)
    print(f"│  识别月份: {_ymlist}   → 本月={ym_str(cur_ym)}"
          + (f"，上月={ym_str(prev_ym)}" if prev_ym else "")
          + (f"，上上月={ym_str(prev2_ym)}" if prev2_ym else ""))

    # 缺件提示（按月命名后，同一月份 5 类文件应齐全）
    missing = []
    for _k, _f in (('store', cur_store_f), ('cat', cur_cat_f), ('rec', cur_rec_f)):
        if not _f:
            missing.append(f"{ym_str(cur_ym)}_{SRC_LABEL[_k]}.csv")
    if missing:
        print(f"\n  ⚠️ {ym_str(cur_ym)} 数据缺失: {', '.join(missing)}")
        print(f"  请将 CSV 放到 {DATA_DIR}（文件名含月份即可，如 {ym_str(cur_ym)}_客单分析报表.csv）")
        if not cur_store_f:
            return 1

    # ═══ 解析 CSV ═══
    print(f"\n┌─ 📥 数据加载 ─────────────────────────")

    store_cur  = parse_store_csv(cur_store_f)
    cat_cur    = parse_category_csv(cur_cat_f)
    rec_cur    = parse_recharge_csv(cur_rec_f)
    # ⚠️ 充值表常比销售表多出「今天」的实时记录（ERP 充值实时落库、销售 T+1）→ 截断到销售最大日期，防口径错位
    _cur_max = max((r['date'] for r in store_cur), default=None)
    if _cur_max:
        _n0 = len(rec_cur)
        rec_cur = [r for r in rec_cur if r['date'] <= _cur_max]
        if len(rec_cur) != _n0:
            print(f"│  ⚠️ 充值表含 {_cur_max} 之后的记录，已截断 {_n0 - len(rec_cur)} 条（当日实时数据不计入本期）")
    store_prev = parse_store_csv(prev_store_f)
    cat_prev   = parse_category_csv(prev_cat_f)
    rec_prev   = parse_recharge_csv(prev_rec_f)
    store_prev2 = parse_store_csv(prev2_store_f)
    cat_prev2   = parse_category_csv(prev2_cat_f)
    rec_prev2   = parse_recharge_csv(prev2_rec_f)
    # 三级类别（可选）
    l3_cur   = parse_l3_csv(cur_l3_f)
    l3_prev  = parse_l3_csv(prev_l3_f)
    l3_prev2 = parse_l3_csv(prev2_l3_f)

    def _tag(ym):
        return ym_str(ym) if ym else '—'
    print(f"│  {_tag(cur_ym)}_客单分析:  {len(store_cur)} 条")
    print(f"│  {_tag(cur_ym)}_类别销售:  {len(cat_cur)} 条")
    print(f"│  {_tag(cur_ym)}_三级类别:  {len(l3_cur)} 条" if l3_cur else f"│  {_tag(cur_ym)}_三级类别: 无（看板三级板块将隐藏）")
    print(f"│  {_tag(cur_ym)}_充值销售:  {len(rec_cur)} 条")
    print(f"│  {_tag(prev_ym)}_客单分析: {len(store_prev)} 条" if store_prev else f"│  {_tag(prev_ym)}_客单分析: 无")
    print(f"│  {_tag(prev_ym)}_类别销售: {len(cat_prev)} 条" if cat_prev else f"│  {_tag(prev_ym)}_类别销售: 无")
    print(f"│  {_tag(prev_ym)}_充值销售: {len(rec_prev)} 条" if rec_prev else f"│  {_tag(prev_ym)}_充值销售: 无")
    print(f"│  {_tag(prev2_ym)}_客单分析: {len(store_prev2)} 条" if store_prev2 else f"│  {_tag(prev2_ym)}_客单分析: 无（月报两月环比将退化）")

    # ═══ 加载商品销售明细(用于Top50排名) ═══
    prod_cur  = load_product_csv(cur_prod_f)   if cur_prod_f   else []
    prod_prev = load_product_csv(prev_prod_f)  if prev_prod_f  else []
    prod_prev2= load_product_csv(prev2_prod_f) if prev2_prod_f else []

    if not store_cur:
        print("│  ❌ 本月门店销售数据为空!")
        return 1

    # ═══ 日期范围 ═══
    all_dates = sorted(set(r['date'] for r in store_cur))
    print(f"│  数据范围: {all_dates[0]} ~ {all_dates[-1]} ({len(all_dates)}天)")

    # 如果是上月的文件（比如本月文件实际包含上月数据），
    # 上月文件用于月环比，日/周环比优先从本月文件切片
    # 如果昨天不在本月文件中，尝试用上月文件
    # 但一般情况下本月文件应该包含昨天

    if yesterday not in all_dates:
        print(f"│  ⚠️ 昨日 {yesterday} 不在本月数据中!")
        # 尝试找包含昨天的文件
        if store_prev and yesterday in set(r['date'] for r in store_prev):
            print(f"│  → 上月文件包含昨天数据，将用作本期源")
            store_cur, store_prev = store_prev, store_cur
            cat_cur, cat_prev = cat_prev, cat_cur
            rec_cur, rec_prev = rec_prev, rec_cur
        else:
            # 数据源滞后：回退到本月实际存在的最新日期，避免日报显示 ¥0
            fallback = all_dates[-1]
            print(f"│  → 数据源滞后，自动回退到最新数据日期: {fallback}")
            yesterday = fallback

    # ═══ 日报: 昨天 vs 上周同星期 ═══
    print(f"\n┌─ 📅 日报 ────────────────────────────")
    daily_date = yesterday
    daily_compare = yesterday - timedelta(weeks=1)
    print(f"│  本期: {daily_date}")
    print(f"│  环比: {daily_compare} (同星期)")

    daily = build_period(
        yesterday, targets,
        store_cur, store_cur,         # 本期和上期都优先从本月找
        cat_cur,   cat_cur,
        rec_cur,   rec_cur,
        (daily_date, daily_date),
        (daily_compare, daily_compare),
        daily_date.strftime('%Y-%m-%d'),
        daily_compare.strftime('%Y-%m-%d'),
        is_month=False, is_day=True,
        # 上期=上周同日：可能落在上月，故本期+上月三级数据一并给 build_period 按日期命切片
        l3_cur=l3_cur, l3_prev=list(l3_cur) + list(l3_prev or []),
    )

    # 如果上期数据在当月找不到(跨月)，回退到上月文件
    if daily['last_period_sales'] == 0 and store_prev:
        print("│  ℹ️  上期不在本月，回退到上月...")
        prev_store_rows = [r for r in store_prev if r['date'] == daily_compare] if store_prev else []
        prev_cat_rows   = [r for r in cat_prev   if r['date'] == daily_compare] if cat_prev else []
        prev_rec_rows   = [r for r in rec_prev   if r['date'] == daily_compare] if rec_prev else []

        prev_stores = agg_stores(prev_store_rows, targets)
        # 日目标缩放
        prev_month_days = calendar_month_days(daily_compare)
        for p in prev_stores:
            p['target'] = round(p['target'] / prev_month_days, 2)
        prev_total  = round(sum(s['sales'] for s in prev_stores), 2)
        prev_cust    = sum(s['customers'] for s in prev_stores)
        prev_avg_bill = round(prev_total/prev_cust, 2) if prev_cust > 0 else 0
        prev_achieved = sum(1 for s in prev_stores if s['target'] > 0 and s['sales'] >= s['target'] * 0.85)

        daily['last_period_sales']    = prev_total
        daily['last_period_avg_bill'] = prev_avg_bill
        daily['last_period_achieved'] = prev_achieved

        # 更新排名环比
        calc_ranks(daily['stores'], prev_stores)

        # 区域环比（跨月回退时同步更新各区域上期销售额）
        prev_areas = agg_areas(prev_stores, targets) if prev_stores else []
        prev_area_map = {a['name']: a['sales'] for a in prev_areas}
        for a in daily.get('areas', []):
            a['last_sales'] = prev_area_map.get(a['name'], 0)

        # 品类环比（跨月回退时同步更新上期销售额 + 上期占比）
        prev_cats = agg_categories(prev_cat_rows)
        prev_map  = {c['name']: c['sales'] for c in prev_cats}
        prev_share_map = {c['name']: c['share'] for c in prev_cats}
        for c in daily['category_breakdown']:
            c['last_sales'] = prev_map.get(c['name'], 0)
            c['last_share'] = prev_share_map.get(c['name'], 0)

        # 储值环比
        prev_rec = agg_recharge(prev_rec_rows)
        daily['recharge']['last'] = prev_rec['total']

        # 门店增强 + 充值明细(跨月回退)
        daily_rec_map = collect_store_recharge(rec_cur, (daily_date, daily_date))
        prev_rec_map_daily = collect_store_recharge(rec_prev, (daily_compare, daily_compare)) if rec_prev else defaultdict(float)
        enrich_stores(daily['stores'], prev_stores, daily_rec_map, prev_rec_map_daily)
        for rd in daily.get('recharge_detail', []):
            rd['last_received'] = round(prev_rec_map_daily.get(rd['store'], 0), 2)

    # 日报商品Top50: 合并本月+上月，确保跨月环比有数据
    if prod_cur or prod_prev:
        prod_all = prod_cur + prod_prev
        daily['product_top50'] = build_product_top50(
            prod_all, prod_all, (daily_date, daily_date), (daily_compare, daily_compare)
        )
        if daily['product_top50']:
            print(f"│  📦 商品Top50: {len(daily['product_top50'])} 个")

    write_json(OUTPUT_DIR / "daily.json", daily)
    write_json(HISTORY / f"{daily_date.strftime('%Y-%m-%d')}.json", daily)
    print(f"│  ✅ daily.json  ¥{daily['total_sales']:,.0f} (环比 ¥{daily['last_period_sales']:,.0f})")

    # ═══ 周报：支持回顾多周（本周 + 往前 N 周，按钮切换）═══
    print(f"\n┌─ 📊 周报（多周可回顾）──────────────")
    wd = yesterday.weekday()  # 0=Mon, 6=Sun
    week_start = yesterday - timedelta(days=wd)

    # 跨月合并：本周/历史周可能落在不同月份文件里
    store_merged = list(store_cur) + list(store_prev or []) + list(store_prev2 or [])
    cat_merged   = list(cat_cur)   + list(cat_prev   or []) + list(cat_prev2   or [])
    rec_merged   = list(rec_cur)   + list(rec_prev   or []) + list(rec_prev2   or [])
    prod_merged  = list(prod_cur)  + list(prod_prev  or []) + list(prod_prev2  or [])
    l3_merged    = list(l3_cur)    + list(l3_prev    or []) + list(l3_prev2    or [])

    def _make_week(ws, we, pws, pwe, tag):
        _full = (we >= ws + timedelta(days=6))
        _lc = (f"{ws.strftime('%m/%d')} ~ {we.strftime('%m/%d')}" if _full
               else f"{ws.strftime('%m/%d')} ~ {(ws + timedelta(days=6)).strftime('%m/%d')} (截至{we.strftime('%m/%d')})")
        rep = build_period(
            we, targets,
            store_merged, store_merged,
            cat_merged, cat_merged,
            rec_merged, rec_merged,
            (ws, we), (pws, pwe),
            _lc, f"上周 ({pws.strftime('%m/%d')}-{pwe.strftime('%m/%d')})",
            is_month=False, is_day=False,
            l3_cur=l3_merged, l3_prev=l3_merged,
        )
        rep['daily_revenue'] = build_daily_revenue(
            [r for r in store_merged if ws <= r['date'] <= we], (ws, we),
            [r for r in store_merged if pws <= r['date'] <= pwe], (pws, pwe),
            is_weekly=True)
        if prod_merged:
            rep['product_top50'] = build_product_top50(
                prod_merged, prod_merged, (ws, we), (pws, pwe))
        rep['range_cur']  = f"{ws} ~ {we}"
        rep['range_prev'] = f"{pws} ~ {pwe}"
        rep['pair_mode']  = 'week'
        rep['pair_label'] = f"{ws.strftime('%m/%d')} ~ {we.strftime('%m/%d')}"
        _g = (rep['total_sales'] / rep['last_period_sales'] - 1) * 100 if rep['last_period_sales'] else 0
        print(f"│  [{tag}] {ws.strftime('%m/%d')}~{we.strftime('%m/%d')}"
              f" vs {pws.strftime('%m/%d')}~{pwe.strftime('%m/%d')} | "
              f"¥{rep['total_sales']:,.0f} vs ¥{rep['last_period_sales']:,.0f} ({_g:+.2f}%)")
        return rep

    WEEK_LOOKBACK = 8            # 最多可回顾 8 周（数据不够会自动跳过）
    week_pairs, week_options = {}, []
    for k in range(WEEK_LOOKBACK):
        ws  = week_start - timedelta(weeks=k)
        pws = ws - timedelta(weeks=1)
        we  = yesterday if k == 0 else ws + timedelta(days=6)
        pwe = pws + timedelta(days=6)
        if not any(ws <= r['date'] <= we for r in store_merged):
            continue
        if not any(pws <= r['date'] <= pwe for r in store_merged):
            continue
        key = ws.strftime('%Y-%m-%d')
        rep = _make_week(ws, we, pws, pwe, '本周' if k == 0 else f'-{k}周')
        rep['week_start'] = key
        week_pairs[key] = rep
        week_options.append({
            'key': key,
            'label': f"{ws.strftime('%m/%d')}~{we.strftime('%m/%d')}",
            'sub':   (f"vs {pws.strftime('%m/%d')}~{pwe.strftime('%m/%d')}"
                      + ("　· 本周" if k == 0 else "")),
            'default': k == 0,
            'days': (we - ws).days + 1,
        })

    if not week_options:
        print("│  ❌ 没有任何可用的周区间")
        return 1

    # 默认对：优先取「最近一个完整 7 天周」。
    # 周初（数据只到周一/周二）时，当周本期只有 1~2 天，与上期整周相比会出现 -80% 量级的假摔，
    # 故默认落在上一完整周；进行中的当周仍保留在按钮里可手动选。
    _def_idx = next((i for i, o in enumerate(week_options) if o.get('days') == 7), 0)
    for _i, _o in enumerate(week_options):
        _o['default'] = (_i == _def_idx)
    if _def_idx != 0:
        week_options[0]['sub'] += '　· 进行中'
        print(f"│  ℹ️  当周仅 {week_options[0]['days']} 天（周初，与上期整周不可比）"
              f"→ 默认对改为最近完整周 {week_options[_def_idx]['label']}")
    _key0 = week_options[_def_idx]['key']

    weekly = dict(week_pairs[_key0])
    weekly['pair_options'] = week_options
    weekly['pairs']        = week_pairs
    weekly['default_pair'] = _key0
    _w0 = week_options[_def_idx]
    write_json(OUTPUT_DIR / "weekly.json", weekly)
    print(f"│  ✅ weekly.json  默认={_w0['label']} 共 {len(week_pairs)} 周可选")

    # ═══ 月报：支持「当月 vs 上月（同期）」与「最近两个完整月」两套对比 ═══
    # · 默认对 = 当月 vs 上月，**同期对齐**（如 10/1~10/3 vs 9/1~9/3），天数一致才可比
    # · 完整对 = 最近两个完整自然月（如 9月 vs 8月），另附整月口径
    # 维度对齐周报：双口径 KPI / 品类占比 / 单品Top50 / 时段 / 充值 / 门店增长率排名。
    print(f"\n┌─ 📈 月报（双对比：当月同期 + 完整月）──")

    all_store_rows = list(store_cur) + list(store_prev or []) + list(store_prev2 or [])
    all_cat_rows   = list(cat_cur)   + list(cat_prev   or []) + list(cat_prev2   or [])
    all_rec_rows   = list(rec_cur)   + list(rec_prev   or []) + list(rec_prev2   or [])
    all_l3_rows    = list(l3_cur)    + list(l3_prev    or []) + list(l3_prev2    or [])
    all_prod_rows  = list(prod_cur)  + list(prod_prev  or []) + list(prod_prev2  or [])

    cur_ym        = max(ym_key(r['date']) for r in store_cur)
    prev_file_ym  = max(ym_key(r['date']) for r in store_prev)  if store_prev  else None
    prev2_file_ym = max(ym_key(r['date']) for r in store_prev2) if store_prev2 else None

    _c_start, _c_end = month_range(cur_ym)
    cur_month_complete = (yesterday >= _c_end)

    def _rows_in(ymk, rows, end=None):
        a, b = month_range(ymk)
        if end:
            b = min(b, end)
        return [r for r in rows if a <= r['date'] <= b]

    # ── 选定「完整对」：最近的完整自然月及其前一月（数据驱动，剔除进行中的当月）──
    def _has_last_day(k):
        return any(r['date'] == month_range(k)[1] for r in all_store_rows)

    _avail = sorted(set(ym_key(r['date']) for r in all_store_rows))
    if not _avail:
        _complete = []
    elif _has_last_day(_avail[-1]):
        _complete = _avail
    else:
        _complete = _avail[:-1]
    if len(_complete) >= 2:
        full_cur_ym, full_prev_ym = _complete[-1], _complete[-2]
    elif len(_complete) == 1:
        full_cur_ym, full_prev_ym = _complete[0], prev_ym_key(_complete[0])
    else:
        full_cur_ym, full_prev_ym = cur_ym, prev_ym_key(cur_ym)
    if full_prev_ym != prev_ym_key(full_cur_ym):
        print(f"│  ⚠️  完整对两月不连续：{ym_str(full_prev_ym)} / {ym_str(full_cur_ym)}"
              f"（数据盘缺 {ym_str(prev_ym_key(full_cur_ym))}）→ 建议补齐该月 CSV")

    # 时段（无日期列）先按月份载入，供两套对比共用
    hourly_by_ym = {}
    hourly_area_by_ym = {}   # 区域切片版：{ym: {area: [hourly...]}}
    for _ymk in (cur_ym, prev_file_ym, prev2_file_ym, full_cur_ym, full_prev_ym):
        if _ymk is None or _ymk in hourly_by_ym:
            continue
        _hp = (idx.get(_ymk) or {}).get('hourly')
        if _hp:
            _v = load_hourly_csv(_hp, targets['stores'])
            if _v:
                hourly_by_ym[_ymk] = _v
            try:
                _va = load_hourly_by_area(_hp, targets['stores'])
                if _va:
                    hourly_area_by_ym[_ymk] = _va
            except Exception as _e:
                print(f"│  ⚠️ 时段区域切片失败({ym_str(_ymk)}): {_e}")

    def _make_pair(cur_k, prev_k, cur_end, prev_end, targets_cur, mode, tag):
        """构造一套月报数据；mode='sync' 同期对齐 / 'full' 整月"""
        cs_, _ = month_range(cur_k)
        ps_, _ = month_range(prev_k)
        cur_stores  = _rows_in(cur_k,  all_store_rows, cur_end)
        prev_stores = _rows_in(prev_k, all_store_rows, prev_end)
        cur_cat     = _rows_in(cur_k,  all_cat_rows,   cur_end)
        prev_cat    = _rows_in(prev_k, all_cat_rows,   prev_end)
        cur_rec     = _rows_in(cur_k,  all_rec_rows,   cur_end)
        prev_rec    = _rows_in(prev_k, all_rec_rows,   prev_end)
        cur_l3      = _rows_in(cur_k,  all_l3_rows,    cur_end)
        prev_l3     = _rows_in(prev_k, all_l3_rows,    prev_end)

        _lc = f"{cs_.strftime('%Y年%m月')} (1-{cur_end.day}日)"
        _lp = f"{ps_.strftime('%Y年%m月')}" + (f" (1-{prev_end.day}日)" if mode == 'sync' else "")

        rep = build_period(
            cur_end, targets_cur,
            cur_stores, prev_stores, cur_cat, prev_cat, cur_rec, prev_rec,
            (cs_, cur_end), (ps_, prev_end),
            _lc, _lp, is_month=True,
            l3_cur=cur_l3, l3_prev=prev_l3,
        )
        rep['report_month']      = ym_str(cur_k)
        rep['report_prev_month'] = ym_str(prev_k)
        rep['pair_mode']         = mode
        rep['range_cur']         = f"{cs_} ~ {cur_end}"
        rep['range_prev']        = f"{ps_} ~ {prev_end}"
        rep['pair_label']        = f"{cur_k[1]}月 vs {prev_k[1]}月"

        rep['daily_revenue'] = build_daily_revenue(
            cur_stores, (cs_, cur_end), prev_stores, (ps_, prev_end), is_weekly=False)

        # 时段：CSV 无日期列 → 无法切片到「上期同期」。
        # 同期模式下仍然给上期，但上期=整月口径 → 绝对值不可比，**占比结构可比**
        # 前端据 scope_mismatch 只画占比、不画上期实收柱，并显示口径提示
        _hc = hourly_by_ym.get(cur_k)
        if _hc:
            _hp = hourly_by_ym.get(prev_k)
            rep['hourly_data'] = {
                'cur': _hc,
                'prev': _hp or [],
                'sync_limited': (mode == 'sync'),
                'scope_mismatch': (mode == 'sync'),
                # 时段 CSV 是整表汇总 → 上期永远是「整月」；本期在同期模式下只到 cur_end
                'cur_label': f"{cur_k[1]}月" + (f"（1-{cur_end.day}日）" if mode == 'sync' else "（整月）"),
                'prev_label': f"{prev_k[1]}月（整月）",
            }
            # ── 时段区域切片 → 挂到各区 areaData，供切区跟随 ──
            _hac = hourly_area_by_ym.get(cur_k, {})
            _hap = hourly_area_by_ym.get(prev_k, {})
            if _hac and rep.get('areaData'):
                for _an, _ad in rep['areaData'].items():
                    _acur = _hac.get(_an)
                    if _acur:
                        _ad['hourly_data'] = {
                            'cur': _acur,
                            'prev': _hap.get(_an, []),
                            'sync_limited': (mode == 'sync'),
                            'scope_mismatch': (mode == 'sync'),
                            'cur_label': rep['hourly_data']['cur_label'],
                            'prev_label': rep['hourly_data']['prev_label'],
                        }

        if all_prod_rows:
            rep['product_top50'] = build_product_top50(
                all_prod_rows, all_prod_rows, (cs_, cur_end), (ps_, prev_end))

        # 口径修正对比：单店日均（按「实际对比天数」计，同期模式下两天数相等）
        _cur_d, _prev_d = cur_end.day, prev_end.day
        _cur_active  = [s for s in rep['stores'] if s['sales'] > 0]
        _prev_active = [s for s in rep['stores'] if s.get('last_sales', 0) > 0]
        _ct, _pt = rep['total_sales'], rep['last_period_sales']
        _cpd = _ct / _cur_d / len(_cur_active)  if _cur_active  else 0
        _ppd = _pt / _prev_d / len(_prev_active) if _prev_active else 0
        rep['comparison'] = {
            'cur':  {'month': ym_str(cur_k),  'days': _cur_d,  'stores': len(_cur_active),
                     'total': round(_ct, 2), 'daily_avg': round(_ct / _cur_d, 2),
                     'per_store_daily': round(_cpd, 2)},
            'prev': {'month': ym_str(prev_k), 'days': _prev_d, 'stores': len(_prev_active),
                     'total': round(_pt, 2), 'daily_avg': round(_pt / _prev_d, 2),
                     'per_store_daily': round(_ppd, 2)},
            'total_growth':           round((_ct / _pt - 1) * 100, 2) if _pt else 0,
            'per_store_daily_growth': round((_cpd / _ppd - 1) * 100, 2) if _ppd else 0,
        }
        _c = rep['comparison']
        # 同期模式：另附「上月全月」作参照（用户要求：两个都给）
        if mode == 'sync':
            _pfx  = _rows_in(prev_k, all_store_rows)
            _pe_  = month_range(prev_k)[1]
            _ptot = sum(r['revenue'] for r in _pfx)
            _pday = calendar_month_days(date(prev_k[0], prev_k[1], 1))
            _psto = len(set(r['store'] for r in _pfx))
            rep['ref_prev_full'] = {
                'label':  f"{prev_k[1]}月全月",
                'range':  f"{ps_} ~ {_pe_}",
                'total':  round(_ptot, 2),
                'days':   _pday,
                'stores': _psto,
                'per_store_daily': round(_ptot / _pday / _psto, 2) if _psto else 0,
            }
        print(f"│  [{tag}] {ym_str(prev_k)} → {ym_str(cur_k)} ({mode}) "
              f"{rep['range_prev']} vs {rep['range_cur']} | "
              f"¥{_ct:,.0f} vs ¥{_pt:,.0f} ({_c['total_growth']:+.2f}%) | "
              f"单店日均 ¥{_c['cur']['per_store_daily']:,.2f} vs ¥{_c['prev']['per_store_daily']:,.2f} "
              f"({_c['per_store_daily_growth']:+.2f}%)")
        return rep

    # ① 默认对：当月 vs 上月·同期
    default_cur_k, default_prev_k = cur_ym, prev_ym_key(cur_ym)
    _cds = sorted(set(r['date'] for r in _rows_in(default_cur_k, all_store_rows)))
    _def_cur_end = _cds[-1] if _cds else _c_end
    _pcal = calendar_month_days(date(default_prev_k[0], default_prev_k[1], 1))
    _def_prev_end = date(default_prev_k[0], default_prev_k[1], min(_def_cur_end.day, _pcal))
    targets_default = targets if default_cur_k == cur_ym else (load_targets_for_month(ym_str(default_cur_k)) or targets)

    # ② 完整对：最近两个完整月
    _fped = sorted(set(r['date'] for r in _rows_in(full_prev_ym, all_store_rows)))
    _fced = sorted(set(r['date'] for r in _rows_in(full_cur_ym, all_store_rows)))
    _full_cur_end  = _fced[-1] if _fced else month_range(full_cur_ym)[1]
    _full_prev_end = _fped[-1] if _fped else month_range(full_prev_ym)[1]
    if full_cur_ym == cur_ym:
        targets_full = targets
    else:
        targets_full = load_targets_for_month(ym_str(full_cur_ym)) or targets

    pair_default_key = f"{ym_str(default_cur_k)}_vs_{ym_str(default_prev_k)}"
    pair_full_key    = f"{ym_str(full_cur_ym)}_vs_{ym_str(full_prev_ym)}"

    pair_default = _make_pair(default_cur_k, default_prev_k, _def_cur_end, _def_prev_end,
                              targets_default, 'sync', '当期同期') if _rows_in(default_cur_k, all_store_rows) else None
    pair_full = _make_pair(full_cur_ym, full_prev_ym, _full_cur_end, _full_prev_end,
                           targets_full, 'full', '完整月')

    # 「完整月」对里若含当月（当月已收官），标记为 complete
    for _r, _ymk in ((pair_default, default_cur_k), (pair_full, full_cur_ym)):
        if _r:
            _r['month_complete'] = (_ymk == cur_ym and cur_month_complete)

    # ── 任务月份 vs 数据月份 一致性检查 ──
    month_warning = None
    cur_month_start = date(cur_ym[0], cur_ym[1], 1)
    _tm = (targets.get('_meta') or {}).get('month')
    _dm = ym_str(cur_ym)
    if _tm and _tm != _dm:
        month_warning = {
            'task_month': _tm, 'data_month': _dm,
            'data_range': f"{cur_month_start} ~ {yesterday}",
            'msg': (f"当前任务口径为 {_tm}，但数据盘最新数据为 {_dm}"
                    f"（{cur_month_start} ~ {yesterday}）。完成率与日均跟踪暂不可用，"
                    f"请导出当月数据后重新更新。"),
        }
        print(f"│  ⚠️  任务月份({_tm}) ≠ 数据月份({_dm}) → 已写入 month_warning，前端将显示提示条")

    # ── 日任务跟踪（当前月，与 pair 无关）──
    daily_track = build_daily_track(store_cur, (cur_month_start, yesterday), targets,
                                    month_label=ym_str(cur_ym))
    _dt = daily_track
    print(f"│  📅 日任务跟踪({_dt['month']}): {_dt['month_days']}天 / 已过 {_dt['elapsed_days']}天 / "
          f"累计 ¥{_dt['total']['cum']:,.0f} vs 应达 ¥{_dt['total']['cum_target']:,.0f} "
          f"({_dt['total']['rate']:.1f}%)")

    # 组装：顶层 = 默认对（兼容旧消费方），另挂 pairs / pair_options
    pairs = {}
    if pair_default:
        pairs[pair_default_key] = pair_default
    if pair_full and pair_full_key != pair_default_key:
        pairs[pair_full_key] = pair_full
    pair_options = []
    if pair_default:
        pair_options.append({'key': pair_default_key, 'label': f"{default_cur_k[1]}月 vs {default_prev_k[1]}月",
                             'sub': f"同期 1–{_def_cur_end.day} 日", 'default': True})
    if pair_full and pair_full_key != pair_default_key:
        pair_options.append({'key': pair_full_key, 'label': f"{full_cur_ym[1]}月 vs {full_prev_ym[1]}月",
                             'sub': "完整月", 'default': False})

    monthly = dict(pair_default or pair_full or {})
    for _k, _r in pairs.items():
        _r['daily_track'] = daily_track
        if month_warning:
            _r['month_warning'] = month_warning
    # ⚠️ monthly 是循环之前的浅拷贝 → 必须补写，否则顶层默认对拿不到 daily_track（帕累托面板会空）
    monthly['daily_track'] = daily_track
    if month_warning:
        monthly['month_warning'] = month_warning
    monthly['pair_options'] = pair_options
    monthly['pairs'] = pairs
    monthly['default_pair'] = pair_options[0]['key'] if pair_options else ''

    write_json(OUTPUT_DIR / "monthly.json", monthly)
    print(f"│  ✅ monthly.json  默认对={monthly['default_pair']}  共 {len(pairs)} 套对比")

    print(f"\n{'=' * 60}")
    print(f"  ✅ 全部完成: daily.json + weekly.json + monthly.json")
    print(f"  刷新浏览器查看最新数据")
    print("=" * 60)
    return 0


# ═══ CLI ═══
if __name__ == '__main__':
    mode = "all"
    target_date = None

    for i, a in enumerate(sys.argv):
        if a == '--mode' and i+1 < len(sys.argv):
            mode = sys.argv[i+1]
        if a == '--date' and i+1 < len(sys.argv):
            try:
                target_date = datetime.strptime(sys.argv[i+1], '%Y-%m-%d').date()
            except ValueError:
                print(f"❌ 日期格式错误，应为 YYYY-MM-DD")
                exit(1)

    yesterday = target_date or DEFAULT_YESTERDAY
    run(yesterday)
