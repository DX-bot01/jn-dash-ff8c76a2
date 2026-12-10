# -*- coding: utf-8 -*-
"""
截图 → 销售数据 提取工具
用法:
    python ocr_sales.py <图片路径>                    # 仅识别并打印结构化结果（预览）
    python ocr_sales.py <图片路径> --save             # 识别后写入 data/manual_daily.json
    python ocr_sales.py <图片路径> --json out.json    # 结果另存

原理: rapidocr 识别 → 按 y 坐标聚类成行 → 行内按 x 排序 → 匹配门店名与数字
"""
import sys, os, io, json, re, argparse, datetime as dt
from collections import defaultdict

BASE = os.path.dirname(os.path.abspath(__file__))
TARGETS = r'D:/zkn/济南/任务配置/targets.json'


def norm(n):
    n = (n or '').strip()
    for s in ('（一）', '(一)', '（停用）', '(停用)', '（新）', '(新)'):
        n = n.replace(s, '')
    return n


def load_stores():
    """返回 {归一门店名: 标准门店名}, 以及标准名列表"""
    p = TARGETS
    if not os.path.exists(p):
        p = os.path.join(BASE, '..', 'targets.json')
    t = json.load(io.open(p, encoding='utf-8'))
    names = list(t.get('stores', {}).keys())
    m = {}
    for n in names:
        m[n] = n
        if n.endswith('店'):
            m[n[:-1]] = n
    return m, names


def group_rows(items, y_tol=14):
    """items: [(xc, yc, text, score)]  →  按 y 聚类的行"""
    if not items:
        return []
    items = sorted(items, key=lambda z: z[1])
    rows, cur = [], [items[0]]
    for it in items[1:]:
        if abs(it[1] - cur[-1][1]) <= y_tol:
            cur.append(it)
        else:
            rows.append(cur)
            cur = [it]
    rows.append(cur)
    out = []
    for r in rows:
        r = sorted(r, key=lambda z: z[0])
        out.append(r)
    return out


NUM_RE = re.compile(r'^-?[\d,]+(\.\d+)?$')


def parse_num(t):
    t = (t or '').strip().replace(',', '').replace('¥', '').replace('￥', '').replace('元', '')
    t = t.replace('O', '0').replace('o', '0').replace('l', '1').replace('I', '1')
    t = re.sub(r'[^\d.\-]', '', t)
    if not t or t in ('-', '.', '-.'):
        return None
    try:
        return float(t)
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('image')
    ap.add_argument('--save', action='store_true', help='写入 data/manual_daily.json')
    ap.add_argument('--json', dest='outjson', default=None, help='结果另存为 JSON')
    ap.add_argument('--date', default=None, help='指定日期 YYYY-MM-DD（默认今天）')
    ap.add_argument('--min-amount', type=float, default=0, help='只保留 ≥ 该金额的行')
    args = ap.parse_args()

    if not os.path.exists(args.image):
        print(f'❌ 图片不存在: {args.image}')
        return 1

    from rapidocr_onnxruntime import RapidOCR
    ocr = RapidOCR()
    res, _ = ocr(args.image)
    if not res:
        print('❌ 未识别到任何文本')
        return 1

    items = []
    for box, text, score in res:
        xs = [p[0] for p in box]; ys = [p[1] for p in box]
        items.append((sum(xs) / 4.0, sum(ys) / 4.0, text.strip(), float(score)))

    rows = group_rows(items)
    smap, names = load_stores()

    matched = []          # [{store, numbers:[...]}]
    unmatched = []

    for r in rows:
        texts = [z[2] for z in r]
        line = ''.join(texts)
        # 找门店名
        hit = None
        for t in texts:
            tn = norm(t).replace(' ', '')
            if tn in smap:
                hit = smap[tn]; break
            for k, v in smap.items():
                if len(k) >= 4 and k in tn:
                    hit = v; break
            if hit: break
        if not hit:
            # 整行拼起来再试
            ln = norm(line).replace(' ', '')
            for k, v in smap.items():
                if len(k) >= 4 and k in ln:
                    hit = v; break
        nums = []
        for t in texts:
            if NUM_RE.match(t.replace(' ', '')):
                v = parse_num(t)
                if v is not None:
                    nums.append(v)
        if hit:
            matched.append({'store': hit, 'numbers': nums, 'raw': line})
        elif nums:
            unmatched.append({'numbers': nums, 'raw': line})

    print(f'📷 {os.path.basename(args.image)}')
    print(f'   识别文本块 {len(items)} 个 → {len(rows)} 行；匹配到门店 {len(matched)} 个\n')

    if matched:
        print('=== 匹配到门店的行 ===')
        print(f'{"门店":<26}{"识别到的数字"}')
        for m in matched:
            ns = ', '.join(f'{x:,.2f}' for x in m['numbers']) or '(无)'
            print(f"  {m['store']:<24} {ns}")
            print(f"      原文: {m['raw'][:88]}")
    if unmatched:
        print(f'\n=== 有数字但未匹配门店的行（{len(unmatched)}）===')
        for u in unmatched[:15]:
            print(f"  {', '.join(f'{x:,.2f}' for x in u['numbers']):<28} | {u['raw'][:70]}")

    # 输出结构化结果
    date = args.date or dt.date.today().isoformat()
    payload = {'date': date, 'source': os.path.basename(args.image),
               'matched': matched, 'unmatched': unmatched}

    if args.outjson:
        io.open(args.outjson, 'w', encoding='utf-8').write(
            json.dumps(payload, ensure_ascii=False, indent=1))
        print(f'\n已保存 → {args.outjson}')

    if args.save:
        fp = os.path.join(BASE, 'data', 'manual_daily.json')
        old = {}
        if os.path.exists(fp):
            try:
                old = json.load(io.open(fp, encoding='utf-8'))
            except Exception:
                old = {}
        old[date] = payload
        os.makedirs(os.path.dirname(fp), exist_ok=True)
        io.open(fp, 'w', encoding='utf-8').write(
            json.dumps(old, ensure_ascii=False, indent=1))
        print(f'\n✅ 已写入 → {fp}（日期 {date}）')

    return 0


if __name__ == '__main__':
    sys.exit(main())
