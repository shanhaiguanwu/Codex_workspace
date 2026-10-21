# 清影 Android 影视 App

基于 Flutter + Android 平台服务实现的无广告影视客户端。

## 当前状态

这是可构建的开发版本，尚未达到原 APK 的全部功能一致性验收。当前支持配置兼容 MacCMS 的内容接口、打开视频链接和本地文件。原 APK 的接口协议已在本地恢复，原片源适配尚未合入此版本。

已经实现：

- 分类目录、关键词搜索、多线路与选集。
- media_kit 播放、倍速、续播、自动下一集、片头片尾跳过。
- 本地收藏、观看历史、主题设置。
- Android 前台下载服务、直链与 HLS 点播缓存、AES-128 HLS 解密缓存。
- 下载后本地播放。
- DLNA 发现/控制和 Android 画中画接口。
- 播放睡眠定时和亮度控制。

尚未完成的验收：

- 原片源完整适配：目前配置、分类、搜索接口已实测成功，影片详情受到服务端客户端完整性校验约束；目录接通不等于原片源完整可播放。
- 原软件账号、评论/弹幕、云端同步等功能尚未实现。
- DLNA 已通过本地协议测试，尚未在真实电视上验证；画中画尚未完成独立真机验收。
- HLS 缓存暂不支持直播、字节范围分片、SAMPLE-AES/DRM 或加密 fMP4。

## 环境与构建

本地验证环境：Flutter 3.47.7 / Dart 3.13.5、JDK 21、Android SDK。最低 Android API 24。

    flutter pub get
    flutter analyze
    flutter test
    flutter build apk --release

输出位于 build/app/outputs/flutter-apk/。当前 release 配置采用 Flutter 开发签名，正式分发前请配置自己的签名，并保管签名材料。

工程不包含广告或行为统计 SDK。播放器与第三方依赖的许可证以各上游项目为准。

## 测试

4 项单元测试已通过；Android 模拟器集成测试已通过以下真实链路：

- 测试目录 → 在线播放 → 收藏 → 历史。
- MP4 原生下载 → 离线播放。
- HLS 与 AES-128 HLS 分段缓存 → 离线播放。
- DLNA SOAP 播放/暂停/停止请求。

测试使用独立本地片源，不能证明原片源的详情与播放已接通。集成测试服务准备方式见 verification/README.md。

## 目录

- lib/domain：领域模型。
- lib/data：内容接口与 SQLite 片库。
- lib/ui：发现、搜索、播放器、片库、缓存与设置。
- lib/platform：DLNA 与原生桥接。
- android/app/src/main/kotlin：画中画、文件选择和后台下载。
- test、integration_test：单元与 Android 集成验证。

本仓库提交开发源码与验证说明。原 APK、逆向产物、提取素材、私钥、会话数据、SDK、构建缓存和本机配置不属于源码交付。
