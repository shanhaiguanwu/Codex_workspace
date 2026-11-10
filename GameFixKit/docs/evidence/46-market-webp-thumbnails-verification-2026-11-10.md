# 2026-11-10 WebP 预览与商品列表缩略图验证

用户要求补齐 WebP 图片预览和商品列表缩略图，保留来源白名单和显式加载确认，完成完整验证；界面由用户检查。验证完成后，用户另要求将改动和本记录提交、推送到 GitHub，并启动新版 GUI。

## 实现范围

- `media.py` 接受 `image/webp`，先验证 RIFF 总长度、块边界及 VP8/VP8L/VP8X 尺寸，再用固定 System32 `mswebp.dll` 的微软 WebP 解码类读取内存流；WIC 缩放和格式转换使用固定系统工厂。解码前初始化当前线程的 Windows Runtime，成功初始化与反初始化配对，释放所有 COM 引用。无第三方依赖、解码组件下载、注册表注册或子进程。
- JPEG/PNG/GIF/BMP 沿用 GDI+ 与禁用外部编解码器的路径。所有格式仍受单张 8 MB、2000 万像素限制；预览最长边 512 像素，列表图 48 像素，透明区域合成白底。不播放动画或提供原图保存。
- 列表新增图片列和「加载本页缩略图」，优先使用允许来源的商品主图，否则取图片列表首个允许地址。批次确认说明实际来源与数量，只授权本次冻结的最多 20 个去重地址，不携带登录态、不继承环境代理、不跟随重定向。
- 在后台逐张读取，主线程更新 Tk 图片，保留文字状态。可取消后续请求；关闭面板同样停止后续请求，已经在途的单次请求结束后停止。单图失败不终止其他已确认图片，重试只读取尚未成功的图片，不回显原始异常。
- 仅保留当前页的图片对象，相同地址在刷新时复用。翻页、筛选、选择、自动刷新、重启不隐式加载；变化后的地址须再次确认。异步结果按图片地址匹配当前行，不按旧行号挂图。没有新增图片或授权的持久化路径。

## 自动验证

工作目录 `D:\workspace\ChatGPT_workspace\GameFixKit`，Python 3.13.3，`PYTHONUTF8=1`、`PYTHONDONTWRITEBYTECODE=1`，隔离临时 GAMEFIX_HOME。Windows 系统 WebP 解码器和 Tk 初始化在沙箱外以当前用户权限运行；业务 API 与外部图片网络全部模拟，既有 HTTP 自检仅用本机回环。

| 命令 | 结果 |
|---|---|
| `python -m unittest discover -s tests -v` | 316/316，41.299 秒，无跳过，0 Tcl 后台回调错误 |
| `python -m gamefixkit selftest` | rc=0，9/9 |
| `python -m gamefixkit scan` | rc=0 |
| `python -m gamefixkit scan --json` | rc=0，113 findings / 4 games，0 detect-error |
| `python -m gamefixkit plan --json` | rc=0，49 项计划 |
| `python -m gamefixkit repair proxy-reset --dry-run --yes` | rc=0，独立 HOME 未创建 |
| `python -m gamefixkit repair game-boost --dry-run --yes` | rc=0，独立 HOME 未创建 |
| `python -m gamefixkit gui --smoke` | rc=0 |
| `git diff --check` | rc=0 |

新增 12 个测试：

- 5 个媒体测试覆盖实际系统解码的有损 VP8、无损 VP8L、扩展 VP8X、透明/半透明像素与白底、1024×512 缩至 48×24、缺失解码器的可操作提示、错误长度/超大尺寸在加载 DLL 前拒绝、WebP MIME 与白名单不放宽、缩略图尺寸参数边界。
- 7 个闲鱼 UI 测试覆盖 WebP 实际预览、本页确认和取消确认、去重与缓存释放、单图失败隔离及重试、取消后续请求、过期异步结果不挂到其他行、白名单与 20 图上限、图片地址变化与翻页零隐式请求、关闭面板停止剩余请求。
- 原生布局测试增加缩略图按钮，在 1280×820 与 1000×680 下均可见、未裁切；仅做几何断言，视觉验收由用户完成。

JSON 顶层仍为 app/system/findings/games，finding 字段仍为 category/code/detail/evidence/repair_id/status/title。干跑前后 Internet Settings 与 Connections 全值快照一致；完整验证前后 HKCU `Software\GameFixKit\selftest` 的 Probe/Probe2 恢复。闲鱼端 `.env`、`config.json`、`docker-compose.yaml`、`data/app.sqlite3` 四文件 SHA-256 一致，不记录凭据或具体哈希。

完整输出与 summary.json 位于 `C:\Users\EDY\AppData\Local\Temp\gamefixkit-webp-20261110-ajnd2kls`，临时文件可能被清理。固定样本在测试源码中以内联 Base64 保存；仅生成样本时使用本机已有 ffmpeg，测试及运行时不需要它。

## 参考与限制

接口通过 Context7 的 Win32 文档与微软官方声明核对，WebP 头格式依据 Google 官方规范：

- [微软 IWICBitmapDecoder 与 WebP 解码类](https://learn.microsoft.com/en-us/windows/desktop/api/wincodec/nn-wincodec-iwicbitmapdecoder)
- [微软 RoInitialize / RoUninitialize 配对规则](https://learn.microsoft.com/en-us/windows/win32/api/roapi/nf-roapi-roinitialize)
- [微软 WIC 格式转换](https://learn.microsoft.com/en-us/windows/win32/api/wincodec/nf-wincodec-iwicformatconverter-initialize)与[像素复制](https://learn.microsoft.com/en-us/windows/win32/api/wincodec/nf-wincodec-iwicbitmapsource-copypixels)
- [Google WebP 容器规范](https://developers.google.com/speed/webp/docs/riff_container)

未访问真实图片 CDN、闲鱼、外部模型或通知，没有执行真实系统修复、安装或电脑控制。未做跨 Windows 版本兼容实测；WebP 依赖可用的系统解码器，不可用时保留原页入口。没有移植自动远程图片、动画播放或原图交互，批次取消不强制中断已经在途的请求。
