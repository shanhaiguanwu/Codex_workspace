@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist build mkdir build
"%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /warnaserror /platform:x64 /target:exe /reference:System.Runtime.Serialization.dll /reference:System.Security.dll /reference:System.ServiceProcess.dll /out:build\vps-tests.exe /main:VpsClient.Tests Core.cs Backend.cs Service.cs Tests.cs Configuration.cs
if errorlevel 1 goto finish
build\vps-tests.exe
:finish
set "vps_test_result=%errorlevel%"
popd
exit /b %vps_test_result%
