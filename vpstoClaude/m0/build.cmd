@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist build mkdir build
cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT /utf-8 /Fo:build\ /Fe:build\m0-lock.exe lock.cpp control.cpp
if errorlevel 1 goto finish
set "m0_framework=%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319"
"%m0_framework%\csc.exe" /nologo /warnaserror /platform:x64 /target:winexe /out:build\m0-status.exe /reference:"%m0_framework%\WPF\PresentationCore.dll" /reference:"%m0_framework%\WPF\PresentationFramework.dll" /reference:"%m0_framework%\WPF\WindowsBase.dll" /reference:System.Xaml.dll StatusWindow.cs
:finish
set "m0_build_result=%errorlevel%"
popd
exit /b %m0_build_result%
