# FileLens

Windows 本地只读文件识别和预览原型，使用 Magika 识别内容，支持文本、PNG/JPEG/GIF/WebP、PDF 分页及有限十六进制视图。

## 新电脑开发

需要 Windows x64、Python 3.12（含 py 启动器）和 .NET Framework 4.x。在 PowerShell 中：

```powershell
cd Codex_workspace\FileLens
py -3.12 -m venv .venv
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
.\FileLens.exe
```

安装依赖需要网络或本地 wheel；不要复制旧电脑的虚拟环境。完成后使用本地模型。

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_worker test_real_model
```

运行 `install-context-menu.ps1` 注册当前用户的经典右键入口；Windows 11 通常在“显示更多选项”。运行 `uninstall-context-menu.ps1` 移除。

Windows 11 第一层菜单使用原生 COM 和 MSIX，源码与构建说明见 [modern-menu](modern-menu/README.md)。已在原电脑验证第一层菜单的 PDF 识别、预览、翻页，及稀疏包和完整包间的升级与主动恢复。新电脑须重新构建、签名和验证；仓库不含可直接安装的已签名发行包。

图片最大 50 MiB、4000 万像素，动画显示首帧；PDF 最大 100 MiB，不支持加密文件；文本最多 5 MiB，其他文件显示前 64 KiB。解析进程尚无 Windows 沙箱、网络隔离或内存配额，识别不代表文件安全。

完整 MSIX 构建原型见 [release](release/README.md)。正式分发仍需可信签名或 Store 身份、许可证审查及其他设备的安装测试。注册中途失败后的自动回滚尚未在修复后验证。

不上传虚拟环境、可执行文件、MSIX、证书和私钥、机器专用注册表备份或测试数据。历史诊断记录留在原电脑；不要在其他机器直接套用原电脑的注册表修复。设计文档是草案，当前行为以代码为准。
