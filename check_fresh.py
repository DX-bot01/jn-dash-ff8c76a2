# -*- coding: utf-8 -*-
"""数据新鲜度自检（口径：截至昨日）

判定规则：
  - daily.json 日期 = 昨日            → 通过
  - 落后 1 天 且 北京现在 < 18:00     → 警告（ERP 客单可能尚未日结，后续时段会补跑）
  - 落后 1 天 且 北京现在 >= 18:00    → 失败（当天 4 个时段都没补上，需人工介入）
  - 落后 >= 2 天                      → 失败
  - monthly.json 日期与 daily 不一致  → 警告（聚合环节异常，但日数据可信）
"""
import json
import os
import re
import sys
import datetime

DATA_DIR = os.path.join('docs', 'data')


def load(name):
    p = os.path.join(DATA_DIR, name)
    if not os.path.exists(p):
        return None, '文件不存在: %s' % p
    try:
        return json.load(open(p, encoding='utf-8')), None
    except Exception as e:
        return None, '解析失败: %s' % e


def dstr(v):
    return (v or '').strip()[:10]


def main():
    bj_now = datetime.datetime.utcnow() + datetime.timedelta(hours=8)
    bj = bj_now.date()
    expect = bj - datetime.timedelta(days=1)
    tag = '（北京 %s）' % bj_now.strftime('%m-%d %H:%M')

    d, err = load('daily.json')
    if err:
        print('::error::daily.json %s' % err)
        return 1

    raw = dstr(d.get('date'))
    try:
        actual = datetime.date.fromisoformat(raw)
    except Exception:
        print('::error::无法解析 daily.json 的 date: %r' % raw)
        return 1

    lag = (expect - actual).days
    print('日数据 %s / 应到 %s%s / 落后 %d 天 / 销售额 %s'
          % (actual, expect, tag, lag, d.get('total_sales')))

    m, merr = load('monthly.json')
    if merr:
        print('::warning::monthly.json %s' % merr)
    elif m:
        mtxt = (m.get('date') or '').strip()          # 形如 "2026年12月 (1-11日)"
        if mtxt[:10] != raw:
            mm = re.search(r'(\d+)\s*日\s*\)?\s*$', mtxt)
            if not mm or int(mm.group(1)) != actual.day:
                print('::warning::monthly.json 截止日与 daily.json 不一致：%s vs %s' % (mtxt, raw))

    if lag <= 0:
        print('OK 数据新鲜度通过（已到 %s）' % actual)
        return 0

    if lag == 1 and bj_now.hour < 18:
        print('::warning::数据落后 1 天（%s 尚未入库，ERP 客单可能未日结），交由后续时段补跑' % expect)
        return 0

    print('::error::数据落后 %d 天（应到 %s，实际停在 %s），导出或转换环节失败' % (lag, expect, actual))
    return 1


if __name__ == '__main__':
    sys.exit(main())
