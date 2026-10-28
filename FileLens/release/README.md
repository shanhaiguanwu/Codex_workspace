# MSIX 构建

`build_msix.py` 构建完整应用包，包含 C# 程序、原生菜单扩展、Python 运行环境、OCR 和 Office 预览模块。请先完成根目录 README.md 中的依赖设置，并通过 tools/setup_office.py 配置项目内 LibreOffice。

使用项目 Python 运行：

```text
python release/build_msix.py --vc <MSVC工具集目录> --sdk <Windows-Kits-10目录> --output <新的空输出目录>
```

可选参数：--sdk-version、--publisher、--version。根据本机安装填写工具目录，签名发布时使用自己的发布者和证书。构建输出及第三方运行环境不纳入源码同步。

`prepare_local_test.py` 提供参数化的隔离测试包准备流程，参数为 --build、--vc、--sdk、--output。`test_install.ps1` 的 -Action 和 -TestDirectory 参数可用于独立测试目录的安装、升级、降级、损坏包、恢复与清理检查；它会读取指定目录中的证书，不内置某台机器的证书指纹。

本次同步保留可复用脚本，排除本机安装诊断、注册表导出、固定证书信息、修复与恢复脚本。未重新签名、打包或安装 MSIX。

## Windows EXE 安装包

FileLens.iss 使用 Inno Setup 6.7.3 构建当前用户安装包，包含 Python、OCR 和 LibreOffice，无需管理员权限。先运行 build_msix.py 并添加 --payload-only，然后将 ISCC.exe 的 /DPayloadDir 指向生成的 payload，/DOutputPath 指向发布目录，编译 FileLens.iss。

安装包支持开始菜单入口、可选桌面快捷方式和传统右键菜单；Windows 11 的菜单位于“显示更多选项”。此 EXE 不注册首层 MSIX 菜单，也不迁移已有 MSIX。未进行代码签名，Windows 可能提示未知发布者。发布资产同时提供 SHA-256 校验值。

## 1.1.1 完整内容压缩优化

安装包从 415.8 MiB 缩小到 356.85 MiB，减少 14.18%。Office、OCR、Python、全部语言、字体、模板及模型保持完整。使用 LZMA2、128 MiB 字典、较长匹配和按扩展名排序；压缩构建耗时增加，安装时解压字典约需 128 MiB 内存。安装后的组件占用基本不变。

`test_installer.py --app <安装目录> --fixtures <测试样本目录> --baseline <1.1.0-payload目录> --report <报告路径>` 会先校验运行组件文件列表与 SHA-256，再检查八种格式。运行生成的字节码缓存不计入组件；自生成的 python312._pth 配置校验等效文本，允许 Windows 换行差异。
