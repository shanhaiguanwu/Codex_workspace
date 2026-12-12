# 清影 · Android 与 Windows 播放客户端

[返回工具目录](../README.md)

## 介绍

基于 Flutter 的无广告点播与个人片库客户端。Android 端通过原生服务提供后台下载和画中画，Windows x64 端提供桌面播放。直播功能已移除。

### 当前状态

Android 第 20 版默认使用多源直连，保留已配置的 MacCMS 接口。可在“我的 → 管理资源站”启停量子、暴风和西瓜，或选择自定义片源。搜索词及用于匹配的片名会发送到启用的站点。下方原片源账号、互动和云同步功能属于历史开发版。

首页、片库和我的三个入口分别提供继续观看与发现、收藏与历史及离线缓存、片源与播放设置。点击选集旁的线路名即可切换同集线路。自动过滤重复地址和缺集线路。

- 搜索和分类并行查询启用的站点，最多等待 7 秒。推荐页优先展示较快的结果。站点收录、连接状态、直连播放组及媒体格式都会影响结果。
- 点开刚查询的影片时可复用两分钟内的直连信息，历史记录与故障恢复会重新核实地址。播放前并行检查两处 HLS 正片分片。存在同集备选时，连续缓冲 12 秒且进度不动会尝试换线。
- “我的 → 过滤线路广告”处理部分普通 HLS 点播清单中的标记插播和重复广告段。已压入正片画面的广告、加密清单及多清晰度清单不做剪切。

### Android 开发版功能

已经实现：

- 默认原片源、分类目录、类型/地区/语言/年份筛选、关键词搜索、推荐和排行榜。
- 多线路与选集，保留线路解析规则和每集请求头。
- media_kit 播放、倍速、续播、自动下一集、片头片尾跳过。
- 长按临时 3 倍速，松开恢复原倍速；横滑快进/快退，左侧竖滑亮度、右侧竖滑音量。
- 触控锁定、全屏选集切线并续播、自适应/16:9/4:3/铺满裁剪/拉伸比例。
- 播放日志与真正停滞分开判断，恢复进度后清除故障；重试时重新解析并保留进度。
- 本地收藏、观看历史、主题设置。
- 原片源账号登录/注册、资料编辑、修改密码与退出；会话用 Android Keystore 的 AES-GCM 加密保存，不保存输入密码。
- 评论分页、发布、回复、删除本人评论及举报入口；弹幕显示、开关与发送。
- 云端收藏和观看历史、本机记录主动上传、按原线路代码恢复云端观看进度。
- Android 前台下载服务、直链与 HLS 点播缓存、AES-128 HLS 解密缓存。
- 下载后本地播放。
- DLNA 发现/控制和 Android 画中画接口。
- 播放睡眠定时和亮度控制。

工程不包含广告或行为统计 SDK。播放器与第三方依赖的许可证以各上游项目为准。

## 安装使用

### 公开版下载

| 平台 | 下载与安装 | 功能范围 |
| --- | --- | --- |
| Android 7.0 及以上 | [Android 第 20 版 APK](https://github.com/shanhaiguanwu/Codex_workspace/releases/download/qingying-v1.0.0-20/qingying-1.0.0-20-release.apk) · [发布说明与校验文件](https://github.com/shanhaiguanwu/Codex_workspace/releases/tag/qingying-v1.0.0-20) | 支持多源直连、自配 MacCMS、视频直链、本地文件和离线缓存。旧版可参见 [public.10](https://github.com/shanhaiguanwu/shanhaiguanwu.github.io/releases/tag/qingying-v1.0.0-public.10)。 |
| Windows 10/11 x64 | 运行 EXE，或解压安装 ZIP 后运行其中的 EXE。从开始菜单打开清影。[Windows 1.0.0](https://github.com/shanhaiguanwu/shanhaiguanwu.github.io/releases/tag/qingying-windows-v1.0.0) | 支持自配 MacCMS、视频直链、本地文件、收藏、观看历史、倍速和全屏。后台缓存、画中画和屏幕亮度控制由 Android 端提供。 |

第 20 版可直接覆盖同包名、同签名的旧版，请勿先卸载。历史和收藏按片源区分。当前 Windows 安装包和 Android public.10 从空片源启动。

### Android 日常使用

通过分类、筛选或关键词搜索查找影片，在详情中选集和切换线路；播放器支持倍速、续播、全屏和手势控制。本地收藏与观看历史用于管理片库，下载缓存可供离线播放。账号、互动、云同步和投屏的验收范围见“已知限制”。

## 构建方法

### Android 环境与构建命令

在 `qingying/` 目录执行以下命令。默认构建和发布的 APK 使用多源直连。若需要仅由用户配置片源的版本，构建时追加 `--dart-define=PUBLIC_BUILD=true`。准备正式分发时请按下方说明配置发布证书。

本地验证环境：Flutter 3.47.7 / Dart 3.13.5、JDK 21、Android SDK。最低 Android API 24。

    flutter pub get
    flutter analyze
    flutter test
    flutter test --dart-define=PUBLIC_BUILD=true test/public_build_test.dart
    flutter build apk --release

### 原片源本地配置

旧版适配代码和测试仍保留。第 20 版未打包原客户端的本地解析材料，设置中没有大师兄加密接口入口。请勿将本地配置、签名文件或凭证上传仓库。

### Android 构建产物与签名

输出位于 build/app/outputs/flutter-apk/。工程支持读取 .local/release-signing.properties 配置本地签名（字段 storeFile、storePassword、keyAlias、keyPassword，storeFile 相对工程根目录）。本次本地安装包使用新生成的清影独立签名，签名文件及密码保存在 .local/，不进入仓库；后续升级请保留并备份这些文件。未配置该文件时，工程沿用 Flutter 开发签名。

### Windows x64 公开版

在 Windows 上安装 Flutter、Visual Studio 的 C++ 桌面开发工具、Inno Setup 和 PowerShell 7。已验证 Flutter 3.47.7、Visual Studio 2022 Build Tools 与 Inno Setup 6。然后在 `qingying/` 目录运行：

```powershell
pwsh -NoProfile -File .\windows\release\build.ps1
```

脚本读取 `pubspec.yaml` 的版本和 `pubspec.lock`，构建从空片源启动的公开版。安装包、`SHA256SUMS.txt` 和第三方组件说明写入 `build/windows/installer/<版本>/`。电脑端支持本地文件、视频直链、自配 MacCMS、收藏与观看历史。后台缓存、画中画和屏幕亮度控制由 Android 端提供。

Flutter 或 ISCC 未加入 PATH 时，可用 `-Flutter` 和 `-InnoSetup` 指定工具路径。Visual C++ 可再发行文件无法自动定位时，使用 `-VcRuntimeDirectory` 指向包含 x64 运行库 DLL 的目录。`-BuildNumber 11` 可复用首个 Windows 发行版的内部构建号。调整依赖后先更新 `pubspec.lock`，再重新打包。

播放库的版本和校验值固定在 [Windows 插件构建配置](windows_dependencies/media_kit_libs_windows_video/windows/CMakeLists.txt)。对应源码和许可见 [第三方组件说明](windows/release/THIRD-PARTY-NOTICES.txt)。安装包按当前用户安装，默认未代码签名。

打包后，可用一个至少 20 秒的本地 MP4 运行启动、播放和收藏集成测试：

```powershell
$video = (Resolve-Path .\smoke.mp4).Path
flutter test --no-pub -d windows --dart-define=PUBLIC_BUILD=true "--dart-define=SMOKE_VIDEO=$video" integration_test/windows_public_test.dart
```

## 已知限制

### 功能验收与兼容范围

尚未完成的验收：

- 原片源仍需覆盖更多影片与不同设备网络。covip 已按用户要求从默认原片源移除；仅提供 covip 的影片将没有可用线路，不伪造播放地址。七个其他点播样例的重新验收结果见 dev.8 记录。
- 账号、评论、弹幕及云同步已实现并使用本地模拟服务验证；尚未使用真实用户账号验证服务端登录、注册、资料修改和发布类操作。只读查询原片源评论/弹幕接口已成功。
- DLNA 已通过实际解码虚拟电视的 SSDP 发现、续播、进度/状态查询、暂停、拖动、继续、停止和截图检查；实体电视与独立真机尚未验收。
- HLS 缓存暂不支持无结束标记的流、字节范围分片、SAMPLE-AES/DRM 或加密 fMP4。

### 本地材料与源码交付边界

本仓库提交开发源码与验证说明。原 APK、逆向产物、提取素材、私钥、会话数据、SDK、构建缓存和本机配置不属于源码交付。

## 测试验证

第 20 版验证包括默认构建测试、独立的空片源配置测试，以及慢站搜索、分片并行探测、持续缓冲和历史记录回归。下方保留历史版本的验证范围。

### 单元、界面与集成测试

58 项单元与界面测试覆盖跨实现加密向量、原片源参数、广告排除、解析回退、密码摘要、会话隔离、云历史毫秒单位及弹幕时序。Android 模拟器集成测试覆盖：

- 测试目录 → 在线播放 → 收藏 → 历史。
- MP4 原生下载 → 离线播放。
- HLS 与 AES-128 HLS 分段缓存 → 离线播放。
- DLNA SOAP 播放/暂停/停止请求。

以上四项使用独立本地片源。新增的本地账号与互动集成测试另覆盖原生会话加密（检查磁盘上不含明文令牌/密码）、云收藏/历史上传、评论分页/发布/回复/删除、长视频续播及弹幕显示/发送。另有需明确启用的原片源联网测试：真实分类/搜索 → 详情 → RSA 线路解析 → HLS 解码，检查时长及播放进度超过 2 秒。

    flutter test integration_test/original_source_test.dart -d emulator-5554 --dart-define-from-file=.local/original-defines.json --dart-define=LIVE_ORIGINAL_TEST=true

该测试会直接访问原片源、它返回的解析服务和视频 CDN。测试服务准备方式见 verification/README.md。

### 安装包验证

release 安装包另已完成签名验证、安装及冷启动检查，实际加载原片源分类和海报。Android JNI 依赖所需的混淆保留规则在 android/app/proguard-rules.pro 中。

### 版本记录与验收文档

历史 dev.9 的自动同片找源机制见 [verification/AUTO-SOURCE-dev9.md](verification/AUTO-SOURCE-dev9.md)。

历史 dev.8 已停用 covip，按线路代码兼容旧记录，保留原有下拉刷新与分页，不新增刷新按钮。目录更新方式和本轮播放回归见 [verification/ACCEPTANCE-dev8.md](verification/ACCEPTANCE-dev8.md)。

历史 dev.7 已确认 covip 403 的地区拒绝原因，并增加同影片有界自动换线与进度保留；没有将换线说成原 covip 恢复，详见 [verification/COVIP-403-dev7.md](verification/COVIP-403-dev7.md)。

历史 dev.6 点播、去直播与虚拟电视验收见 [verification/ACCEPTANCE-dev6.md](verification/ACCEPTANCE-dev6.md)，包含未通过的 covip 样例。

2026-10-22 播放误报修复与六项控制恢复见 [verification/PLAYBACK-UPDATE.md](verification/PLAYBACK-UPDATE.md)。

本轮完整记录、已知失败及复现方法见 [verification/ACCEPTANCE.md](verification/ACCEPTANCE.md)。已修复小窗详情栏残留与模拟器 EGL 黑屏；模拟器使用 MediaCodec 直接 Surface 输出，真机保留默认输出。

## 项目目录

- lib/domain：领域模型。
- lib/data：内容接口与 SQLite 片库。
- lib/ui：发现、搜索、播放器、片库、缓存与设置。
- lib/platform：DLNA 与原生桥接。
- `android/app/src/main/kotlin/`：画中画、文件选择和后台下载。
- `windows/release/`：Windows x64 公开版打包脚本、安装配置与第三方许可。
- `test/`、`integration_test/`：单元、界面及 Android、Windows 集成验证。
