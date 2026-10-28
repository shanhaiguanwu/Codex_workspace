# MSIX 构建

`build_msix.py` 构建完整应用包，包含 C# 程序、原生菜单扩展、Python 运行环境、OCR 和 Office 预览模块。请先完成根目录 README.md 中的依赖设置，并通过 tools/setup_office.py 配置项目内 LibreOffice。

使用项目 Python 运行：

```text
python release/build_msix.py --vc <MSVC工具集目录> --sdk <Windows-Kits-10目录> --output <新的空输出目录>
```

可选参数：--sdk-version、--publisher、--version。根据本机安装填写工具目录，签名发布时使用自己的发布者和证书。构建输出及第三方运行环境不纳入源码同步。

`prepare_local_test.py` 提供参数化的隔离测试包准备流程，参数为 --build、--vc、--sdk、--output。`test_install.ps1` 的 -Action 和 -TestDirectory 参数可用于独立测试目录的安装、升级、降级、损坏包、恢复与清理检查；它会读取指定目录中的证书，不内置某台机器的证书指纹。

本次同步保留可复用脚本，排除本机安装诊断、注册表导出、固定证书信息、修复与恢复脚本。未重新签名、打包或安装 MSIX。
