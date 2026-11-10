# 2026-11-10 闲鱼操作补齐与完整验证

用户要求再次对照原项目检查闲鱼模块，继续完善并跑完整验证，界面由用户检查。

## 对照范围与发现

基准为本机 `ai-goofish-monitor` 的提交 `77f8d75869acd65f9dba72731b95c7c49ea67bdf`。重新检查 views、业务组件、composable、API 客户端及管理路由。没有获取远端新版本、更新原项目依赖或修改原项目代码/配置。

管理路由共 41 个 HTTP 操作，覆盖 accounts、dashboard、login_state、logs、prompts、results、settings、tasks；另有 `/ws`。任务详情 GET 的内容已包含在任务列表响应，桌面不另发重复详情请求；其余业务操作仍按现有对照表提供入口。浏览器登录、静态页面与实时推送机制不作为新增桌面 API。

本次找到并补齐：

| 原项目证据 | 原桌面缺口 | 本次实现 |
|---|---|---|
| `components/layout/DashboardTaskSearch.vue`：按名称/关键词/需求/地区搜索，前 6 条、方向键/Enter 导航 | 缺少跨页面快速查找入口 | 闲鱼工作区顶部「查找任务」，非模态窗口；输入仅在内存筛选，显示匹配总数与前 6 条。Enter/双击打开，Escape 关闭；打开前只读复核目标存在，切换其他任务前确认未保存编辑，同一任务保留草稿 |
| `views/LogsView.vue`：自动刷新和自动滚动独立开关，历史前插补偿视口，任务选择保留/优先运行中 | 每次增量更新强制滚到底部；重读任务列表总选首项；空列表残留旧日志 | 独立自动滚动开关，关闭后增量与手动刷新保留阅读位置，前插历史保留正文锚点；按 ID 保留选择，无选择时优先运行中任务，空列表清空旧文本与游标 |
| `components/settings/NotificationSettingsPanel.vue` 与 `api/settings.ts`：各渠道独立反馈测试成败 | 只有汇总成功/失败，无法知道失败渠道 | 固定中文渠道名称逐项展示，保留最近一次报告；新请求和连接失败替换旧成功状态。严格检查布尔结果和单渠道匹配，不回显原始 label/message/额外字段 |

另外修正模型测试把字符串 `success` 当真值的分支，只接受 `success: true`。日志响应元数据先验证再替换正文，读取新任务失败不提交新游标，避免内容与任务归属错配。

原项目「刷新标准」实际通过 PATCH description 实现，路由仅在需求改变或切换 AI 模式时重生成；桌面已有对应保存行为及费用确认，没有另造不受原服务支持的强制重生成动作。任务、账号、结果标记、导出、筛选、价格、提示词、轮换与生成进度的既有入口继续由完整回归覆盖。

## 实现边界

- 不新增依赖、下载或持久化。查找词、滚动偏好、测试报告只在内存中，退出不保存；未扩展浏览记忆白名单或备份格式。
- 查找使用现有本机任务/账号 GET，输入时不发请求，真正打开前再读取复核；不创建、保存、启用、启动或停止任务。取消切换、目标已删除、请求失败或关闭查找窗口均保留当前草稿。
- 查找窗口读取时使用任务快照，关闭重开可刷新，原 WebSocket 搜索同步仍是保留差异。回包关闭窗口后不导航，不访问已销毁控件。
- 通知仍需原有显式外部测试确认，不自动重试或自动保存；报告只使用固定渠道名及严格布尔结果。空结果、未知渠道、格式错误和单渠道错配均不报成功。成功仅表示原接口反馈，不代表真实设备送达验收。
- 日志只调用现有本机读取接口；关闭自动滚动不关闭自动刷新。超过既有约 20 万字符上限仍裁掉旧内容，已被裁掉的阅读位置无法保留；没有扩展无限日志存储。
- 图片白名单、显式加载确认、受限静态 WebP 预览、系统修复备份与干跑边界均沿用。

## 自动验证

工作目录 `D:\workspace\ChatGPT_workspace\GameFixKit`，Python 3.13.3，`PYTHONUTF8=1`、`PYTHONDONTWRITEBYTECODE=1`，隔离临时 GAMEFIX_HOME。Tk 与原生 WebP 回归在沙箱外以当前用户权限运行；业务 API 与图片网络均模拟，HTTP 自检仅使用本机回环。

| 命令 | 结果 |
|---|---|
| `python -m unittest discover -s tests -v` | 329/329，46.885 秒，无跳过，0 Tcl 后台回调错误 |
| `python -m gamefixkit selftest` | rc=0，9/9 |
| `python -m gamefixkit scan` | rc=0 |
| `python -m gamefixkit scan --json` | rc=0，113 findings / 4 games，0 detect-error |
| `python -m gamefixkit plan --json` | rc=0，49 项计划 |
| `python -m gamefixkit repair proxy-reset --dry-run --yes` | rc=0，独立 HOME 未创建 |
| `python -m gamefixkit repair game-boost --dry-run --yes` | rc=0，独立 HOME 未创建 |
| `python -m gamefixkit gui --smoke` | rc=0 |
| `git diff --check` | rc=0 |

新增 13 个测试：2 个纯结果格式验证，5 个查找流程测试，2 个通知/模型反馈测试，3 个日志阅读与选择测试，1 个查找窗口布局测试。覆盖字段搜索/大小写/空结果/前 6 条、真实 Entry 方向键与 Enter 绑定、只读请求、窗口复用、草稿保护/取消、同任务草稿、目标删除、重复 ID 拒绝、请求失败和提前关闭；覆盖通知部分成败、过滤自由文本、空/未知/异常结果、响应错配、取消零请求、失败不保留旧成功、切页保留报告；覆盖日志视口锚点、手动刷新、自动滚动恢复、任务 ID 重排、优先运行中任务、空列表清理和异常元数据不改正文。

扩展原生布局回归，在主窗口 1000×680、1280×820 及查找窗口 640×440、480×360 下核对控件几何；通知报告使用七渠道均失败的长文本。未进行截图/电脑控制或视觉验收。

JSON 顶层仍为 app/system/findings/games，finding 字段仍为 category/code/detail/evidence/repair_id/status/title。干跑前后 Internet Settings 与 Connections 全值快照一致；完整验证前后 HKCU `Software\GameFixKit\selftest` 的 Probe/Probe2 恢复。闲鱼端 `.env`、`config.json`、`docker-compose.yaml`、`data/app.sqlite3` 四文件 SHA-256 一致，不记录凭据或具体哈希。

完整输出及 summary.json 位于 `C:\Users\EDY\AppData\Local\Temp\gamefixkit-workflow-parity-20261110-wwnq3l_q`，临时文件可能被清理。

## 仍保留与未验收

仍不移植网页登录/移动布局/多语言、自动远程图片、动图播放和原图交互；WebSocket 实时更新采用活动页面轮询和显式复核替代。桌面保留中文本机工作台的呈现与安全差异，不宣称网页逐项复刻。

未进行真实闲鱼登录/采集、外部模型推理、通知发送或图片 CDN 请求；未执行真实系统修复、安装或重启，未做跨 Windows 版本实测。界面和实际业务效果由用户检查。本记录对应本地开发验证；验证完成后，用户另要求将改动与本记录提交、推送到 GitHub，并启动新版 GUI。
