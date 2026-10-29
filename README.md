# Codex_workspace

个人日常工具仓库，用于集中存放、管理和持续维护平时使用的实用工具。

这里收录面向个人工作与生活场景的工具项目。每个工具放在独立目录中，分别维护源码、使用说明、构建方法和验证记录；本页作为统一入口，方便按用途查找。

## 工具目录

| 工具 | 用途与主要功能 | 适用平台 | 当前状态 | 使用与开发文档 |
| --- | --- | --- | --- | --- |
| [FileLens](FileLens/) | 本地文件识别与只读预览，支持文本、图片、PDF 和 Office 文档；提供本地 OCR、文字选择复制、自适应阅读排版和右键菜单入口。 | Windows | 持续开发；提供安装包分发与本地构建说明，格式支持和限制见项目文档。 | [项目说明](FileLens/README.md) · [格式支持](FileLens/FORMAT-SUPPORT.md) · [安装包与构建说明](FileLens/release/README.md) |
| [清影](qingying/) | 无广告点播影视客户端，支持分类与搜索、多线路播放、收藏与历史、离线缓存，以及账号、评论、弹幕和云端片库功能。 | Android | 开发版本；已进行模拟器播放与集成验证，真实账号、实体电视及更多设备网络场景仍需验收。 | [项目说明与构建方法](qingying/README.md) · [验证说明](qingying/verification/README.md) |
| [LinkSwift](LinkSwift/) | 基于 JavaScript 的网盘文件下载地址获取工具。 | 浏览器用户脚本管理器 | 完整导入上游源码及提交历史，准备二次开发，尚未修改业务功能。 | [来源、使用与开发说明](LinkSwift/README.md) · [许可证](LinkSwift/LICENSE) |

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

## 仓库结构

```text
Codex_workspace/
├── README.md       # 仓库介绍与工具导航
├── FileLens/       # Windows 文件识别与预览工具
│   ├── README.md
│   ├── FORMAT-SUPPORT.md
│   ├── modern-menu/
│   └── release/
├── LinkSwift/      # 网盘下载地址获取工具及二次开发工作区
└── qingying/       # Android 点播影视客户端
    ├── README.md
    ├── lib/
    ├── android/
    ├── test/
    ├── integration_test/
    └── verification/
```

## 维护说明

### LinkSwift 来源与二次开发

- 项目目录：[LinkSwift/](LinkSwift/)，与 FileLens、清影独立维护。
- 上游项目：[hmjz100/LinkSwift](https://github.com/hmjz100/LinkSwift)，原作者及贡献者署名保留在原始源码、文档和 Git 历史中。
- 导入日期：2026-10-29；导入提交：[c62d10a3071b089c6ffef4e9fa56f05bbb03079c](https://github.com/hmjz100/LinkSwift/commit/c62d10a3071b089c6ffef4e9fa56f05bbb03079c)。
- 导入方式：Git subtree，源码直接保存在本仓库中，无须初始化子模块；后续修改在 `LinkSwift/` 内进行。
- 许可证：[GNU AGPL-3.0](LinkSwift/LICENSE)。该项目的二次开发与分发沿用其许可证要求，不改变本仓库其他项目各自的许可。
- 原始使用说明保留在项目 README 的上游说明部分；其中的安装和自动更新链接仍指向上游，后续发布本仓库版本时需要单独调整。

- 各工具独立迭代，新增工具时同步更新本页目录，并在工具目录中补充用途、环境、使用或构建方法及已知限制。
- 具体功能、依赖、许可证和验证结果以各项目文档及其引用的上游说明为准。
- 本机配置、账号会话、签名密钥和构建缓存按项目说明在本地管理，不作为源码提交。
