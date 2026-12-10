# -*- coding: utf-8 -*-
"""
单文件版仪表盘生成器（2026-11-17 建）

背景：CloudStudio 平台故障（全 403）+ GitHub Pages 国内访问受限 →
      对外分享需要一个「微信发送、双击即开、零依赖网络」的版本。

做法：
  1. 读 index.html（未改动的线上版）
  2. 把 data/{daily,weekly,monthly}.json 内联成 3 个
     <script type="application/json" id="__inline_xxx">
  3. 把 loadData() 里的 fetch 改成「优先读内联，找不到再 fetch」
     → 线上版 / 单文件版共用同一份 index.html，只有这一处分支差异
  4. 输出 济南销售看板_单文件版_YYYYMMDD.html

关键坑：
  - 🔴 ECharts 原来是 CDN 加载（cdn.jsdelivr.net），国内常被墙 → 图表全空、
    「时段对比」看不出图。单文件版必须把 ECharts 一起内联，才是真·零依赖。
  - JSON 里的 `<` 必须转成 `\\u003c`，否则 `</script>` 会提前闭合标签
    （JSON 规范允许 \\uXXXX，JSON.parse 会还原，不影响数据）
  - file:// 下 crypto.subtle 实测可用（isSecureContext=true），密码门照常工作
"""
import json
import re
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = HERE / 'data'
VENDOR = HERE / 'vendor'

ECHARTS_CDN_TAG = '<script src="https://cdn.jsdelivr.net/npm/echarts@5.5.0/dist/echarts.min.js"></script>'

INLINE_LOAD_OLD = """      try {
        var resp = await fetch('data/'+files[i]+'.json?t='+Date.now());
        if (resp.ok) { allData[keys[i]] = await resp.json(); success = true; }
      } catch(e){}"""

INLINE_LOAD_NEW = """      try {
        var inl = document.getElementById('__inline_'+files[i]);
        if (inl) {
          allData[keys[i]] = JSON.parse(inl.textContent);
          success = true;
        } else {
          var resp = await fetch('data/'+files[i]+'.json?t='+Date.now());
          if (resp.ok) { allData[keys[i]] = await resp.json(); success = true; }
        }
      } catch(e){}"""


def esc_json(obj):
    """序列化并转义 <，防止 </script> 提前闭合"""
    raw = json.dumps(obj, ensure_ascii=False, separators=(',', ':'))
    return raw.replace('<', '\\u003c')


def main():
    index = HERE / 'index.html'
    if not index.exists():
        sys.exit('找不到 index.html: %s' % index)

    html = index.read_text(encoding='utf-8')

    if INLINE_LOAD_OLD not in html:
        if INLINE_LOAD_NEW in html:
            sys.exit('index.html 已改造过（检测到内联分支），请用原始版重新生成')
        sys.exit('未找到 loadData 中的 fetch 代码块，index.html 结构可能已变，需人工核对')

    # 0) 内联 ECharts（关键：CDN 在国内常被墙，不内联图表就是空白）
    ec_path = VENDOR / 'echarts.min.js'
    if not ec_path.exists():
        sys.exit('缺少 %s —— 请先下载：\n'
                 '  mkdir -p vendor && curl -sL '
                 'https://cdn.jsdelivr.net/npm/echarts@5.5.0/dist/echarts.min.js '
                 '-o vendor/echarts.min.js' % ec_path)
    ec_js = ec_path.read_text(encoding='utf-8')
    if '</script' in ec_js:
        # 理论上不该发生（5.5.0 min 实测为 0 处），若发生则转义
        ec_js = ec_js.replace('</script', '<\\/script')
    ec_block = '<script>/* ECharts 5.5.0 内联，脱离 CDN */\n' + ec_js + '\n</script>'
    if ECHARTS_CDN_TAG in html:
        html = html.replace(ECHARTS_CDN_TAG, ec_block, 1)
    elif '<script src="vendor/echarts.min.js"></script>' in html:
        html = html.replace('<script src="vendor/echarts.min.js"></script>', ec_block, 1)
    else:
        sys.exit('未找到 ECharts 引用（既不是 CDN 也不是 vendor 路径），请检查 index.html')

    # 1) 注入内联数据（放在 </body> 之前，确保 loadData 调用时已存在）
    blocks = []
    for name in ('daily', 'weekly', 'monthly'):
        fp = DATA / f'{name}.json'
        if not fp.exists():
            sys.exit('缺少数据文件: %s（请先跑 convert.py）' % fp)
        obj = json.loads(fp.read_text(encoding='utf-8'))
        blocks.append(
            '<script type="application/json" id="__inline_%s">%s</script>' % (name, esc_json(obj))
        )

    payload = '\n<!-- ===== 内联数据（单文件版专用，线上版无此段）===== -->\n' + '\n'.join(blocks) + '\n'

    # ⚠️ 必须用 rfind —— index.html 第 ~2888 行有一段 JS 字符串里也含 '</body></html>'，
    #    用 replace(...,1) 会把数据插进 JS 字符串中间，直接破坏整个脚本（踩过）
    close = html.rfind('</body>')
    if close < 0:
        sys.exit('index.html 里找不到 </body>')
    html = html[:close] + payload + html[close:]

    # 2) loadData 优先读内联
    html = html.replace(INLINE_LOAD_OLD, INLINE_LOAD_NEW, 1)

    # 3) 页脚/标题加个「单文件版」标记，避免和线上版混淆
    stamp = datetime.now().strftime('%Y-%m-%d %H:%M')
    html = html.replace(
        '<title>济南区域 · 销售数据监督仪表盘</title>',
        '<title>济南区域 · 销售数据监督仪表盘（单文件版）</title>', 1)

    out = ROOT / ('济南销售看板_单文件版_%s.html' % datetime.now().strftime('%Y%m%d'))
    out.write_text(html, encoding='utf-8')

    size = out.stat().st_size
    print('✅ 已生成: %s' % out)
    print('   体积 %.2f MB（内联 3 份 JSON）' % (size / 1048576))
    print('   打包时间 %s' % stamp)
    for name in ('daily', 'weekly', 'monthly'):
        obj = json.loads((DATA / f'{name}.json').read_text(encoding='utf-8'))
        print('   %-8s date=%s  total=%s' % (name, obj.get('date'), obj.get('total_sales')))
    print('')
    pos = html.find('id="__inline_daily"')
    close = html.rfind('</body>')
    ok_pos = 0 < pos < close
    ec_ok = ('cdn.jsdelivr.net/npm/echarts' not in html) and ('echarts' in html)
    print('   自检：内联块数=%d  loadData分支=%s  残留@@=%d  位置合法=%s  ECharts内联=%s'
          % (html.count('id="__inline_'),
             '已改造' if INLINE_LOAD_NEW in html else '未改造',
             html.count('@@'), '✅' if ok_pos else '❌',
             '✅' if ec_ok else '❌ 仍依赖 CDN'))
    if not ec_ok:
        sys.exit('❌ ECharts 未成功内联')
    if not ok_pos:
        sys.exit('❌ 内联块位置异常（可能插进了 JS 字符串），请检查')


if __name__ == '__main__':
    main()
