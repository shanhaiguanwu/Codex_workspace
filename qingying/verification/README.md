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

## 账号与互动本地测试

运行 setup-fixtures.mjs 后，还会生成约 60 秒的 social-long.mp4，避免 4 秒短片提前播毕。另开终端运行 node verification/social-server.mjs（仅监听 127.0.0.1:18767，不会转发任何请求）。

    flutter test integration_test/social_test.dart -d emulator-5554 --dart-define-from-file=.local/original-defines.json

此测试只使用固定的虚拟账号，覆盖登录失败、Android Keystore AES-GCM 会话保存及退出清理、云收藏/历史同步、评论/回复/删除、续播和弹幕。不会登录真实服务或向真实服务发布内容。

原片源联网播放测试可指定线路：

    flutter test integration_test/original_source_test.dart -d emulator-5554 --dart-define-from-file=.local/original-defines.json --dart-define=LIVE_ORIGINAL_TEST=true --dart-define=ORIGINAL_TEST_LINE_CODE=NBY

未设置 LIVE_ORIGINAL_TEST 时该联网测试明确标记为跳过。

covip 电影样例的解析接口可返回清单，但分片 CDN 返回 HTTP 403；少儿样例在模拟器连接重置。不得将解析成功或宿主机读取成功记为 Android 播放成功。最新结果见 ACCEPTANCE-dev6.md。

## 扩展验收

完整记录见 [ACCEPTANCE.md](ACCEPTANCE.md)。新增 dlna_discovery_test.dart 使用模拟器内部虚拟电视，验证真实 SSDP 组播与设备描述；account_edges_test.dart 使用本机虚拟账号服务验证资料修改、改密与评论故障恢复。

画中画截图驱动需要 Python + Pillow（pip install Pillow）。先运行 fixture-server.cjs，再执行 node verification/run-pip-acceptance.cjs。也可按顺序传入 Flutter、ADB、设备 ID 和 Python 路径。它会读取 pinned 状态、截取小窗真实画面并检测固定彩色测试媒体，随后把同一个测试 App 恢复到前台。

普通运行模式的人工验收入口：flutter run -t verification/manual_pip.dart -d emulator-5554。此入口只使用本地测试媒体，不属于发布入口。

## dev.6 点播与实际解码虚拟电视

直播目录与样例已移除，LIVE_ORIGINAL_TEST 仅用于明确允许原片源联网测试。

    flutter test integration_test/player_controls_test.dart -d emulator-5554
    node verification/run-virtual-tv-acceptance.cjs /path/to/flutter /path/to/adb emulator-5554 /path/to/python

虚拟电视在模拟器中运行真实 HTTP/SSDP 渲染端和独立 MediaKit 解码器，检查界面续播、状态、暂停、拖动、继续、停止。截图与固定媒体像素检查输出到被忽略的 .fixtures/ 下。其用途与实体电视网络/解码兼容性有区别。

## dev.8 停用 covip 与目录刷新

covip 已从详情及解析入口移除；默认真实点播矩阵现为七个其他线路样例，不再以被移除线路的失败判断当前产品。验证旧记录恢复和手机下拉刷新：

    flutter test integration_test/line_removal_test.dart integration_test/catalog_refresh_test.dart -d emulator-5554

刷新测试由本机 HTTP 服务模拟上架新影片，确认原有下拉刷新请求后手机显示新片，追加页按 ID 去重；不新增刷新按钮。具体边界见 ACCEPTANCE-dev8.md。

## dev.9 自动同片找源

运行 `flutter test integration_test/source_recovery_test.dart integration_test/player_controls_test.dart -d emulator-5554`。需先启动现有 `verification/fixture-server.cjs`。模拟同片故障、真实 HTTP 媒体检查、原生解码、12 秒续播、集数重排后重新进入与全失败停止；见 [AUTO-SOURCE-dev9.md](AUTO-SOURCE-dev9.md)。
