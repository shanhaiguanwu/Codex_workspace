@echo off
rem 双击并以管理员身份运行：恢复 Hyper-V（回滚 CS2 修复）
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "Start-Process powershell.exe -Verb RunAs -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File','%~dp0restore_hypervisor.ps1'"
