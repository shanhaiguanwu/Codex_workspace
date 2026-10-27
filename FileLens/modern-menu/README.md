# Windows 11 第一层菜单原型

`FileLensShell.cpp` 实现 `IExplorerCommand`；稀疏包开发清单位于 `AppxManifest.xml`。其发布者 `CN=FileLens Development` 必须与签名证书 Subject 一致。

安装 Visual Studio“使用 C++ 的桌面开发”和 Windows SDK；打开 x64 Native Tools Command Prompt，将 .NET Framework C# 编译器加入 PATH，然后在本目录运行：

```bat
set "PATH=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319;%PATH%"
build.cmd
```

输出是 `build\package\FileLensShell.dll`、嵌入身份清单的 `build\FileLens.exe`、未签名稀疏包 `build\FileLens.identity.msix`。在项目根目录测试：

```powershell
.\.venv\Scripts\python.exe .\modern-menu\test_com_next.py
```

构建不自动注册菜单。安装须准备匹配发布者的受信任签名、外部应用目录和当前用户经典入口，并遵循 [Microsoft 外部位置打包说明](https://learn.microsoft.com/en-us/windows/apps/desktop/modernize/grant-identity-to-nonpackaged-apps)。原电脑的证书、私钥及机器专用安装脚本不随仓库发布。新电脑须实际验证安装、显示、升级及卸载。

完整 MSIX 原型见 [release](../release/README.md)；不要套用原电脑的系统注册表修复。
