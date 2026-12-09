# -*- coding: utf-8 -*-
"""济南看板 · 每日自动更新（导出 ERP → 跑数据链路 → 发布）

顺序（与手工 9 步一致，只把"手工导出 CSV"换成 erp_export.py）：
  1 erp_export.py   从 ERP 拉 6 张报表 → D:/zkn/济南/数据/YYYY-MM_*.csv（月初~昨天）
  2 check_data.py   五表体检（日期覆盖 / 口径一致性）
  3 convert.py      转换 → data/*.json
  4 sku_season_tools/agg.py  单品季节聚合
  5 build_followup.py       任务跟进台
  6 build_hidden.py         内部隐藏版
  7 deploy.py       发布到 GitHub Pages

用法：
  python auto_update.py                # 全流程（含发布）
  python auto_update.py --no-deploy    # 只更新数据，不发布
  python auto_update.py --skip-export  # 跳过导出（数据已手工放好）
"""
import os, sys, subprocess, datetime, argparse, glob

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
# 云端(GitHub Actions)通过环境变量覆盖数据/日志根目录；本地不设则保持原路径
LOG_DIR  = os.environ.get('ZKN_LOG_DIR')  or r'D:/zkn/济南/日志'
DATA_DIR = os.environ.get('ZKN_DATA_DIR') or r'D:/zkn/济南/数据'


def log(lines, text):
    ts = datetime.datetime.now().strftime('%H:%M:%S')
    line = '[%s] %s' % (ts, text)
    print(line)
    lines.append(line)


def run(lines, name, args, timeout=1800):
    log(lines, '▶ %s' % name)
    t0 = datetime.datetime.now()
    p = subprocess.run([PY] + args, cwd=HERE, capture_output=True, text=True,
                       encoding='utf-8', errors='replace', timeout=timeout)
    tail = [l for l in (p.stdout or '').strip().splitlines() if l.strip()][-6:]
    for l in tail:
        log(lines, '   ' + l.strip())
    if p.returncode != 0:
        for l in (p.stderr or '').strip().splitlines()[-8:]:
            log(lines, '   ! ' + l.strip())
        raise RuntimeError('%s 失败（exit %d）' % (name, p.returncode))
    log(lines, '✔ %s 完成 %.1fs' % (name, (datetime.datetime.now() - t0).total_seconds()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-deploy', action='store_true')
    ap.add_argument('--skip-export', action='store_true')
    ap.add_argument('--start'), ap.add_argument('--end')
    a = ap.parse_args()

    os.makedirs(LOG_DIR, exist_ok=True)
    lines = []
    log(lines, '===== 自动更新开始 =====')

    # 数据新鲜度预检：CSV 必须存在且最大日期 ≥ 昨天（ERP 销售 T+1）
    yday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    try:
        if not a.skip_export:
            args = ['erp_export.py']
            if a.start:
                args += ['--start', a.start]
            if a.end:
                args += ['--end', a.end]
            run(lines, 'ERP 导出', args, timeout=3600)

        run(lines, '数据体检', ['check_data.py'], timeout=900)
        run(lines, '转换', ['convert.py'], timeout=1800)
        run(lines, '单品聚合', ['sku_season_tools/agg.py'], timeout=1800)
        run(lines, '跟进台', ['build_followup.py'], timeout=1800)
        run(lines, '内部版', ['build_hidden.py'], timeout=1800)

        if a.no_deploy:
            log(lines, '（--no-deploy：跳过发布）')
        else:
            run(lines, '发布', ['deploy.py'], timeout=1800)

        log(lines, '===== 全部成功 =====')
        rc = 0
    except Exception as e:
        log(lines, '✖ 中断：%s' % str(e)[:400])
        log(lines, '===== 失败 =====')
        rc = 1

    path = os.path.join(LOG_DIR, 'auto_%s.log' % datetime.date.today().isoformat())
    with open(path, 'a', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n\n')
    print('日志 →', path)
    return rc


if __name__ == '__main__':
    sys.exit(main())
