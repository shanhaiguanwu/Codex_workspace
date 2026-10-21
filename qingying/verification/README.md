# Android 集成测试

需要 Node.js 22+、PATH 中的 ffmpeg、Flutter 和一台 Android 模拟器。测试使用 Flutter 官方文档的 bee.mp4，媒体文件在本机下载并校验，不提交进仓库。

准备测试资产：

    node verification/setup-fixtures.mjs

在两个终端分别运行并保持运行：

    node verification/fixture-server.cjs
    node verification/hls-server.cjs

然后启动 Android 模拟器并运行：

    flutter test integration_test/app_test.dart -d emulator-5554

测试地址 10.0.2.2 是标准 Android Emulator 到宿主机的映射，真机需要调整测试文件中的地址。服务使用端口 18765 与 18766。

测试只对自身的测试源操作，包含真实视频解码、缓存、SQLite 记录和本地 DLNA SOAP 接收端。不会使用原 App 的私钥、令牌或媒体素材。电视端的实际发现与播放仍需真实局域网设备验收。
