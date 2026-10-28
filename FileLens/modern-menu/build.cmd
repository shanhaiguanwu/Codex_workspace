@echo off
setlocal
where cl.exe >nul 2>nul || (echo Run from the x64 Native Tools Command Prompt. & exit /b 1)
where makeappx.exe >nul 2>nul || (echo Windows SDK MakeAppx.exe was not found. & exit /b 1)
where csc.exe >nul 2>nul || (echo .NET Framework C# compiler was not found. & exit /b 1)
if not exist "%~dp0build" mkdir "%~dp0build"
if not exist "%~dp0build\package" mkdir "%~dp0build\package"
copy /y "%~dp0AppxManifest.xml" "%~dp0build\package\AppxManifest.xml" >nul || exit /b 1
xcopy "%~dp0Assets" "%~dp0build\package\Assets\" /e /i /y >nul || exit /b 1
pushd "%~dp0build"
rc.exe /nologo /fo "%~dp0build\FileLensShell.res" "%~dp0FileLensShell.rc"
if errorlevel 1 (popd & exit /b 1)
cl.exe /nologo /utf-8 /std:c++17 /EHsc /MT /LD "%~dp0FileLensShell.cpp" /Fe:"%~dp0build\package\FileLensShell.dll" /link /DEF:"%~dp0FileLensShell.def" "%~dp0build\FileLensShell.res" ole32.lib shell32.lib shlwapi.lib advapi32.lib uuid.lib
if errorlevel 1 (popd & exit /b 1)
csc.exe /nologo /target:winexe /win32icon:"%~dp0..\Assets\FileLens.ico" /codepage:65001 /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.Web.Extensions.dll /win32manifest:"%~dp0FileLens.exe.manifest" /out:"%~dp0build\FileLens.exe" "%~dp0..\FileLens.cs"
if errorlevel 1 (popd & exit /b 1)
makeappx.exe pack /o /d "%~dp0build\package" /nv /p "%~dp0build\FileLens.identity.msix"
if errorlevel 1 (popd & exit /b 1)
popd
echo Build produced an unsigned identity package and an identity-enabled executable. Do not install without signing and verification.
