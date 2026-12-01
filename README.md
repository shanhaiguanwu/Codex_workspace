# Codex_workspace

个人实用工具仓库，收录本地文件预览、影音播放、下载和游戏环境诊断工具。每个项目独立维护源码、使用说明、构建方法和验证记录。

## 项目目录

源码与下表的 Release 均可公开访问。也可以通过[公开项目主页](https://shanhaiguanwu.github.io/)查找各工具。下载包的功能范围以对应 Release 为准。

| 项目 | 用途 | 公开下载 | 项目文档 |
| --- | --- | --- | --- |
| [FileLens](FileLens/) | Windows 本地文件识别与只读预览，支持文本、图片、PDF、Office、本地 OCR 和资源管理器菜单。 | [Windows 11 x64 1.3.3](https://github.com/shanhaiguanwu/shanhaiguanwu.github.io/releases/tag/FileLens-v1.3.3) | [使用与源码构建](FileLens/README.md) · [格式支持](FileLens/FORMAT-SUPPORT.md) · [打包](FileLens/release/README.md) |
| [清影](qingying/) | Android 与 Windows 播放和片库客户端，支持自配 MacCMS、视频直链、本地文件、收藏和历史。Android 端支持离线缓存。 | [Android 1.0.0 public.10](https://github.com/shanhaiguanwu/shanhaiguanwu.github.io/releases/tag/qingying-v1.0.0-public.10) · [Windows 10/11 x64 1.0.0](https://github.com/shanhaiguanwu/shanhaiguanwu.github.io/releases/tag/qingying-windows-v1.0.0) | [安装、构建与限制](qingying/README.md) · [验证入口](qingying/verification/README.md) |
| [FetchDock](FetchDock/) | Windows 多线程下载器与 Edge/Chrome 下载助手，另有支持右键和网页资源批量下载的纯浏览器版。 | [Windows x64 2.0.6](https://github.com/shanhaiguanwu/Codex_workspace/releases/tag/FetchDock-v2.0.6) · [纯浏览器版 2.0.5](https://github.com/shanhaiguanwu/Codex_workspace/releases/tag/FetchDock-browser-v2.0.5) | [使用与源码运行](FetchDock/README.md) · [安装与便携版](FetchDock/release/INSTALL.md) · [构建](FetchDock/release/BUILD.md) · [验证](FetchDock/VERIFICATION.md) |
| [GameFixKit](GameFixKit/) | Windows 游戏环境只读体检、需确认的修复与备份回滚。开发版还可连接本机服务进行闲鱼选品。 | [Windows 10/11 x64 0.1.1](https://github.com/shanhaiguanwu/shanhaiguanwu.github.io/releases/tag/GameFixKit-v0.1.1) | [安装与源码运行](GameFixKit/README.md) · [安全边界](GameFixKit/docs/SECURITY.md) · [验收](GameFixKit/docs/VERIFICATION.md) |
| [vpstoClaude](vpstoClaude/) | 个人 VPS 与 Windows 的 Claude 出口诊断，支持电脑常态、代理后与 VPS 对照。 | 源码构建 | [使用、构建与验证](vpstoClaude/README.md) · [客户端设计](vpstoClaude/Windows个人VPS代理客户端设计.md) · [M0 验收清单](vpstoClaude/M0防泄漏测试清单.md) |

### 选择下载包

- **FileLens** 提供 EXE 和安装 ZIP。安装包内置 OCR 与 Office 转换组件，无需安装 Microsoft Office。复杂版式和 OCR 可能有误差，详见[格式支持](FileLens/FORMAT-SUPPORT.md)。
- **清影** 手机用 APK，电脑用 Windows EXE 或安装 ZIP。两种公开版都从空片源启动。原片源适配及 Android 专属功能的范围见[清影说明](qingying/README.md)。
- **FetchDock** 桌面版提供安装 EXE、便携 ZIP 和配套扩展。只在浏览器中下载链接或批量下载网页资源时，解压纯浏览器版 ZIP 并在 Edge 或 Chrome 加载扩展即可。桌面配套扩展的启动器注册见[安装说明](FetchDock/release/INSTALL.md)。
- **GameFixKit** 提供 EXE 和安装 ZIP，自带 Python 和 Tk。先使用只读体检，修复前查看计划和回滚范围。选品依赖单独运行的本机服务，详见[项目说明](GameFixKit/README.md)。

Windows 安装版 ZIP 解压后仍需运行安装程序。下载文件的 SHA-256 记录在对应 Release 的说明或附件中。

## 维护说明

### FetchDock 来源与维护

- 项目目录：[FetchDock/](FetchDock/)，独立提供桌面程序、完整可加载扩展、部署文档和测试。
- 网盘适配基于 [hmjz100/LinkSwift](https://github.com/hmjz100/LinkSwift)，保留原作者、贡献者、源码声明与许可证。
- 原导入日期：2026-10-29；基准提交：[c62d10a3071b089c6ffef4e9fa56f05bbb03079c](https://github.com/hmjz100/LinkSwift/commit/c62d10a3071b089c6ffef4e9fa56f05bbb03079c)。
- 原 LinkSwift/ 目录迁移为 FetchDock/；完整导入快照保留在 [FetchDock/upstream/LinkSwift/](FetchDock/upstream/LinkSwift/)，原 Git subtree 历史也保留。
- 当前网盘功能直接集成于扩展，无需篡改猴或脚本猫；部署时在本机一次性注册自动启动器。
- 组合项目按 [AGPL-3.0-or-later](FetchDock/LICENSE) 分发；[来源与改动](FetchDock/ATTRIBUTION.md) 和第三方依赖许可随源码保留，不改变其他工具的许可。

- 各工具独立迭代，新增工具时同步更新本页目录，并在工具目录中补充用途、环境、使用或构建方法及已知限制。
- 具体功能、依赖、许可证和验证结果以各项目文档及其引用的上游说明为准。
- 本机配置、账号会话、签名密钥和构建缓存按项目说明在本地管理，不作为源码提交。
