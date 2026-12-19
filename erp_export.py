# -*- coding: utf-8 -*-
"""济南看板 · ERP 数据自动导出

用 ERP（钱鲸云 hmt.zkn.zhekouniu.net）的报表接口直接取数，产出与手工导出
完全一致的 CSV，落到 D:/zkn/济南/数据/ 供 convert.py 消费。

已打通：
  - 客单分析报表        report 124
  - 商品时段销售分析    report 571
  - 商品销售分析        report 437 明细 → 按 (日期, sku) 汇总
  - 类别销售分析        report 437 明细 → 按 (日期, 门店, 一级类别) 汇总
  - 三级类别毛利分析    report 437 明细 → 按 (日期, 门店, 一级类别, 二级类别) 汇总

用法：
  python erp_export.py                       # 本月 1 号 ~ 昨天
  python erp_export.py --start 2026-12-01 --end 2026-12-07
  python erp_export.py --only 客单 时段       # 只导某几张
"""
import json, os, sys, csv, hashlib, urllib.request, urllib.parse, datetime, argparse, collections
from decimal import Decimal, ROUND_HALF_UP

BASE = {
    'common': 'https://common.zkn.zhekouniu.net',
    'finance': 'https://finance.zkn.zhekouniu.net',
}
HEAD = {'Accept': 'application/json, text/plain, */*',
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                      '(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36 Edg/158.0.0.0'}
CONF_PATH = os.environ.get('ZKN_CONF_PATH') or r'D:/zkn/济南/任务配置/erp_config.json'
# 凭据只从「环境变量(云端 Secrets)」或「本地 erp_config.json」读取，绝不写入代码。
# 仓库为 public，任何硬编码密码都会泄露 —— 本地首次使用请在 D:/zkn/济南/任务配置/erp_config.json 配置。
DEFAULT_CONF = {
    'tenant_id': os.environ.get('ERP_TENANT_ID') or '16679',
    'account_mobile': os.environ.get('ERP_ACCOUNT_MOBILE') or '18848856069',
    'password_md5': os.environ.get('ERP_PASSWORD_MD5') or '',
    'out_dir': os.environ.get('ZKN_DATA_DIR') or r'D:/zkn/济南/数据',
}
METRICS = ['销售数量', '销售金额', '实收金额', '未税实收金额', '税额',
           '销售成本', '未税销售成本', '毛利金额', '综合毛利额', '毛利率(%)', '综合毛利率(%)']
SRC = ['sales_num', 'sales_amt', 'sales_actual_amt', 'untaxed_sales_actual_amt', 'output_tax_amt',
       'sales_cost', 'untaxed_sales_cost', 'sales_grossprofit_amt', 'combined_grossprofit_amt']


def load_conf():
    # 云端：凭据由环境变量(Secrets)注入 → 直接用内存配置，绝不写盘（避免密码落到 runner 磁盘）
    if os.environ.get('ERP_PASSWORD_MD5') or os.environ.get('ZKN_CLOUD'):
        return dict(DEFAULT_CONF)
    if os.path.exists(CONF_PATH):
        c = json.load(open(CONF_PATH, encoding='utf-8'))
        d = dict(DEFAULT_CONF); d.update(c); return d
    os.makedirs(os.path.dirname(CONF_PATH), exist_ok=True)
    json.dump(DEFAULT_CONF, open(CONF_PATH, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return dict(DEFAULT_CONF)


def login(conf):
    body = json.dumps({'tenant_id': str(conf['tenant_id']), 'account_mobile': conf['account_mobile'],
                       'account_password': conf['password_md5'], 'source_type': 7}).encode()
    req = urllib.request.Request(BASE['common'] + '/api/custom/tenant/login', data=body,
                                 headers={'Content-Type': 'application/json'})
    d = json.loads(urllib.request.urlopen(req, timeout=60).read().decode())
    if d.get('status') != '200':
        raise RuntimeError('ERP 登录失败：%s' % d.get('msg'))
    return d['data']['access_token']


def q2(x):
    return Decimal(str(x)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def fmt(v):
    """与 ERP 导出保持一致：2 位小数（四舍五入）、去掉尾零、整数不带小数点"""
    if v is None or v == '':
        return ''
    try:
        d = q2(v)
    except Exception:
        return str(v)
    if d == d.to_integral_value():
        return str(int(d))
    return ('%.2f' % d).rstrip('0').rstrip('.')


def d2s(s):
    """2026-12-01 → 2026/12/1（ERP 导出风格，无前导零）"""
    y, m, d = s.split('-')
    return '%s/%d/%d' % (y, int(m), int(d))


class Erp(object):
    def __init__(self, token, conf=None):
        self.tok = token
        self.conf = conf          # 保留配置以便 token 过期自动重登
        self._lock = __import__('threading').RLock()

    def _relogin(self):
        """token 过期（status 323 not authenticated）时自动重登，线程安全。"""
        with self._lock:
            if self.conf:
                self.tok = login(self.conf)
                print('   ↻ ERP token 已自动刷新')

    def _get(self, svc, path, query=''):
        url = BASE[svc] + path + ('?' + query if query else '')
        last = None
        for attempt in range(4):
            h = dict(HEAD); h['Authorization'] = 'Bearer ' + self.tok
            try:
                d = json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=240)
                               .read().decode('utf-8', 'ignore'))
                # token 失效 → 重登后继续重试，不计入失败
                if str(d.get('status')) == '323' or 'not authenticated' in str(d.get('msg', '')).lower():
                    last = d
                    self._relogin()
                    continue
                return d
            except Exception as e:
                last = e
                if attempt == 3:
                    raise
                print('   重试 %d: %s' % (attempt + 1, str(e)[:60]))
        return last if isinstance(last, dict) else {'status': '-1', 'msg': str(last)[:200]}

    def post(self, path, payload, timeout=240):
        url = BASE['finance'] + path
        h = dict(HEAD); h['Authorization'] = 'Bearer ' + self.tok; h['Content-Type'] = 'application/json'
        for attempt in range(3):
            try:
                r = urllib.request.urlopen(urllib.request.Request(url, data=json.dumps(payload).encode(),
                                                                 headers=h), timeout=timeout)
                return json.loads(r.read().decode('utf-8', 'ignore'))
            except Exception as e:
                if attempt == 2:
                    raise
                print('   重试 %d: %s' % (attempt + 1, str(e)[:60]))

    def self_analysis(self, table_id, start, end, dimension_ids, index_ids, page_size=500):
        """自助分析取数（充值销售汇总 table 59 用的就是这套）"""
        rows, page = [], 1
        while True:
            payload = {'page_num': page, 'page_size': page_size, 'indexIds': index_ids,
                       'whereList': '[]', 'dimensionIds': dimension_ids,
                       'date_end': end, 'date_end_2': None, 'date_start_2': None, 'date_start': start,
                       'is_down': None, 'table_id': str(table_id), 'refreshe': False}
            d = self.post('/api/selfanalysis/selfAnalysis', payload)
            if d.get('status') != '200':
                raise RuntimeError('自助分析 %s 第 %d 页失败：%s' % (table_id, page, str(d)[:200]))
            lst = (d.get('data') or {}).get('list') or []
            if not lst:
                break
            rows.extend(lst)
            page += 1
        return rows

    def report(self, rid, params, page_size=2000):
        """翻页拉整张报表。翻到空页才停 —— 中途个别页返回不足 page_size 要重取，
        否则会像 12/3 那样静默少 7000 行（2026-12-08 踩过）。
        首页空 → 可能是限流/瞬时故障，重试几次再认定真无数据。"""
        rows, page = [], 1
        empty_retry = 0
        while True:
            lst = self._page(rid, params, page, page_size)
            if not lst:
                if page == 1 and empty_retry < 2:
                    empty_retry += 1
                    import time as _t; _t.sleep(3)
                    continue
                break
            if len(lst) < page_size and page > 1:          # 疑似截断，重取一次
                again = self._page(rid, params, page, page_size)
                if len(again) > len(lst):
                    lst = again
            rows.extend(lst)
            page += 1
        return rows

    def _page(self, rid, params, page, page_size):
        q = {'page_num': page, 'page_size': page_size, 'total': 0, 'form_type': 1, 'chart_type': '',
             'id': rid, 'params': json.dumps(params, ensure_ascii=False, separators=(',', ':'))}
        import time as _t
        last = None
        for k in range(5):
            d = self._get('finance', '/api/reportform/getData', urllib.parse.urlencode(q, safe=':,'))
            last = d
            st = str(d.get('status'))
            if st == '200':
                return ((d.get('data') or {}).get('form_data') or {}).get('list') or []
            # 502/503/504/超时 等临时故障 → 退避重试；323 已由 _get 内部重登
            if st in ('502', '503', '504', '-1'):
                _t.sleep(3 + k * 4)
                continue
            break
        raise RuntimeError('报表 %s 第 %d 页失败：%s' % (rid, page, str(last)[:200]))


def write_csv(path, header, rows, title=None):
    tmp = path + '.tmp'
    with open(tmp, 'w', newline='', encoding='gbk', errors='replace') as f:
        w = csv.writer(f, lineterminator='\r\n')
        if title:
            w.writerow([title] + [''] * (len(header) - 1))
        w.writerow(header)
        for r in rows:
            w.writerow(r)
    os.replace(tmp, path)
    return len(rows)


# ───────────────────────── 各报表 ─────────────────────────

def exp_perprice(erp, start, end, out_dir, prefix):
    params = {'org_code': None, 'date_type': 'date', 'start_date': start, 'end_date': end,
              'business_city_code': '', 'store_no': '', 'sku_no': '', 'sku_name': '', 'sku_source': ''}
    rows = erp.report(124, params, page_size=5000)
    rows.sort(key=lambda r: (r.get('date_name') or '', r.get('store_no') or ''))
    hdr = ['时间', '机构名称', '门店编号', '门店名称', '门店类型', '销售数量', '销售金额', '实收金额', '订单数', '客单价']
    body = [[d2s(r['date_name']), r.get('org_name', ''), r.get('store_no', ''), r.get('store_name', ''),
             r.get('store_type_name', ''), fmt(r.get('sales_num')), fmt(r.get('sales_amt')),
             fmt(r.get('sales_actual_amt')), fmt(r.get('order_num')), fmt(r.get('per_customer_amt'))] for r in rows]
    return write_csv(os.path.join(out_dir, prefix + '客单分析报表.csv'), hdr, body, title='客单分析报表'), rows


def exp_bytime(erp, start, end, out_dir, prefix):
    params = {'org_code': None, 'end_date': end, 'start_date': start, 'store_no': '',
              'back_cate_lv1_code': None, 'back_cate_lv2_code': None, 'back_cate_lv3_code': None,
              'back_cate_lv4_code': None, 'back_cate_lv5_code': None}
    rows = erp.report(571, params, page_size=5000)
    rows.sort(key=lambda r: (r.get('store_no') or '', r.get('hour_name') or ''))
    hdr = ['小时', '门店编号', '门店名称', '销售数量', '销售金额', '实收金额', '订单数', '客单价']
    body = [[r.get('hour_name', ''), r.get('store_no', ''), r.get('store_name', ''),
             fmt(r.get('sales_num')), fmt(r.get('sales_amt')), fmt(r.get('sales_actual_amt')),
             fmt(r.get('order_num')), fmt(r.get('per_customer_amt'))] for r in rows]
    return write_csv(os.path.join(out_dir, prefix + '商品时段销售分析.csv'), hdr, body, title='商品时段销售分析'), rows


def exp_recharge(erp, start, end, out_dir, prefix):
    """充值销售汇总（自助分析 table 59：日期+门店 维度，实付/到账 指标）"""
    rows = erp.self_analysis(59, start, end, '6,161', '212,141', page_size=500)
    # 固定按 (日期, 门店编号) 排序：ERP 返回的是充值时间序，手工导出与接口不同；
    # 数值集合完全一致，只是行序，排序后每次产出可复现（便于日更 diff）
    rows.sort(key=lambda r: (r.get('date_name') or '', r.get('store_no') or ''))
    hdr = ['日期', '门店编号', '门店名称', '实付金额', '到账金额']
    body = [[d2s(r['date_name']), r.get('store_no', ''), r.get('store_name', ''),
             fmt(r.get('order_actual_amt')), fmt(r.get('order_arrival_amt'))] for r in rows]
    return write_csv(os.path.join(out_dir, prefix + '充值销售汇总.csv'), hdr, body), rows


def exp_detail(erp, start, end, out_dir, prefix, workers=4):
    """拉 437 逐日明细，再按三种维度汇总，产出 商品/类别/三级 三张表。
    单天约 2 万行/28s，整月串行要 14 分钟 → 用线程池并发拉多天（默认 6 并发）。
    注意：report() 内部按页翻，各天独立请求，互不依赖，可安全并行。"""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    import threading

    d0 = datetime.date.fromisoformat(start)
    d1 = datetime.date.fromisoformat(end)
    days = []
    day = d0
    while day <= d1:
        days.append(day)
        day += datetime.timedelta(days=1)

    def fetch(day_):
        ds = day_.isoformat()
        params = {'from_type': None, 'org_code': None, 'start_date': ds, 'end_date': ds, 'date_type': 'date',
                  'logistics_center_code': None, 'cate_code': None, 'store_no': None, 'sku_no': None,
                  'back_cate_lv1_code': None, 'back_cate_lv2_code': None, 'back_cate_lv3_code': None,
                  'back_cate_lv4_code': None, 'back_cate_lv5_code': None, 'index_column_name': None}
        # 单天正常应有上万行；返回 0 行 / 5xx / 网络异常 大概率是限流或瞬时故障 → 最多重试 5 次
        import time as _t
        for k in range(6):
            try:
                rows = erp.report(437, params, page_size=2000)
            except Exception as e:
                print('   %s 请求异常(%s)，重试 %d/5' % (ds, str(e)[:60], k + 1))
                _t.sleep(8 + k * 8)
                continue
            if rows:
                return day_, rows
            print('   %s 返回 0 行，重试 %d/5' % (ds, k + 1))
            _t.sleep(5 + k * 5)
        # 真的整天无销售（如闭店）才会走到这，返回空而非报错
        return day_, []

    day_rows = {}
    lock = threading.Lock()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(fetch, d): d for d in days}
        for fut in as_completed(futs):
            try:
                d_, rows = fut.result()
            except Exception as e:
                raise RuntimeError('明细拉取失败(%s): %s' % (futs[fut], e))
            day_rows[d_] = rows
            with lock:
                print('   %s 明细 %d 行' % (d_.isoformat(), len(rows)))

    all_rows = []
    for d_ in days:                       # 按日期顺序拼接，保证输出稳定
        all_rows.extend(day_rows.get(d_, []))

    def sale_date(r):
        t = (r.get('pay_time') or '').strip()
        if t[:4].isdigit():
            return t[:10]
        return (r.get('belong_business_day') or '')[:10]

    all_rows = [r for r in all_rows if start <= sale_date(r) <= end]

    def add(agg, key, r):
        a = agg.get(key)
        if a is None:
            a = agg[key] = [Decimal('0')] * 9
        for i, f in enumerate(SRC):
            try:
                a[i] += Decimal(str(r.get(f) or 0))
            except Exception:
                pass
        return a

    def metrics(a):
        gross = a[2] - a[5]           # 毛利金额 = 实收 - 销售成本
        comb = a[8]
        if a[2] == 0:                 # 实收为 0 时 ERP 留空，不写 0
            r1 = r2 = ''
        else:
            r1 = fmt(gross / a[2] * 100)
            r2 = fmt(comb / a[2] * 100)
        return [fmt(a[0]), fmt(a[1]), fmt(a[2]), fmt(a[3]), fmt(a[4]),
                fmt(a[5]), fmt(a[6]), fmt(gross), fmt(comb), r1, r2]

    # ① 商品销售分析：日期 + sku
    agg, meta = collections.OrderedDict(), {}
    for r in all_rows:
        k = (sale_date(r), r.get('sku_no') or '')
        meta.setdefault(k, r)
        add(agg, k, r)
    hdr = ['日期', 'sku货号', '商品名称', '商品条码'] + METRICS
    body = []
    for k in sorted(agg, key=lambda x: (x[0], x[1])):
        m = meta[k]
        body.append([d2s(k[0]), k[1], m.get('sku_name', ''), m.get('barcode', '') or ''] + metrics(agg[k]))
    n1 = write_csv(os.path.join(out_dir, prefix + '商品销售分析.csv'), hdr, body)

    # ② 类别销售分析：日期 + 门店 + 一级类别
    agg, meta = collections.OrderedDict(), {}
    for r in all_rows:
        parts = (r.get('cate_name') or '').split('/')
        lv1 = parts[1] if len(parts) > 1 else (parts[0] if parts else '')
        k = (sale_date(r), r.get('store_no') or '', lv1)
        meta.setdefault(k, r)
        add(agg, k, r)
    hdr = ['日期', '门店名称', '门店编号', '二级类别'] + METRICS
    body = []
    for k in sorted(agg, key=lambda x: (x[0], meta[x].get('store_name', ''), x[2])):
        m = meta[k]
        body.append([d2s(k[0]), m.get('store_name', ''), k[1], k[2]] + metrics(agg[k]))
    n2 = write_csv(os.path.join(out_dir, prefix + '类别销售分析.csv'), hdr, body)

    # ③ 三级类别毛利分析：日期 + 门店 + 一级 + 二级
    agg, meta = collections.OrderedDict(), {}
    for r in all_rows:
        parts = (r.get('cate_name') or '').split('/')
        lv1 = parts[1] if len(parts) > 1 else (parts[0] if parts else '')
        lv2 = parts[2] if len(parts) > 2 else ''
        k = (sale_date(r), r.get('store_no') or '', lv1, lv2)
        meta.setdefault(k, r)
        add(agg, k, r)
    hdr = ['日期', '门店名称', '门店编号', '二级类别', '三级类别'] + METRICS
    body = []
    for k in sorted(agg, key=lambda x: (x[0], meta[x].get('store_name', ''), x[2], x[3])):
        m = meta[k]
        body.append([d2s(k[0]), m.get('store_name', ''), k[1], k[2], k[3]] + metrics(agg[k]))
    n3 = write_csv(os.path.join(out_dir, prefix + '三级类别毛利分析.csv'), hdr, body)
    print('   商品 %d / 类别 %d / 三级 %d 行' % (n1, n2, n3))
    return n1 + n2 + n3


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--start'), ap.add_argument('--end')
    ap.add_argument('--only', nargs='*', default=None)
    ap.add_argument('--out', default=None)
    a = ap.parse_args()

    conf = load_conf()
    out_dir = a.out or conf['out_dir']
    os.makedirs(out_dir, exist_ok=True)

    today = datetime.date.today()
    end = a.end or (today - datetime.timedelta(days=1)).isoformat()
    start = a.start or end[:8] + '01'
    prefix = '%s_' % start[:7]
    if a.out:                      # 校验模式：不覆盖正式文件
        prefix = '%s_' % start[:7]

    print('导出区间 %s → %s' % (start, end))
    tok = login(conf)
    erp = Erp(tok, conf=conf)      # 带 conf：token 过期可自动重登
    want = a.only or ['客单', '时段', '充值', '明细']

    if '客单' in want:
        n, _ = exp_perprice(erp, start, end, out_dir, prefix); print('  客单 %d 行 → %s客单分析报表.csv' % (n, prefix))
    if '时段' in want:
        n, _ = exp_bytime(erp, start, end, out_dir, prefix); print('  时段 %d 行 → %s商品时段销售分析.csv' % (n, prefix))
    if '充值' in want:
        n, _ = exp_recharge(erp, start, end, out_dir, prefix); print('  充值 %d 行 → %s充值销售汇总.csv' % (n, prefix))
    if '明细' in want:
        exp_detail(erp, start, end, out_dir, prefix)
    print('完成 →', out_dir)


if __name__ == '__main__':
    main()
