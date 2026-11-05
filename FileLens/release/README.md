# MSIX 构建

当前 EXE 发布版本为 **1.3.0**，完整安装包和校验文件见 [GitHub Release](https://github.com/shanhaiguanwu/Codex_workspace/releases/tag/FileLens-v1.3.0)，变更见 [RELEASE-1.3.0.md](RELEASE-1.3.0.md)。

本地新构建 **1.3.1** 位于 [build-1.3.1](build-1.3.1/)，含两处“打开方式”功能；安装包、SHA-256 和验证记录均保存在该目录。此构建未发布到 GitHub，变更见 [RELEASE-1.3.1.md](RELEASE-1.3.1.md)。

最新 EXE 安装包 **1.3.2** 见 [GitHub Release](https://github.com/shanhaiguanwu/Codex_workspace/releases/tag/FileLens-v1.3.2)，修复表格文字拖选夹带其他行及相邻列的问题；变更及边界见 [RELEASE-1.3.2.md](RELEASE-1.3.2.md)。本地构建、安装与验证记录位于 build-1.3.2。

`build_msix.py` 构建完整应用包，包含 C# 程序、原生菜单扩展、Python 运行环境、OCR 和 Office 预览模块。请先完成根目录 README.md 中的依赖设置，并通过 tools/setup_office.py 配置项目内 ONLYOFFICE Community 转换器。

使用项目 Python 运行：

```text
python release/build_msix.py --vc <MSVC工具集目录> --sdk <Windows-Kits-10目录> --output <新的空输出目录>
```

可选参数：--sdk-version、--publisher、--version。根据本机安装填写工具目录，签名发布时使用自己的发布者和证书。构建输出及第三方运行环境不纳入源码同步。

`prepare_local_test.py` 提供参数化的隔离测试包准备流程，参数为 --build、--vc、--sdk、--output。`test_install.ps1` 的 -Action 和 -TestDirectory 参数可用于独立测试目录的安装、升级、降级、损坏包、恢复与清理检查；它会读取指定目录中的证书，不内置某台机器的证书指纹。

本次同步保留可复用脚本，排除本机安装诊断、注册表导出、固定证书信息、修复与恢复脚本。未重新签名、打包或安装 MSIX。

## Windows EXE 安装包

FileLens.iss 使用 Inno Setup 6.7.3 构建当前用户安装包，包含 Python、OCR 和 ONLYOFFICE Community 转换器，无需管理员权限。先运行 build_msix.py 并添加 --payload-only，然后将 ISCC.exe 的 /DPayloadDir 指向生成的 payload，/DOutputPath 指向发布目录，编译 FileLens.iss。

安装包支持开始菜单入口、可选桌面快捷方式和传统右键菜单；Windows 11 的菜单位于“显示更多选项”。此 EXE 不注册首层 MSIX 菜单，也不迁移已有 MSIX。未进行代码签名，Windows 可能提示未知发布者。发布资产同时提供 SHA-256 校验值。

## 1.1.1 完整内容压缩优化

安装包从 415.8 MiB 缩小到 356.85 MiB，减少 14.18%。Office、OCR、Python、全部语言、字体、模板及模型保持完整。使用 LZMA2、128 MiB 字典、较长匹配和按扩展名排序；压缩构建耗时增加，安装时解压字典约需 128 MiB 内存。安装后的组件占用基本不变。

## 1.2.0 社区转换器替换

使用未修改的 ONLYOFFICE Community 10.0.0 x2t + allfontsgen，以文件任务调用，不使用商业 Document Builder SDK。保留转换器全部依赖、SDK 排版资源、语言字典和兼容字体。许可与准确源码修订见 office-SOURCES.txt，打包后位于 runtime/office/SOURCES.txt。

新版安装载荷约 890 MiB。安装包最终大小、安装及升级验证结果以 Release 附件 validation.json 为准。

升级安装完成后运行 cleanup_legacy.py，按 legacy-office-manifest.json.gz 中 1.1.1 的 19,417 份组件 SHA-256 清理旧引擎。仅删除未修改的匹配文件，保留未知文件、修改文件和重解析点；仅以非递归 rmdir 清理空目录。test_upgrade.py 验证普通文件及目录链接的保留。

运行安装校验：

```text
python release/test_installer.py --app <隔离安装目录> --fixtures <Assets/test-fixtures目录> --report <报告路径>
```

此检查要求仅使用安装包 runtime，覆盖六种 Office 两页、Excel 两个工作表、可复制中文、自适应预览、图片 OCR、扫描 PDF OCR 和原文件不变。升级测试前应确认卸载注册表项没有指向其他安装，并禁用测试安装的菜单及快捷方式。
