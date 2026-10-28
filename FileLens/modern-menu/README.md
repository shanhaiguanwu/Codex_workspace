# Windows 11 右键菜单扩展

FileLensShell.cpp 实现原生右键菜单，FileLensShell.rc 引用项目图标。AppxManifest.xml 提供应用身份声明。

## 构建

安装 Visual Studio C++ Build Tools、Windows SDK 和 .NET Framework 编译工具，在已配置 x64 工具环境的命令提示符中运行 `build.cmd`。需要 cl.exe、rc.exe、csc.exe 和 makeappx.exe 均可从 PATH 使用。

生成文件位于 build/，包括菜单 DLL、带应用身份的程序和未签名的身份包。分发前必须使用自己的证书签名并核验；仓库不包含本机开发证书、固定证书指纹或针对某台机器的安装修复脚本。

完整应用打包见 ../release/README.md。普通右键菜单可使用项目根目录的 install-context-menu.ps1 安装，uninstall-context-menu.ps1 卸载。
