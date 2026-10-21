# 清影 dev.4 验收记录

日期：2026-10-21。按用户选择，本轮限于独立 Android 模拟器与虚拟电视。未使用真实账号发布内容，未控制实体电视。

## 本轮发现与修复

1. 小窗进入后仍显示详情页顶部栏。现通过 Android 画中画状态回调切换为纯视频布局，退出后恢复详情页；系统拒绝进入时恢复原布局并显示错误。
2. 模拟器中播放器进度与解码尺寸正常，但实际画面为黑屏。诊断日志显示 mpv 无法创建 EGL 上下文。现只对识别出的模拟器使用 MediaCodec 直接 Surface 输出，物理设备保留默认输出。上游亦记录了此类模拟器问题及该兼容方案：[media-kit issue 1343](https://github.com/media-kit/media-kit/issues/1343)。本项目的通过依据为本地实际画面与系统状态检查。
3. 修改密码时空字段或两次新密码不一致，没有明确反馈。现显示对应输入错误，校验失败不提交请求。

早期播放测试的“尺寸、时长、进度”不能单独证明画面可见。本轮为小窗增加宿主机截图、系统 pinned 状态、固定彩色媒体的像素检查和恢复完整页面检查。

## 原片源只读验收

八个分类的第一页和第二页均返回预期列表或空尾页：电影、剧集、综艺、动漫、短剧、AI 漫剧、少儿、直播。五个排行榜各返回 30 项。具备年份筛选的六个分类均通过筛选，并以样例详情核对年份为 2026；列表响应本身不包含年份字段。

| 类型 | 样例 ID | 线路 | 结果与边界 |
|---|---|---|---|
| 电影基准 | 1147932 | NBY | 解码与进度通过，1920×826 |
| 电影 | 1182802 | Dong | 解码与进度通过，1920×1080 |
| 剧集 | 1136337 | xiguam3u8 | 解码与进度通过，1920×1080 |
| 综艺 | 1123571 | bytedance | 解码与进度通过，1280×720 |
| 动漫 | 1126836 | bytedance | 解码与进度通过，1280×720 |
| 短剧 | 1182670 | BBA | 解码与进度通过，360×640 |
| AI 漫剧 | 1182775 | BBA | 解码与进度通过，360×640 |
| 少儿 | 1182816 | covip | 未通过；解析可返回 HLS，但无视频进度/画面，既有 covip 分片检查返回 HTTP 403 |
| 直播 | 767343 / CCTV1 | dsxzb | 短时解码成功，1280×720；观察到无结束标记的主清单。持续稳定性未通过，独立复查遇到 CDN 证书域名不匹配及不稳定响应；兼容输出复验时亦出现流停滞，已中止该项测试，不计为完整通过 |

以上是有限样例，不代表同一分类全部内容可用。covip 失败保留在测试中，默认全矩阵会报告该失败；可用 ORIGINAL_TEST_CATEGORIES 选择已知可用样例做回归，不把跳过项计为通过。

33 项单元/界面测试已通过。七个点播样例解码通过；少儿失败和直播停滞单独记录，不计入通过数。

## 模拟器与本地账号验收

- 画中画：系统实际进入 pinned 模式，固定媒体的小窗内部彩色像素比例为 50.99%，视频画面可见，进度持续增加，恢复完整页面后控件恢复。截屏驱动只操作同一个独立测试 App。
- 虚拟电视：真实发送 SSDP M-SEARCH、接收重复响应并去重、读取设备 XML、解析 URLBase 与相对控制路径、识别 AVTransport:2、发送 SetAVTransportURI/Play/Pause/Stop。只验证协议与客户端发现链路，未验证实体电视的媒体解码。
- 虚拟账号：注册密码确认、注册后登录、原生 Keystore 加密会话、资料编辑后持久保存、错误旧密码拒绝、改密成功清理会话、新密码重新登录。
- 评论：分页、发送、回复、删除、举报确认；一次 HTTP 503 后保留草稿，重试成功后清空草稿。所有写入均在本机模拟服务。
- 云端片库与弹幕：本地模拟服务中的收藏/历史上传、进度恢复、弹幕显示与发送。
- 播放/缓存：MP4、HLS、AES-128 点播下载与离线播放回归。

## 复现

准备媒体及本地服务见 [README.md](README.md)。画中画截图驱动需要 Python + Pillow，执行：

    node verification/run-pip-acceptance.cjs /path/to/flutter /path/to/adb emulator-5554 /path/to/python

输出截图与状态仅保存在被忽略的 verification/.fixtures/ 下。固定 bee 媒体的彩色像素比例用于拦截黑屏，不适用于任意影片的通用画面判断。

    flutter test integration_test/dlna_discovery_test.dart -d emulator-5554
    flutter test integration_test/account_edges_test.dart -d emulator-5554 --dart-define-from-file=.local/original-defines.json
    flutter test integration_test/original_matrix_test.dart -d emulator-5554 --dart-define-from-file=.local/original-defines.json --dart-define=LIVE_ORIGINAL_TEST=true --dart-define=ORIGINAL_TEST_CATEGORIES=电影基准,电影,剧集,综艺,动漫,短剧,AI漫剧

直播测试需额外显式设置 LIVE_STREAM_TEST=true。它独立于点播回归运行，当前已知不稳定，不应计为通过。

dev.4 正式签名包另已通过签名检查、安装、冷启动、直链媒体实际画面、小窗实际画面和返回页面检查。签名沿用既有独立清影证书。

## 仍待验收

真实账号服务端登录/注册/改密及发布操作、实体电视与不同真机的画面和声音、更多影片线路、直播长时间稳定性。直播缓存、DRM/SAMPLE-AES、字节范围 HLS 和加密 fMP4 仍不支持。本轮不能作为与原 APK 全功能一致性的最终验收。
