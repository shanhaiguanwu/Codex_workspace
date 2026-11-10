# 2026-11-10 本地单张图像识别与图文分析

用户要求继续开发本地分析并接入图片识别。沿用此前的手动确认、原分析保留、云端配置隔离和完整验证要求；界面由用户检查。

## 使用与实现

选品结果选中商品，打开「本地商品分析」。文字分析保留；如需图片，在「商品图片」页选择候选，点击「加载所选图片」并确认来源，核对预览，再点击「图文分析」并确认向当前本地模型发送。图文需要支持图片输入及结构化输出的视觉模型，原有连接测试只验证简单文字请求。

- 一次分析一张已加载的商品图，加载并不推理；打开图片页、选候选不下载。没有允许来源图片时可继续文字分析，不新增任意 URL 输入或本地文件导入。
- 图片候选逻辑移到 `media.product_images`，shopping 保留同名导入，图片窗口、列表缩略图和本地分析共用原去重/白名单/32 候选边界，无重复规则或放宽来源。
- 源图读取仍只允许两个固定阿里 HTTPS CDN、不带登录态/密钥、不继承环境代理、不跟随重定向，每张最多 8 MB/2000 万像素。复用固定系统 GDI+/WIC 静态解码，得到最长边不超过 512 像素的 RGB 预览，透明区域合成白底。
- 预览和模型使用相同像素，标准库重新生成 PNG，仅含 IHDR/IDAT/IEND，去掉源图片元数据，单 PNG 最多 1 MB。图文用户消息使用 text + image_url 内容数组，但 image_url 是 `data:image/png;base64,...`，不是外部图片地址，模型无需访问 CDN。
- 文字模式始终不带图片，即使窗口已加载图片；模型列表读取和连接测试也不发送图片。文字/测试请求仍限 64 KB，只有明确图文请求限 2 MB；模型回包仍限 256 KB，其他结构、时限和回环约束不变。
- 图文提示词要求区分文字/图片依据，看不清时明确说明，不猜小字、型号、隐蔽维修或声称鉴定真伪。结果沿用推荐/不推荐/待确认、理由、风险、逐项依据、待确认问题的结构化校验，标注实际模式、图片序号/来源主机/尺寸。
- 换图/移除清空旧像素，过期图片回包丢弃；本地分析与原分析仍分开，原记录不回写、不通知、不改云端配置。商品选择或自动刷新不改变已打开窗口的冻结对象，图片和结果仅存当前窗口，配置存储格式和回滚未变。
- 模型不支持图片、结构化响应不合格或请求失败均显示未完成，不报不推荐，不自动退回文字或云端。模型请求仍可停止等待；图片加载沿用既有 gallery 请求，不提供中断在途下载，加载时停止按钮禁用，关闭窗口后丢弃回包且不推理。这一限制有 shortcut 注释。

窗口默认 760×680、最小 560×640，图片预览按实际空间缩放；底部独立的文字/图文按钮让发送内容可见、可控。首次仅做受限商品单图，未扩展多图、原图放大、动画播放、截图/文件导入、OCR 专用接口或模型安装。

## 自动验证

工作目录 `D:\workspace\ChatGPT_workspace\GameFixKit`，Python 3.13.3，`PYTHONUTF8=1`、`PYTHONDONTWRITEBYTECODE=1`，隔离临时 GAMEFIX_HOME。Tk/WebP 测试在沙箱外以当前用户权限运行；模型使用真实回环 HTTP 模拟服务，图片下载和监控业务使用模拟，解码使用固定本地样本。

| 命令 | 结果 |
|---|---|
| `python -m unittest discover -s tests -v` | 372/372，59.086 秒，无跳过、0 Tcl 后台回调错误、0 ResourceWarning |
| `python -m gamefixkit selftest` | rc=0，9/9 |
| `python -m gamefixkit scan` | rc=0 |
| `python -m gamefixkit scan --json` | rc=0，113 findings / 4 games，0 detect-error |
| `python -m gamefixkit plan --json` | rc=0，49 项计划 |
| `python -m gamefixkit repair proxy-reset --dry-run --yes` | rc=0，独立 HOME 未创建 |
| `python -m gamefixkit repair game-boost --dry-run --yes` | rc=0，独立 HOME 未创建 |
| `python -m gamefixkit gui --smoke` | rc=0 |
| `git diff --check` | rc=0 |

新增 11 个测试：

- 2 个原生图片测试覆盖 PNG/WebP/透明像素转 RGB PNG、预览像素一致、1024×512 缩到 512×256、输出只含三类 PNG 块、损坏内容/异常像素尺寸拒绝。
- 3 个本地协议测试覆盖非 PNG/超大/过大尺寸拒绝、文字与图文请求限额分离、真实回环请求的 data URI 与原 PNG 精确一致、保留文本及结构化约束、不传外部图片 URL、图文可超过旧文字 64 KB 限制、不支持图像时仅一次请求且不降级。
- 5 个 UI 测试覆盖打开/选图/取消/未加载图片零读取或推理、WebP 实际预览与 PNG 缓存、两次确认、图文与文字模式带图差异、原分析与配置不变、换图清像素、下载失败恢复/过滤异常信息、过期回包丢弃、关闭安全、图文失败不报不推荐或自动重试。
- 1 个图片页布局回归验证 512×512 预览可适配 760×680 和 560×640，新增图文按钮纳入原控件几何检查；主窗口 1000×680/1280×820 保持通过。没有截图或电脑控制，视觉验收由用户完成。

JSON 顶层仍为 app/system/findings/games，finding 字段仍为 category/code/detail/evidence/repair_id/status/title。干跑前后 Internet Settings 与 Connections 全值快照一致；完整验证前后 HKCU `Software\GameFixKit\selftest` 的 Probe/Probe2 恢复。闲鱼端 `.env`、`config.json`、`docker-compose.yaml`、`data/app.sqlite3` 四文件 SHA-256 一致，不记录凭据或具体哈希。

完整输出及 summary.json 位于 `C:\Users\EDY\AppData\Local\Temp\gamefixkit-local-vision-20261110-3rosxsij`，临时文件可能被清理。

## 接口与实际限制

通过 Context7 核对 [Ollama 的兼容接口视觉输入](https://docs.ollama.com/api/openai-compatibility)，采用其 text + image_url data URI 格式；[LM Studio 的兼容聊天接口](https://lmstudio.ai/docs/developer/openai-compat/chat-completions)仍按同一子集接入，具体模型和版本需真实验证。不因文字连接测试通过就宣称已支持视觉。

未安装、启动或连接真实视觉模型，未测试实际速度、显存/内存占用或识别准确率，也未访问真实图片 CDN、闲鱼、云端模型或通知；未执行真实系统修复。512 像素缩图可能使小字和细节不可辨，不能作为成色、真伪或维修鉴定。仍须用户使用实际在本机运行的视觉模型，运行器内部云端转发/日志不由应用保证。本记录对应开发验证；验证完成后，用户另要求将改动与本记录提交、推送到 GitHub。
