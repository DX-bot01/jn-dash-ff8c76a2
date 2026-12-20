# -*- coding: utf-8 -*-
"""
云端（GitHub Actions）截图：看板 HTML → 固定尺寸图片
- 输出 docs/intraday/latest.jpg（1200 宽，页高实测约 5400，固定 1200x5800 保证像素稳定）
- 本地用 Edge 无头（intraday_shot.py），云端用 playwright chromium
"""
import os

W, H = 1200, 5800


def shot(html_path, out_path):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(args=['--no-sandbox'])
        pg = b.new_page(viewport={'width': W, 'height': 900})
        pg.goto('file://' + os.path.abspath(html_path), wait_until='networkidle')
        pg.wait_for_timeout(1500)
        # 固定窗口尺寸截图（像素稳定；非 full_page，底部留白固定）
        pg.screenshot(path=out_path, clip={'x': 0, 'y': 0, 'width': W, 'height': H},
                      type='jpeg', quality=80)
        b.close()
    print('截图输出：', out_path)


if __name__ == '__main__':
    import sys
    html = sys.argv[1] if len(sys.argv) > 1 else 'docs/intraday/门店实时跟进_最新.html'
    out = sys.argv[2] if len(sys.argv) > 2 else 'docs/intraday/latest.jpg'
    shot(html, out)
