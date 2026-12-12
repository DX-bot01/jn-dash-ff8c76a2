# -*- coding: utf-8 -*-
"""云端增量导出（GitHub Actions 专用）

设计目标：绕开「按天循环拉明细 → 3个月超时」的坑。
策略：
  - 目标月份 = 上上月 / 上月 / 当月
  - 用 GitHub Actions cache 持久化 _runtime/data，历史月只补一次
  - 每次 run：① 历史月整月缺失 → 最多补 1 个；② 当月缺任意日期 → 整月重导（覆盖写，单日增量会丢历史日期）
  - 支持环境变量 FULL_START / FULL_END 强制拉指定区间（手动预热用）

用法：
  python cloud_export.py                 # 增量：当月补缺 + 最多补1个历史月
  FULL_START=2026-11-01 FULL_END=2026-11-30 python cloud_export.py
"""
import os, sys, glob, subprocess, datetime, calendar

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get('ZKN_DATA_DIR') or os.path.join(HERE, '_runtime', 'data')
PY = sys.executable

KINDS = ['客单分析报表', '商品时段销售分析', '充值销售汇总',
         '商品销售分析', '类别销售分析', '三级类别毛利分析']


def bj_today():
    return (datetime.datetime.utcnow() + datetime.timedelta(hours=8)).date()


def month_start(d):
    return d.replace(day=1)


def prev_month_start(d):
    return month_start(month_start(d) - datetime.timedelta(days=1))


def month_end(d):
    ld = calendar.monthrange(d.year, d.month)[1]
    return d.replace(day=ld)


def ym_prefix(d):
    return '%04d-%02d' % (d.year, d.month)


def month_complete(d):
    """该月 6 张表是否都在（历史月判断完整性）"""
    p = ym_prefix(d)
    return all(os.path.exists(os.path.join(DATA, '%s_%s.csv' % (p, k))) for k in KINDS)


def exported_dates():
    """从客单表读已覆盖的日期集合（兼容 2026/12/1 与 2026-12-01，首行可能是大标题）"""
    out = set()
    for f in glob.glob(os.path.join(DATA, '*客单分析报表.csv')):
        try:
            raw = open(f, 'rb').read()
            for enc in ('utf-8-sig', 'gbk', 'gb18030'):
                try:
                    txt = raw.decode(enc); break
                except Exception:
                    continue
            else:
                txt = raw.decode('utf-8', 'ignore')
            import csv, io
            for r in csv.reader(io.StringIO(txt)):
                if not r: continue
                ds = (r[0] or '').strip().replace('/', '-')
                if len(ds) < 8 or not ds[:4].isdigit():
                    continue
                try:
                    parts = ds.split('-')
                    out.add(datetime.date(int(parts[0]), int(parts[1]), int(parts[2])))
                except Exception:
                    pass
        except Exception:
            pass
    return out


def max_exported_date():
    xs = exported_dates()
    return max(xs) if xs else None


def export_span(start, end, label=''):
    if start > end:
        print('  跳过空区间 %s ~ %s' % (start, end)); return True
    print('>>> 导出 %s%s ~ %s' % (label, start, end), flush=True)
    r = subprocess.run([PY, 'erp_export.py', '--start', start.isoformat(),
                        '--end', end.isoformat()], cwd=HERE)
    if r.returncode != 0:
        print('!! 导出失败 %s ~ %s' % (start, end)); return False
    return True


def main():
    os.makedirs(DATA, exist_ok=True)
    import time
    t0 = time.time()
    today = bj_today()
    yesterday = today - datetime.timedelta(days=1)
    cur = month_start(today)
    p1 = prev_month_start(today)
    p2 = prev_month_start(p1)

    # 手动强制区间
    fs, fe = os.environ.get('FULL_START'), os.environ.get('FULL_END')
    if fs and fe:
        ok = export_span(datetime.date.fromisoformat(fs), datetime.date.fromisoformat(fe), '[强制]')
        sys.exit(0 if ok else 1)

    # 时间预算：整月约 13 分钟/个；总预算 45 分钟，留足后续链路+发布
    BUDGET_SEC = int(os.environ.get('EXPORT_BUDGET_SEC', '2700'))

    # ① 历史月（上上月、上月）：缓存未命中时逐个补齐，受时间预算约束
    for m in (p2, p1):
        if month_complete(m):
            print('  %s 已完整（缓存命中），跳过' % ym_prefix(m)); continue
        if time.time() - t0 > BUDGET_SEC:
            print('  ⏳ 已达导出时间预算，剩余历史月留待下次运行补齐'); break
        end = min(month_end(m), yesterday)
        if not export_span(m, end, '[补历史 %s]' % ym_prefix(m)):
            sys.exit(1)

    # ② 当月：erp_export.py 是「覆盖写」当月文件，单日增量会把 1 号起的旧日期冲掉，
    #    所以只要发现缺日期，就整月重导 cur ~ 昨天，保证当月文件始终完整。
    #    口径固定「截至昨天」：ERP 次日日结，看板只发布昨日及以前数据。
    cur_end = yesterday
    if cur_end < cur:
        print('  当月暂无完整日期可补'); return
    # ERP 客单日结时间略有漂移：导完如果昨日还没出数，白天时段等一会儿再导一次。
    WAIT = int(os.environ.get('EXPORT_RETRY_WAIT', '480'))
    for attempt in range(2):
        have = exported_dates()
        need = [cur + datetime.timedelta(days=i) for i in range((cur_end - cur).days + 1)]
        missing = [x for x in need if x not in have]
        if not missing:
            print('  当月已完整覆盖 %s ~ %s（%d 天），无需导出' % (cur, cur_end, len(need)))
            return
        print('  当月缺失 %d 天（%s），整月重导 %s ~ %s'
              % (len(missing), ','.join(x.isoformat() for x in missing[:6]), cur, cur_end))
        if not export_span(cur, cur_end, '[当月整月]'):
            sys.exit(1)
        if cur_end in exported_dates():
            print('  昨日 %s 已导出，本次导出完成' % cur_end)
            return
        bj_hour = (datetime.datetime.utcnow() + datetime.timedelta(hours=8)).hour
        remain = BUDGET_SEC - (time.time() - t0)
        if attempt == 0 and 8 <= bj_hour <= 20 and remain > WAIT + 900:
            print('  ERP 客单尚未日结到 %s，等待 %ds 后重试一次（剩余预算 %ds）'
                  % (cur_end, WAIT, int(remain)), flush=True)
            time.sleep(WAIT)
            continue
        print('  昨日 %s 客单仍未日结；先发布已有数据，交给后续时段补跑' % cur_end)
        return


if __name__ == '__main__':
    main()
