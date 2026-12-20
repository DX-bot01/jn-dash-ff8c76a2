# -*- coding: utf-8 -*-
"""
实时跟进看板 → 固定尺寸 PNG（手机端查看用）
- 固定 1200x5800 像素（页面 1200 宽下实测高约 5400，留余量；每天尺寸完全一致）
- 依赖系统自带 Edge 无头模式，无需安装浏览器自动化库
- 输出：D:/zkn/济南/实时跟进/门店实时跟进_最新.png + 按日期副本
"""
import os, shutil, subprocess, sys, tempfile, datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
OUT_DIR = os.environ.get('ZKN_INTRA_DIR') or r'D:/zkn/济南/实时跟进'
W, H = 1200, 5800


def shot(html_path=None, out_png=None):
    today = datetime.date.today().isoformat()
    html_path = html_path or os.path.join(OUT_DIR, '门店实时跟进_最新.html')
    out_png = out_png or os.path.join(OUT_DIR, '门店实时跟进_最新.png')
    if not os.path.exists(html_path):
        print('HTML 不存在：', html_path); return False
    # Edge 对含中文路径的 --screenshot 输出不稳，先落 ASCII 临时目录再搬
    tmp_dir = tempfile.mkdtemp(prefix='intra_shot_')
    tmp_png = os.path.join(tmp_dir, 'shot.png')
    url = 'file:///' + html_path.replace('\\', '/')
    cmd = [EDGE, '--headless=new', '--disable-gpu', '--hide-scrollbars',
           '--window-size=%d,%d' % (W, H), '--screenshot=' + tmp_png,
           '--virtual-time-budget=8000', url]
    subprocess.run(cmd, capture_output=True, timeout=120)
    if not os.path.exists(tmp_png):
        print('截图失败：', subprocess.list2cmdline(cmd)); return False
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    shutil.copyfile(tmp_png, out_png)
    dated = os.path.join(OUT_DIR, '门店实时跟进_%s.png' % today)
    shutil.copyfile(tmp_png, dated)
    shutil.rmtree(tmp_dir, ignore_errors=True)
    print('PNG 输出：', out_png, '尺寸 %dx%d' % (W, H))
    return True


if __name__ == '__main__':
    ok = shot()
    sys.exit(0 if ok else 1)
