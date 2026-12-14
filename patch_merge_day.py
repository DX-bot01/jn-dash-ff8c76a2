# -*- coding: utf-8 -*-
"""把 _pXXX 临时目录里「单日」的三张明细聚合表，合并进正式月表（替换该日、按日期排序）。

用法：
  python patch_merge_day.py --day 2026/12/5 --src D:/zkn/济南/数据/_p1205
"""
import os, sys, csv, io, argparse

DATA = r'D:/zkn/济南/数据'
FILES = ['商品销售分析', '类别销售分析', '三级类别毛利分析']

def read_rows(p):
    raw = open(p, 'rb').read()
    for enc in ('gbk', 'utf-8-sig', 'gb18030'):
        try:
            txt = raw.decode(enc)
            break
        except Exception:
            continue
    else:
        txt = raw.decode('utf-8', 'ignore')
    return list(csv.reader(io.StringIO(txt)))


def dk(s):
    """'2026/12/5' → (2026,12,5) 用于排序"""
    try:
        a = s.replace('-', '/').split('/')
        return (int(a[0]), int(a[1]), int(a[2]))
    except Exception:
        return (0, 0, 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--day', required=True, help='如 2026/12/5')
    ap.add_argument('--src', required=True)
    ap.add_argument('--data', default=DATA, help='正式表目录（云端指向 _runtime/data）')
    a = ap.parse_args()
    data_dir = a.data
    ym = a.day.split('/')[0] + '-' + a.day.split('/')[1].zfill(2)

    for name in FILES:
        dst = os.path.join(data_dir, '%s_%s.csv' % (ym, name))
        src = os.path.join(a.src, '%s_%s.csv' % (ym, name))
        if not os.path.exists(src):
            print('! 缺源文件 %s' % src); return 1
        dro = read_rows(dst); sro = read_rows(src)
        hdr = dro[0]
        assert hdr == sro[0], '表头不一致 %s' % name
        keep = [r for r in dro[1:] if r and r[0].strip() != a.day]
        add = [r for r in sro[1:] if r and r[0].strip() == a.day]
        merged = sorted(keep + add, key=lambda r: dk(r[0]))
        tmp = dst + '.tmp'
        with open(tmp, 'w', newline='', encoding='gbk', errors='replace') as f:
            w = csv.writer(f, lineterminator='\r\n')
            w.writerow(hdr)
            w.writerows(merged)
        os.replace(tmp, dst)
        print('  %s: 原 %d 行 → 保留 %d + 补 %d = %d 行' % (name, len(dro) - 1, len(keep), len(add), len(merged)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
