# 2026-11-09 闲鱼功能补齐与布局验证

## 恢复范围

恢复上次因会话认证失败而中断的任务：用户要求修复下方操作被挤出窗口的问题，并继续补齐原项目能力；人工界面检查由用户完成。保留已有未提交改动，本次完成全量回归和文档同步。

对照本机引用项目的 `useDashboard.ts`、`TaskForm.vue`、`TaskRegionSelector.vue`、`ResultCard.vue` 以及地区 JSON，不更新或修改该项目部署。基准仍为 MARKET_PARITY 所记录的提交，本次没有重新查询远端版本。

- 布局：选品表格/详情占据可伸缩行，分页、商品动作、文件动作和状态栏保留所需高度；账号、日志、提示词页同步修复工具栏挤压，增加结果表水平滚动，缩小导航垂直间距容纳运行总览。销毁面板时停止进度条，避免残留 Tcl 回调。
- 总览：独立导航、运行与推荐分类统计、任务/结果列表、最近活动、选中结果跳转；刷新后按任务 ID 与文件名保留选择。原任务表仍可显示运行状态与推荐数。
- 优化建议：商品数大于 80 时建议 5 页，否则 4 页；有推荐时建议 1 天内，否则最新，同时选择包邮和个人卖家。只读获取任务与账号，把建议填入未保存表单；确认丢弃编辑可取消，不自动保存、启用或启动。
- 表单：复用监控项目地区文件进行省市区选择，结构与长度校验失败时保留手填；14 个 Cron 预设与原项目一致，仅编辑表单。异步请求期间禁用这些动作。
- 结果名称：尽可能显示关联任务名，显示序号区分重名，内部请求仍使用原文件名；任务元数据接口失败时退回文件名。
- 图片：选择图片不联网，点击加载并确认后才读取所选 URL。仅允许 catalog 中的两个 HTTPS 图片入口，不发送凭据、不跟随重定向。8 MB 响应上限，验证类型/长度，解码前后均限制最多 2000 万像素。使用 Windows 系统 GDI+ 和内存流，关闭外部编解码器，生成最长边 512 像素的静态缩略图；不新增依赖、子进程、文件缓存或图片保存。

系统修复、备份、回滚、CLI 和检测实现未修改。新增外部图片读取边界已同步到 README 与 SECURITY；监控端数据仍由原服务管理。

## 回归覆盖

在原有 183 个测试基础上增加 23 个测试（市场界面 12、结果数据 2、图片读取/原生解码 7、布局 2），并更新受影响的既有断言。

- 总览优化阈值、只读请求、未保存表单与取消操作；刷新保持选择和结果跳转。
- 错误或重复任务 ID、异常账号列表不改变正在编辑的任务。
- 地区文件格式、取消/应用/清除和缺失文件的手动输入保留；定时预设与禁用状态。
- 任务名到文件名映射、重名与元数据接口失败回退。
- 图片窗口打开/取消不请求，确认只请求所选地址；失败恢复且不暴露原始错误，关闭后回包安全处理，缩小时图片适应窗口。
- 来源白名单、HTTPS、凭据/控制字符/端口拒绝、不带凭据或重定向；错误类型/长度/空响应/超限拒绝。
- 本地生成 PNG 的颜色、透明度与缩放；BMP 正向/反向行序；JPEG 图片头尺寸；超大尺寸在加载原生库前拒绝、损坏/未知图片拒绝。
- 真实 Tk 几何断言：1000×680 与 1280×820 下，分页、导出、删除、商品图片入口、原页入口和状态栏在窗口内；各页工具栏与导航在最小窗口内。几何通过不等于人工视觉验收。

## 命令与结果

目录 `D:\workspace\ChatGPT_workspace\GameFixKit`，本机 Python 3.13.3，`PYTHONUTF8=1`、`PYTHONDONTWRITEBYTECODE=1`，`GAMEFIX_HOME` 使用临时目录。

| 命令 | 结果 |
|---|---|
| `python -m unittest discover -s tests -v` | 206/206，27.785 秒，无跳过，0 Tcl 后台回调错误 |
| `python -m gamefixkit selftest` | rc=0，9/9 |
| `python -m gamefixkit scan` | rc=0 |
| `python -m gamefixkit scan --json` | rc=0，112 findings / 4 games，0 detect-error |
| `python -m gamefixkit repair proxy-reset --dry-run --yes` | rc=0，不创建运行目录，代理快照不变 |
| `python -m gamefixkit gui --smoke` | rc=0 |
| `git diff --check` | rc=0 |

机械设计检查 `detect --json gamefixkit/market.py gamefixkit/shopping.py gamefixkit/ui.py gamefixkit/theme.py` 返回 `[]`。设计工具将当前 Tkinter 平台描述识别为网页且提示未配置网页生成方式；本次沿用已存储的桌面规范，未修改无关设计配置。

扫描顶层字段仍为 app/system/findings/games，finding 字段仍为 category/code/detail/evidence/repair_id/status/title。独立干跑前后比较 Internet Settings 与 Connections 全部值；本轮自检前后比较许可的 HKCU 探针 Probe/Probe2，结果均一致。后续命令验证前后，闲鱼端 `.env`、`config.json`、`docker-compose.yaml`、`data/app.sqlite3` 四文件 SHA-256 保持一致，不记录凭据或具体哈希。

完整测试原始输出位于 `%TEMP%\gamefixkit-resume-full-tests.txt`；其余命令输出和 summary.json 位于 `C:\Users\EDY\AppData\Local\Temp\gamefixkit-market-resume-20261109-ma0vvteo`。临时证据可能被系统清理，本文件保留验证结果。

## 限制

未使用电脑控制或执行真实系统修复；未运行真实闲鱼采集、模型推理、通知或图片 CDN 请求。现有验证不能证明真实外部服务、商品数据或端到端业务可用。

图片仍有明确呈现差异：不自动显示列表缩略图，不支持 WebP、其他来源、原图缩放、动图播放或保存；最多提供 32 个去重后的允许来源地址。失败或不支持的图片可到商品原页查看。原生解码依赖 Windows 系统组件，本轮只在当前 Win11 / Python 环境验证。人工视觉检查和其他 DPI/Windows 版本仍待验收。
