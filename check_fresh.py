# -*- coding: utf-8 -*-
"""数据新鲜度自检：docs/data/daily.json 的数据日期必须 >= 昨天（北京时间）。
不达标时退出码 1，让 workflow 标红并发邮件告警，避免"看起来跑了其实没数据"。
"""
import json
import os
import sys
import datetime


def main():
    p = os.path.join('docs', 'data', 'daily.json')
    if not os.path.exists(p):
        print('::error::daily.json 不存在: %s' % p)
        return 1
    try:
        d = json.load(open(p, encoding='utf-8'))
    except Exception as e:
        print('::error::daily.json 解析失败: %s' % e)
        return 1
    raw = (d.get('date') or '').strip()
    try:
        actual = datetime.date.fromisoformat(raw[:10])
    except Exception:
        print('::error::无法解析数据日期: %r' % raw)
        return 1
    bj = (datetime.datetime.utcnow() + datetime.timedelta(hours=8)).date()
    expect = bj - datetime.timedelta(days=1)
    print('数据日期 %s / 应 >= %s（北京今天 %s）' % (actual, expect, bj))
    if actual < expect:
        lag = (expect - actual).days
        print('::error::数据落后 %d 天，导出或转换环节可能失败' % lag)
        return 1
    print('OK 数据新鲜度通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())
