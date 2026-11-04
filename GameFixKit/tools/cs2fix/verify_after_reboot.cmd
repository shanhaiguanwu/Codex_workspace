@echo off
rem 重启后双击：验证 Hyper-V 已关 + AVX-512 恢复 + 提示启动 CS2
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0verify_after_reboot.ps1"
pause
