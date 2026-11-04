@echo off
rem GameFixKit 图形界面启动器（双击运行）
cd /d "%~dp0"
python -m gamefixkit gui
if errorlevel 1 pause
