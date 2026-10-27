# 完整 MSIX 构建原型

`build_msix.py` 从当前 Windows Python 3.12 x64 环境复制标准库和运行时依赖，并使用 MSVC、Windows SDK、.NET Framework 编译器生成未签名 MSIX。

已测试 Magika 0.6.3、pypdfium2 5.14.0、Pillow 12.3.0。脚本检查这三个版本并记录实际依赖；其他依赖尚未完全锁定。还需安装 `packaging`。

```powershell
.\.venv\Scripts\python.exe .\release\build_msix.py --vc '<MSVC 工具集目录>' --sdk '<Windows Kits 10 目录>' --output '.\release\build-local'
```

输出目录必须不存在。产物为 `FileLens.unsigned.msix` 和 `dependencies.txt`。正式分发需要可信签名或 Store 发布身份，并应在干净环境核对依赖来源、许可证及安装、升级、卸载。

`prepare_local_test.py`、`test_install.ps1` 和 `test-sparse-migration.ps1` 是隔离测试原型，可能涉及本机证书信任和包安装，请先审阅；不要在生产包上故意制造注册错误。注册中途失败后的自动回滚尚未在修复后验证。

系统排查记录留在原电脑，不应套用原电脑的注册表修复。
