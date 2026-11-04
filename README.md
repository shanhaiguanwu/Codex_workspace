# Codex_workspace

个人日常工具仓库，用于集中存放、管理和持续维护平时使用的实用工具。

这里收录面向个人工作与生活场景的工具项目。每个工具放在独立目录中，分别维护源码、使用说明、构建方法和验证记录；本页作为统一入口，方便按用途查找。

## 工具目录

| 工具 | 用途与主要功能 | 适用平台 | 当前状态 | 使用与开发文档 |
| --- | --- | --- | --- | --- |
| [FileLens](FileLens/) | 本地文件识别与只读预览，支持文本、图片、PDF 和 Office 文档；提供本地 OCR、文字选择复制、自适应阅读排版和右键菜单入口。 | Windows | 持续开发；提供安装包分发与本地构建说明，格式支持和限制见项目文档。 | [项目说明](FileLens/README.md) · [格式支持](FileLens/FORMAT-SUPPORT.md) · [安装包与构建说明](FileLens/release/README.md) |
| [清影](qingying/) | 无广告点播影视客户端，支持分类与搜索、多线路播放、收藏与历史、离线缓存，以及账号、评论、弹幕和云端片库功能。 | Android | 开发版本；已进行模拟器播放与集成验证，真实账号、实体电视及更多设备网络场景仍需验收。 | [项目说明与构建方法](qingying/README.md) · [验证说明](qingying/verification/README.md) |
| [FetchDock](FetchDock/) | Windows 多线程下载器 + 浏览器网盘助手；内置 LinkSwift 网盘适配，支持一键启动并添加任务、请求头传递与批量推送。 | Windows · Edge/Chrome | 2.0.0；本地下载和集成测试通过，真实网盘在线验收范围见验证记录。 | [部署与使用](FetchDock/README.md) · [验证记录](FetchDock/VERIFICATION.md) · [来源与许可](FetchDock/ATTRIBUTION.md) |
| [GameFixKit](GameFixKit/) | 游戏环境只读体检、安全修复、备份回滚及游戏 PE 依赖线索；纯 Python 标准库。 | Windows | 122 项测试与自检 9/9 通过；受保护载荷及远端专项规则未验证。 | [项目说明](GameFixKit/README.md) · [对齐状态](GameFixKit/docs/ALIGNMENT_STATUS.md) · [验收](GameFixKit/docs/VERIFICATION.md) |

## 如何使用

1. 在工具目录中选择符合需求的项目，先阅读对应的项目说明。
2. 按项目文档获取安装包，或准备环境并从源码构建。各工具的运行环境和安装方式分别维护。
3. 遇到格式兼容、播放或设备问题时，查看该项目的限制、测试记录与验收说明。

### FileLens：本地文件识别与预览

适合在 Windows 上快速查看文件内容、阅读文档，以及从图片或扫描页中提取文字。支持 DOC/DOCX、XLS/XLSX、PPT/PPTX 的本地转换预览，无须安装 Microsoft Office。

当前版本 [FileLens 1.3.0](https://github.com/shanhaiguanwu/Codex_workspace/releases/tag/FileLens-v1.3.0)：纯黑白“纸间”界面、独立图片预览、滚轮缩放与拖动、图片文字选择复制。

文件识别仅供参考，OCR 和复杂文档排版可能存在误差；具体格式范围、大小限制与依赖准备方式见 [FileLens 文档](FileLens/README.md) 和 [格式支持矩阵](FileLens/FORMAT-SUPPORT.md)。

### 清影：Android 点播与个人片库

适合在 Android 上浏览、搜索和播放影视内容，并管理收藏、观看历史与离线缓存。支持兼容 MacCMS 的接口、视频链接和本地文件；原片源的详情与解析需要按项目文档在本地准备配置。

片源可用性受上游服务和网络影响；账号、互动、云同步及投屏的实现与验收范围见 [清影文档](qingying/README.md)。

### FetchDock：下载器与网盘助手

在支持的网盘勾选文件后，可一键启动桌面下载器并添加任务；也支持网页右键下载、资源抓取、断点续传、HLS/DASH 与任务排队。浏览器扩展代码与依赖已本地打包，运行无需脚本管理器或 Node.js。

部署方式与手动更新步骤见 [FetchDock 文档](FetchDock/README.md)。真实网盘平台的授权、接口和风控仍需账号环境验收，详见 [验证范围](FetchDock/VERIFICATION.md)。

## 仓库结构

```text
Codex_workspace/
├── README.md       # 仓库介绍与工具导航
├── FileLens/       # Windows 文件识别与预览工具
│   ├── README.md
│   ├── FORMAT-SUPPORT.md
│   ├── modern-menu/
│   └── release/
├── FetchDock/      # 多线程下载器、浏览器助手与 LinkSwift 适配源
└── qingying/       # Android 点播影视客户端
    ├── README.md
    ├── lib/
    ├── android/
    ├── test/
    ├── integration_test/
    └── verification/
```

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
