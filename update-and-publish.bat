@echo off
chcp 65001 >nul
title 济南仪表盘 · 更新并发布

echo ========================================
echo   济南区域 · 一键更新并发布
echo ========================================
echo.
echo   自动执行:
echo    [1] 读取 CSV → 生成 JSON
echo    [2] 刷数据 → 上传 GitHub Pages
echo ========================================
echo.

python deploy.py

echo.
echo ========================================
echo   固定分享网址:
echo   https://dx-bot01.github.io/jn-dash-ff8c76a2/
echo ========================================
echo.
echo   约 1-2 分钟后刷新即可看到最新数据
echo.
pause
