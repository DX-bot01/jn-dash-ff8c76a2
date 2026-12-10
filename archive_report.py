# -*- coding: utf-8 -*-
"""
经营分析报告 · 留痕归档工具
用法：
    python archive_report.py <源文件> --cat 周报 --period 2026-W38 [--title "济南第38周经营周报"]
    python archive_report.py --index-only          # 只重建索引页
    python archive_report.py --list                # 列出已归档报告

归档根目录: D:/zkn/济南/报告归档/
    ├── index.html            ← 归档索引（时间线，可点开）
    ├── 周报/   2026-W38_济南经营周报.html
    ├── 月报/   2026-09_月度收官完成度报告.html
    ├── 绩效/   2026-09_绩效完成度核算.xlsx
    └── 专项/   2026-09_三任务完成度预测.html
"""
import os, io, sys, re, shutil, argparse, datetime as dt, json

ROOT = r'D:/zkn/济南/报告归档'
CATS = ['周报', '月报', '绩效', '专项']
CAT_ICON = {'周报': '📊', '月报': '📈', '绩效': '🎯', '专项': '🔍'}
CAT_DESC = {
    '周报': '每周一~周六 / 周度双口径对比、品类、单品、时段、增长率排名',
    '月报': '月度收官：三任务完成度、分区与门店排名、月末冲刺回顾',
    '绩效': '绩效制定（总/分区/门店/各负责人）与绩效完成度核算',
    '专项': '专题分析：冲刺方案、任务预测、竞品/品类专题等',
}


def ensure_dirs():
    os.makedirs(ROOT, exist_ok=True)
    for c in CATS:
        os.makedirs(os.path.join(ROOT, c), exist_ok=True)


def parse_name(fn):
    """从归档文件名解析 (period, title)"""
    base = os.path.splitext(fn)[0]
    m = re.match(r'^(\d{4}-W\d{2}|\d{4}-\d{2}(?:-\d{2})?)_(.+)$', base)
    if m:
        return m.group(1), m.group(2)
    return '', base


def collect():
    """扫描归档目录，返回 [{cat, period, title, file, size, mtime}]"""
    out = []
    for c in CATS:
        d = os.path.join(ROOT, c)
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if fn.startswith('.') or fn.startswith('~$'):
                continue
            fp = os.path.join(d, fn)
            if not os.path.isfile(fp):
                continue
            period, title = parse_name(fn)
            out.append({'cat': c, 'period': period, 'title': title, 'file': fn,
                        'size': os.path.getsize(fp), 'mtime': os.path.getmtime(fp),
                        'ext': os.path.splitext(fn)[1].lower()})
    # 周报按周序倒序，其余按 period 倒序
    def key(x):
        p = x['period'] or ''
        return (p, x['mtime'])
    out.sort(key=key, reverse=True)
    return out


def build_index():
    items = collect()
    ensure_dirs()
    today = dt.date.today().isoformat()

    # 统计
    n_by = {c: 0 for c in CATS}
    for it in items:
        n_by[it['cat']] = n_by.get(it['cat'], 0) + 1

    # 目录导航
    nav = ''
    for c in CATS:
        if n_by.get(c):
            nav += f'<a class="nav-btn" href="#cat-{c}">{CAT_ICON[c]} {c}<span class="nb">{n_by[c]}</span></a>'

    cards = ''
    for c in CATS:
        rows = [x for x in items if x['cat'] == c]
        if not rows:
            continue
        body = ''
        for it in rows:
            rel = f"{c}/{it['file']}"
            sz = f"{it['size']/1024:.0f} KB" if it['size'] < 1024*1024 else f"{it['size']/1024/1024:.1f} MB"
            mt = dt.datetime.fromtimestamp(it['mtime']).strftime('%Y-%m-%d')
            icon = '📄' if it['ext'] in ('.html', '.htm') else ('📗' if it['ext'] == '.xlsx' else '📎')
            body += (f'<li class="it"><a href="{rel}" target="_blank" rel="noopener">'
                     f'<span class="ic">{icon}</span>'
                     f'<span class="ttl">{it["title"]}</span>'
                     f'<span class="per">{it["period"] or "—"}</span>'
                     f'<span class="meta">{sz} · {mt}</span></a></li>')
        cards += f'''<section class="cat" id="cat-{c}">
  <h2>{CAT_ICON[c]} {c}<span class="cnt">{len(rows)} 份</span></h2>
  <p class="desc">{CAT_DESC[c]}</p>
  <ul class="list">{body}</ul>
</section>'''

    total = len(items)
    html = f'''<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>济南区域 · 经营分析报告归档</title>
<style>
*{{box-sizing:border-box}}
body{{margin:0;font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;
 background:#05080f;color:#dbe4f0;line-height:1.6;-webkit-font-smoothing:antialiased}}
body::before{{content:'';position:fixed;inset:0;pointer-events:none;z-index:0;
 background:
  radial-gradient(900px 480px at 12% -8%, rgba(34,211,238,.10), transparent 62%),
  radial-gradient(760px 430px at 88% -4%, rgba(167,139,250,.09), transparent 60%),
  radial-gradient(700px 400px at 50% 108%, rgba(96,165,250,.07), transparent 62%);}}
.grid-bg{{position:fixed;inset:0;z-index:0;pointer-events:none;opacity:.055;
 background-image:linear-gradient(rgba(148,163,184,.5) 1px,transparent 1px),
  linear-gradient(90deg,rgba(148,163,184,.5) 1px,transparent 1px);
 background-size:56px 56px;
 -webkit-mask-image:radial-gradient(circle at 50% 22%, #000 0%, transparent 76%);
 mask-image:radial-gradient(circle at 50% 22%, #000 0%, transparent 76%);}}
.wrap{{position:relative;z-index:1;max-width:1020px;margin:0 auto;padding:38px 22px 70px}}
.hd{{margin-bottom:26px}}
.hd h1{{margin:0 0 8px;font-size:27px;font-weight:800;letter-spacing:.4px;
 background:linear-gradient(96deg,#22d3ee,#60a5fa 46%,#a78bfa);
 -webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent}}
.hd .sub{{font-size:13.5px;color:#93a6bf}}
.hd .stat{{margin-top:16px;display:flex;gap:26px;flex-wrap:wrap;font-size:12.5px;color:#7c8aa3}}
.hd .stat b{{color:#22d3ee;font-weight:800;font-size:15px}}
.nav{{display:flex;gap:9px;flex-wrap:wrap;margin:20px 0 30px}}
.nav-btn{{display:inline-flex;align-items:center;gap:7px;font-size:12.5px;padding:7px 14px;
 border-radius:11px;border:1px solid rgba(148,163,184,.22);background:rgba(255,255,255,.05);
 color:#dbe4f0;text-decoration:none;transition:all .2s;backdrop-filter:blur(14px)}}
.nav-btn:hover{{border-color:#22d3ee;color:#22d3ee;transform:translateY(-2px);
 box-shadow:0 8px 22px -12px rgba(34,211,238,.7)}}
.nav-btn .nb{{font-size:11px;padding:1px 7px;border-radius:20px;background:rgba(34,211,238,.16);color:#67e8f9;font-weight:700}}
.cat{{margin-bottom:32px;background:rgba(255,255,255,.05);border:1px solid rgba(148,163,184,.16);
 border-radius:16px;padding:20px 22px;backdrop-filter:blur(16px) saturate(160%);
 box-shadow:0 10px 30px -22px rgba(0,0,0,.9)}}
.cat h2{{margin:0 0 4px;font-size:16.5px;font-weight:800;color:#e8f1fb;
 display:flex;align-items:center;gap:9px}}
.cat h2 .cnt{{font-size:11px;font-weight:700;padding:2px 9px;border-radius:20px;
 background:rgba(34,211,238,.14);color:#67e8f9}}
.desc{{margin:0 0 14px;font-size:12px;color:#7c8aa3}}
.list{{list-style:none;margin:0;padding:0}}
.it a{{display:grid;grid-template-columns:24px 1fr 88px 130px;gap:12px;align-items:center;
 padding:11px 12px;border-radius:10px;text-decoration:none;color:#dbe4f0;
 border:1px solid transparent;transition:all .18s}}
.it a:hover{{background:rgba(34,211,238,.10);border-color:rgba(34,211,238,.35);transform:translateX(3px)}}
.ic{{font-size:15px}}
.ttl{{font-size:13.5px;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
.per{{font-size:11.5px;color:#67e8f9;font-variant-numeric:tabular-nums;font-weight:700}}
.meta{{font-size:11px;color:#7c8aa3;text-align:right;font-variant-numeric:tabular-nums}}
.empty{{padding:22px;text-align:center;color:#7c8aa3;font-size:13px}}
.ft{{margin-top:44px;text-align:center;font-size:11.5px;color:#5c6b82}}
@media(max-width:640px){{.it a{{grid-template-columns:22px 1fr;gap:8px}}
 .per,.meta{{grid-column:2;text-align:left}}}}
</style></head><body>
<div class="grid-bg"></div>
<div class="wrap">
  <div class="hd">
    <h1>济南区域 · 经营分析报告归档</h1>
    <div class="sub">周报 / 月报 / 绩效 / 专项 —— 全部留痕，可随时回溯</div>
    <div class="stat">
      <span>已归档 <b>{total}</b> 份</span>
      <span>周报 <b>{n_by.get("周报",0)}</b></span>
      <span>月报 <b>{n_by.get("月报",0)}</b></span>
      <span>绩效 <b>{n_by.get("绩效",0)}</b></span>
      <span>专项 <b>{n_by.get("专项",0)}</b></span>
      <span>更新 <b>{today}</b></span>
    </div>
  </div>
  <div class="nav">{nav}</div>
  {cards if cards else '<div class="empty">暂无归档报告</div>'}
  <div class="ft">归档根目录：D:/zkn/济南/报告归档　·　济南区域运营部</div>
</div></body></html>'''

    fp = os.path.join(ROOT, 'index.html')
    io.open(fp, 'w', encoding='utf-8').write(html)
    return fp, total


def archive(src, cat, period, title=None):
    ensure_dirs()
    if not os.path.exists(src):
        print(f'❌ 源文件不存在: {src}')
        return None
    base = os.path.basename(src)
    ext = os.path.splitext(base)[1]
    if not title:
        _, t = parse_name(base)
        title = t
    name = f'{period}_{title}{ext}'
    dst = os.path.join(ROOT, cat, name)
    shutil.copy2(src, dst)
    print(f'✅ 已归档 → {dst}')
    return dst


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('src', nargs='?')
    ap.add_argument('--cat', choices=CATS)
    ap.add_argument('--period')
    ap.add_argument('--title')
    ap.add_argument('--index-only', action='store_true')
    ap.add_argument('--list', action='store_true')
    a = ap.parse_args()

    if a.list:
        items = collect()
        print(f'=== 已归档 {len(items)} 份 ===')
        for it in items:
            print(f"  [{it['cat']}] {it['period']:<10} {it['title']}")
        return 0

    if a.src:
        if not a.cat or not a.period:
            print('❌ 需同时指定 --cat 与 --period')
            return 1
        archive(a.src, a.cat, a.period, a.title)

    fp, n = build_index()
    print(f'✅ 索引页已更新 → {fp}（共 {n} 份）')
    return 0


if __name__ == '__main__':
    sys.exit(main())
