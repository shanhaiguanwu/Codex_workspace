@echo off
setlocal
pushd "%~dp0" || exit /b 1
call ..\m0\build.cmd
if errorlevel 1 goto finish
if not exist build mkdir build
set "vps_framework=%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319"
set "vps_refs=/reference:System.Runtime.Serialization.dll /reference:System.Security.dll /reference:System.ServiceProcess.dll"
"%vps_framework%\csc.exe" /nologo /warnaserror /platform:x64 /target:exe /out:build\vps-service.exe %vps_refs% /main:VpsClient.ControlService Core.cs Backend.cs Service.cs
if errorlevel 1 goto finish
"%vps_framework%\csc.exe" /nologo /warnaserror /platform:x64 /target:winexe /out:build\vpstoClaude.exe %vps_refs% /reference:"%vps_framework%\WPF\PresentationCore.dll" /reference:"%vps_framework%\WPF\PresentationFramework.dll" /reference:"%vps_framework%\WPF\WindowsBase.dll" /reference:"%vps_framework%\WPF\UIAutomationTypes.dll" /reference:System.Xaml.dll /main:VpsClient.Desktop Core.cs Backend.cs Service.cs Desktop.cs Configuration.cs ConfigurationWindow.cs
if errorlevel 1 goto finish
copy /Y ..\m0\build\m0-lock.exe build\m0-lock.exe > nul
if errorlevel 1 goto finish
copy /Y ..\MyIP\public\claude-probe.mjs build\claude-probe.mjs > nul
if errorlevel 1 goto finish
copy /Y adapter.ps1 build\adapter.ps1 > nul
:finish
set "vps_result=%errorlevel%"
popd
exit /b %vps_result%
