@echo off
chcp 65001 >nul
rem 济南看板 · 手动触发一次「导出 + 更新 + 发布」
cd /d "%~dp0"
"C:/Users/L/.workbuddy/binaries/python/versions/3.13.12/python.exe" auto_update.py %*
pause
