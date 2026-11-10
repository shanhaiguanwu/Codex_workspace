# VERIFICATION — 测试与验收证据

## 2026-11-10：本地单张图片识别与图文分析

本地分析入口改为「本地商品分析」，保留文字模式，新增「商品图片」页和独立「图文分析」操作。允许来源商品图须先确认读取并预览，再确认发送给本地视觉模型；一次一张，源图沿用 8 MB/2000 万像素边界，在内存缩到最长边 512 并重编码为无源元数据 PNG，以 data URI 发送。文字模式不带图，失败不自动降级、不回写原分析；无新增依赖或存储字段。

完整 unittest **372/372 通过（59.086 秒，无跳过，0 Tcl 后台回调错误、0 ResourceWarning）**，新增 11 项测试；selftest **9/9**。scan、scan --json、plan --json、proxy-reset 和 game-boost dry-run、gui --smoke 均 rc=0；113 findings / 4 games，0 detect-error，49 项计划，JSON 结构不变。两个干跑 HOME 未创建、代理快照不变、HKCU 探针恢复，闲鱼端四文件 SHA-256 一致。`git diff --check` 通过。

模型协议使用回环模拟服务，图片使用固定内存 PNG/WebP 和原生解码测试；没有真实模型推理、CDN 请求、采集或通知，也未执行真实系统修复，界面由用户检查。详见 [50 号验证记录](evidence/50-local-vision-analysis-verification-2026-11-10.md)。

## 2026-11-10：本地模型列表读取与连接测试

本地分析窗口新增「读取模型」与「测试连接」，均需点击后确认。列表使用 GET 查询服务可见模型，去重/过滤 cloud 名称并填入可编辑下拉框，保留手填值、不自动保存；测试仅发送固定文字检查简单结构化响应，不带商品/选品要求，不改分析页。地址变化清空候选，地址/模型变化使旧测试提示失效，保留停止等待与单在途请求约束。修正 Windows 短连接/缓冲响应取消不稳定的问题。

最终完整 unittest **361/361 通过（55.637 秒，无跳过，0 Tcl 后台回调错误、0 ResourceWarning）**，新增 10 个测试并扩展布局/取消回归；selftest **9/9**。scan、scan --json、plan --json、proxy-reset 和 game-boost dry-run、gui --smoke 全部 rc=0；113 findings / 4 games，0 detect-error，49 项计划，JSON 结构不变。两个干跑 HOME 未创建、代理快照不变、HKCU 探针恢复，闲鱼端四个配置/数据文件 SHA-256 一致。`git diff --check` 通过。

模型请求使用真实回环 HTTP 模拟服务及 UI 模拟回包，未连接或启动真实模型。未执行真实采集、外部通知、图片 CDN 请求或系统修复，界面由用户检查。详见 [49 号验证记录](evidence/49-local-model-list-connection-verification-2026-11-10.md)。

## 2026-11-10：手动本地文字分析与独立配置

选品页新增「本地文字分析」：用户选中商品后，在独立窗口核对文字快照、填写选品要求，确认后调用回环模型接口。单独展示本地结论、依据和风险，保留原分析，不回写、不通知、不看图、不回退云端。配置只保存到独立可回滚记录，不读写原模型设置；打开窗口不发推理请求，支持停止等待和总时限。

最终完整 unittest **351/351 通过（56.472 秒，无跳过，0 Tcl 后台回调错误）**，新增 22 个测试；selftest **9/9**。scan、scan --json、plan --json、proxy-reset 和 game-boost dry-run、gui --smoke 均 rc=0；113 findings / 4 games，0 detect-error，49 项计划，JSON 字段不变。两个干跑 HOME 未创建，代理快照不变，HKCU 探针恢复；闲鱼端四个配置/数据文件 SHA-256 一致。`git diff --check` 通过。

本地请求用真实回环 HTTP 模拟服务验证协议、重定向拒绝、边界、取消和超时，不连接真实模型；配置保存、跨进程恢复、失败保持旧状态及倒序回滚均验证。未进行真实采集、模型推理、通知或图片 CDN 请求，未执行真实系统修复，界面由用户检查。详见 [48 号验证记录](evidence/48-local-text-analysis-verification-2026-11-10.md)。

## 2026-11-10：任务快速查找、日志阅读与通知测试反馈

重新对照本机原项目 `77f8d758` 的页面/组件、composable 与管理路由，补齐跨闲鱼页面的任务快速查找、日志独立自动滚动和逐渠道通知测试结果。查找只读且保护未保存草稿；日志刷新保留选择和阅读锚点，空任务列表清除旧日志；通知结果不回显原始标签/消息，单渠道响应须匹配、成败须为布尔值。模型测试也不再把字符串真值当成功。未新增依赖、持久化、采集或外部测试自动触发。

完整 unittest **329/329 通过（46.885 秒，无跳过，0 Tcl 后台回调错误）**，新增 13 个测试；selftest **9/9**；scan、scan --json、plan --json、proxy-reset 和 game-boost dry-run、gui --smoke 均 rc=0。113 findings / 4 games，0 detect-error，49 项计划，JSON 字段不变。两项干跑 HOME 未创建、代理快照不变；HKCU 探针恢复；闲鱼端四个配置/数据文件 SHA-256 一致。`git diff --check` 通过。

仅按本机同一基准复查，未获取远端新版本；测试为模拟业务与独立 Tk 窗口，不访问真实闲鱼、模型、通知或图片 CDN，不执行真实修复，界面由用户检查。详见 [47 号验证与对照记录](evidence/47-market-search-logs-notifications-verification-2026-11-10.md)。

## 2026-11-10：WebP 预览与商品列表缩略图

补齐 JPEG/PNG/GIF/BMP/WebP 受限预览与本页商品主图缩略图。WebP 使用固定 Windows 系统解码器，验证 RIFF/块边界/尺寸，支持有损、无损和透明图片；没有新增依赖或下载解码组件。列表通过「加载本页缩略图」确认来源与数量，最多读取 20 个去重地址，可取消后续请求；仅内存缓存，翻页、筛选、自动刷新和重启不自动请求图片。来源白名单、无登录态、无重定向、8 MB / 2000 万像素边界保留。

完整 unittest **316/316 通过（41.299 秒，无跳过，0 Tcl 后台回调错误）**，新增 12 个用例并扩展布局断言；selftest **9/9**；scan、scan --json、plan --json、proxy-reset 和 game-boost dry-run、gui --smoke 全部 rc=0。113 findings / 4 games，49 项计划，JSON 结构不变。两个干跑 HOME 未创建，代理快照不变；HKCU 探针恢复，闲鱼端四个配置/数据文件 SHA-256 一致。`git diff --check` 通过。

图片测试使用本地固定 WebP 样本和模拟网络，未访问真实图片 CDN、闲鱼、模型或通知；未执行真实修复，界面由用户检查。系统 WebP 解码器缺失或不可用时提示查看商品原页，不自动安装。详见 [46 号验证记录](evidence/46-market-webp-thumbnails-verification-2026-11-10.md)。

## 2026-11-10：中文详情发布前整合远端更新

推送前发现远端 main 新增两个提交，已将中文详情改动重放到 `ca8b387`，保留页面文件/DNS/桌面配置与 GameBoost 模块及全部历史验证记录。唯一冲突为本文件顶部新增章节，按日期同时保留。整合后完整 unittest **304/304 通过（39.242 秒，无跳过，0 Tcl 后台回调错误）**，selftest **9/9**；scan、scan --json、plan --json、proxy-reset 和 game-boost dry-run、gui --smoke 均 rc=0。113 findings / 4 games、49 项计划，JSON 字段不变；两项干跑 HOME 未创建，代理快照不变，HKCU 探针恢复，闲鱼端四个配置/数据文件哈希一致。未执行真实系统修复或外部业务验证。详见 [45 号发布整合记录](evidence/45-chinese-details-publish-verification-2026-11-10.md)。下方 241 项为整合远端更新之前的功能验证。

## 2026-11-10：商品、卖家与分析记录中文详情

商品详情按商品/卖家/分析/原始分组，显示卖家商品和评价条目、风险/命中词/评分、逐项结论/说明/依据、价格参考与采集状态；保留未知字段和原始值。新增可展开阅读窗口并同步选中记录，同一商品自动刷新时保留详情页和滚动位置。格式化页限制长度/深度并提示，原始页按需完整显示；没有新增请求、依赖或持久化行为。

完整 unittest **241/241 通过（39.564 秒，无跳过，0 Tcl 后台回调错误）**，新增 9 个测试并扩展布局断言；selftest **9/9**；scan、scan --json、proxy-reset dry-run、gui --smoke 全部 rc=0。112 findings / 4 games，0 detect-error，JSON 字段不变。干跑目录未创建、代理快照不变；HKCU 探针恢复；闲鱼端四个配置/数据文件 SHA-256 保持一致。

测试使用模拟商品、卖家、评价与分析记录，不访问真实闲鱼、模型、通知或图片 CDN，不执行真实修复；未使用电脑控制，视觉验收由用户完成。详见 [43 号验证记录](evidence/43-market-chinese-details-verification-2026-11-10.md)。

## 2026-11-09：本地未发布改动同步

当前发布完整unittest **295/295通过（42.550秒）**、selftest **9/9**，scan、scan --json、plan --json、代理及GameBoost干跑、GUI smoke全rc=0。现有49项计划，两个独立干跑HOME未创建。基于0576143发布本地GameBoost与关联测试/文档，保留已发布的配置/选品功能；会话记忆和临时样本排除。详见[44号验收](evidence/44-local-changes-publish-2026-11-09.md)。未执行真实系统修复。

## 2026-11-09：三项配置功能发布验证

合并远程main最新选品更新后，在隔离发布目录完整unittest **282/282通过（42.391秒）**、selftest **9/9**；scan、scan --json、plan --json、代理和三项配置干跑、GUI smoke全部rc=0。当前发布48个计划；四个独立干跑HOME未创建，JSON结构不变。未混入本地未发布game-boost；下方217项是早期开发工作区历史记录，不是此次发布版本测试数。详见[43号发布验证](evidence/43-configuration-publish-2026-11-09.md)。未执行真实系统变更。

## 2026-11-09：页面文件、IPv4 DNS、桌面复制与配置回滚

最终完整unittest **217/217通过（18.363秒）**，selftest **9/9**；scan及scan --json、proxy-reset和三个新计划的dry-run、gui --smoke均rc=0；四个独立干跑GAMEFIX_HOME均未创建，JSON顶层保持app/system/findings/games，本机113 findings、17 games。git diff --check通过。新动作以专用flag+快照摘要+不可被--yes绕过的确认授权，持久记录before后才写；回滚另需flag及确认，冲突/恢复失败保留原记录。页面文件真实只读快照成功，其余系统写入均mock，桌面操作限临时fixture；未执行真实配置修复或重启。细节、命令及范围见[38号验收记录](evidence/38-configuration-integration-2026-11-09.md)，不可据此宣称真实跨重启运行态已验收。

## 2026-11-08：GameBoost 套餐接入

从桌面 `GameBoost.bat` 提炼为组合计划 `game-boost`（现有 **46** 个计划：8 项基础/电源 + 37 项设置 + 1 个组合）。完整 unittest **167/167 通过（16.982 秒）**；selftest **9/9**；scan、scan --json、`plan --json`（46 项）、`repair game-boost --dry-run --yes`、`repair proxy-reset --dry-run --yes`、`gui --smoke` 全部 rc=0。JSON 顶层仍为 app/system/findings/games，本机 **113 findings / 17 games**；三个独立干跑的 GAMEFIX_HOME 执行后均不存在。

与 .bat 的安全差异：不调用 `Checkpoint-Computer` 创建还原点、不生成 `undo.bat`/`.reg`、不执行 `reg import` 或任何脚本；只把 4 个目标收敛为「已存在且类型为 REG_DWORD」的值，逐项先记录 `backup.db` 再写入、写后复核，缺失/类型不符跳过而不创建。电源沿用既有 power_scheme 备份与复核流程。HAGS（`HKLM\...\GraphicsDrivers\HwSchMode=2`）需管理员且重启才生效，标记为机器级；「游戏模式」与既有 `setting-gamemodoff` 方向相反，双方 consequence 已互标。

新增 13 个测试（`tests/test_boost.py`）覆盖：白名单/管理员/重启/互斥约束、只读检测仅在有待调整项时给入口、缺失或错误类型不承诺修复、干跑零写盘、先备份后写入与逐条精确回滚（含电源）、全部已满足时跳过、快照不一致拒绝写入、单项写入失败不中断其余目标、电源失败仍继续注册表项、方案 GUID 不可读时不切换。

未执行真实修复：本机四项注册表值恰好已是目标值，dry-run 只预览了电源切换；注册表写入/失败/回滚全部使用 fake registry。GUI「游戏加速」按钮由 smoke 构建覆盖，未自动点按（需真实交互）。记录见 [35号验收记录](evidence/35-game-boost-2026-11-08.md)。


## 2026-11-09：跨重启浏览记忆、总览价格图和活动跳转

结果集、推荐/隐藏筛选和排序复用备份库操作记录持久化，经 `_record()` 保存并支持倒序回滚；启动只读，350 ms 合并写入、正常退出补存，存储失败不影响浏览。总览新增重点结果价格图及展开窗口、可选择活动表和按钮/双击/Enter 跳转，目标存在性检查与价格失败恢复保持只读。同步更新安全边界和剩余差异清单。

完整 unittest **232/232 通过（34.903 秒，无跳过，0 Tcl 后台回调错误）**，新增 12 个测试并扩展既有断言；selftest **9/9**；scan、scan --json、proxy-reset dry-run、gui --smoke 全部 rc=0。112 findings / 4 games，0 detect-error，JSON 字段不变。干跑目录未创建、代理快照不变；HKCU 探针恢复；闲鱼端四个配置/数据文件 SHA-256 保持一致。偏好独立干跑零写入，偏好回滚干跑的数据库原始字节保持一致。

未使用电脑控制，未调用真实采集、模型、通知、图片 CDN 或系统修复；界面由用户检查。详见 [42 号验证记录](evidence/42-market-memory-dashboard-verification-2026-11-09.md)。

## 2026-11-09：闲鱼业务流程复查与运行同步

重新核对本机原项目页面、组合逻辑、REST 路由、任务模型和调度时间字段。补齐任务启用/停用、下次执行时间与倒计时、任务/结果 15 秒只读同步、AI 生成步骤窗口/读取重试和多行屏蔽词。修复独立工作台标签页不自动加载、生成完成覆盖后来草稿，以及设置测试忽略清除选择的问题。兼容原服务省略账号字段会重置账号的行为，所有任务更新显式保留账号策略/路径；普通编辑只提交改过字段。剩余呈现与便捷差异在 MARKET_PARITY 中单列。

完整 unittest **220/220 通过（31.895 秒，无跳过，0 Tcl 后台回调错误）**，新增 14 个测试并扩展既有断言；selftest **9/9**；scan、scan --json、proxy-reset dry-run、gui --smoke 全部 rc=0。112 findings / 4 games，0 detect-error，JSON 字段不变。干跑目录未创建、代理快照不变；HKCU 探针恢复；闲鱼端四个配置/数据文件 SHA-256 保持一致。

沙箱内直接执行布局检查曾因不能初始化 Tcl 失败，按本机权限复跑 4/4 成功；最终完整回归在本机权限下通过，无修改 Python 安装。未运行真实采集、模型、通知、图片 CDN 请求或修复，未使用电脑控制，人工界面检查由用户完成。详见 [41 号验证记录](evidence/41-market-workflow-parity-verification-2026-11-09.md)。

## 2026-11-09：闲鱼布局修复与功能补齐收尾

修复列表挤压底部操作的问题，同时覆盖账号、日志、提示词工具栏和导航。补齐独立运行总览、原规则任务优化建议、地区级联选择、14 个定时预设、结果集任务名称，以及逐张确认的应用内商品图片预览。图片仅从固定官方 CDN 读取并在内存生成缩略图；安全边界与格式限制同步记录在 README、SECURITY 和 MARKET_PARITY。

完整 unittest **206/206 通过（27.785 秒，无跳过，0 Tcl 后台回调错误）**；selftest **9/9**；scan、scan --json、proxy-reset dry-run 和 gui --smoke 均 rc=0。JSON 字段保持不变，112 findings / 4 games，0 detect-error。独立 dry-run 目录未创建，代理快照不变；本轮自检前后的 HKCU 探针恢复，闲鱼端四个配置/数据文件 SHA-256 一致。

验证使用模拟 API、本机回环服务与本地生成图片，未访问真实图片 CDN、闲鱼、模型或通知，也未执行真实修复。自动化几何检查覆盖 1000×680 与 1280×820，人工视觉验收仍由用户完成。详细范围、命令与限制见 [40 号验证记录](evidence/40-market-completion-verification-2026-11-09.md)。

## 2026-11-09：原生价格曲线与中文统计

选品结果页复用原价格接口，在独立标签页绘制均价与中位价曲线，支持点选/键盘日期查看及可展开窗口；原 JSON 统计改为中文。日期按实际间隔定位，缺失价格断线且不补零，单点/全零/无数据有明确表现，切换结果集同步清除主图和展开图。错误响应保留此前有效图表与统计并恢复控件。没有新增依赖、接口、外部请求或写操作。

新增 7 个测试，完整 unittest **183/183 通过（23.581 秒，无跳过，0 Tcl 后台回调错误）**；selftest **9/9**；scan、scan --json、proxy-reset dry-run 和 gui --smoke 均 rc=0。JSON 字段不变，112 findings / 4 games，0 detect-error；独立 dry-run 目录未创建，代理值不变，HKCU 探针恢复，闲鱼端四文件哈希保持一致。

未使用电脑控制或真实采集/模型/通知，人工视觉验收仍由用户完成。详细命令、边界及结果见 [39 号验证记录](evidence/39-price-curve-verification-2026-11-09.md)。

## 2026-11-09：环境体检日志阅读空间修复

用户截图中的日志只剩一行，布局回归确认原正文高度仅约 21 像素。改用支持窗格最小高度的原生分隔控件，日志保留至少 160 像素、默认请求 8 行，字体从 9 点增至 10 点；检测列表同步降低默认请求高度，仍支持拖动分隔条和滚动。

新增两个真实 Tk 布局回归：1280×820 → 1000×680 → 1280×820 缩放时日志至少显示 6 行且列表仍有多行空间；将分隔条移至最下方时日志不能被压成一行。旧版本回归失败，修复后通过。完整 unittest **176/176 通过（22.893 秒，无跳过，0 Tcl 后台回调错误）**；selftest **9/9**；scan、scan --json、proxy-reset dry-run 和 gui --smoke 均 rc=0，JSON 字段不变。

未使用电脑控制；自动化几何断言不代替人工视觉验收。无真实修复或闲鱼/模型/通知操作；配置与数据库保持不变。详细结果见 [38 号验证记录](evidence/38-environment-log-layout-2026-11-09.md)。

## 2026-11-09：原项目业务接口对齐与新增管理操作

补齐结果排序、整份筛选导出与原始 JSONL、结果集删除、价格趋势、完整商品/卖家记录、账号 JSON 编辑与默认登录态、账号到任务/任务到结果导航、配置状态、通知分渠道测试、概况轮询、增量日志与清空。编辑已有 AI 任务增加费用确认和 180 秒等待，所有删除操作说明不可撤销；远端 CSV 也进行公式转义，文件替换失败保留原文件。完整业务对照及原生呈现差异见 [MARKET_PARITY](MARKET_PARITY.md)。

最终完整 unittest **174/174 通过（22.316 秒，无跳过，0 Tcl 后台回调错误）**；selftest **9/9**；scan、scan --json、proxy-reset dry-run、gui --smoke 均 rc=0。112 findings / 4 games，0 detect-error，JSON 字段不变。dry-run 不创建运行目录且代理快照不变；HKCU 探针恢复；闲鱼端四个配置/数据文件 SHA-256 保持一致。

新增功能共增加 15 个测试，另扩展原有 fixture；覆盖确认取消、敏感内容编辑、API 参数、CSV 公式及原子替换、自动刷新清理和错误恢复。未使用电脑控制，人工界面检查仍由用户完成；未运行真实闲鱼采集、模型或通知。命令、结果和限制见 [37 号验收记录](evidence/37-market-parity-verification-2026-11-09.md)。

## 2026-11-09：闲鱼任务与运行状态总览

在现有监控任务页接入只读 `GET /api/dashboard/summary`，显示运行中/已启用任务数、结果集、累计商品、推荐数量、最近采集时间与最近活动。「刷新状态」保留未保存编辑，只更新概况和任务列表运行状态；读取失败或响应格式不兼容时保留旧数据并标明可能过期，旧版服务缺少概况接口时仍可编辑任务。

完整 unittest **159/159 通过（16.641 秒，无跳过）**；selftest **9/9**；scan、scan --json、proxy-reset dry-run、gui --smoke 均 rc=0。JSON 顶层与 finding 字段不变，112 findings / 4 games，0 detect-error。独立 dry-run 运行目录未创建，代理与 Connections 注册表快照不变，许可 HKCU 探针恢复原值。闲鱼端 `.env`、`config.json`、`docker-compose.yaml`、`data/app.sqlite3` 四文件 SHA-256 前后一致。

上游 `Usagi-org/ai-goofish-monitor` 的 master 经 GitHub 检查仍为 `77f8d75`，与本机一致，未覆盖本地部署配置。按用户要求，本轮未使用电脑控制，界面视觉验收由用户完成。命令、回归覆盖、上游核对与限制见 [36 号验证记录](evidence/36-market-overview-verification-2026-11-09.md)。

## 2026-11-09：GUI 测试初始化失败后的清理与本机复验

修复 `MarketWindowTests.setUp` 在 Tk 初始化失败时泄漏 mock 的问题：用 unittest 的 `enterContext` 注册 patch 清理，创建根窗口后立即注册销毁回调。新增回归先模拟 Tcl 初始化失败，再确认两个 request 和确认对话框恢复原对象；修复前该回归失败，修复后通过。

默认沙箱无法初始化本机 Tcl，也拒绝 HKCU 探针写入；在正常本机权限下 GUI smoke 和注册表自检均通过，无需修改 Python 安装或 GUI 启动代码。完整 unittest **155/155 通过（14.339 秒）**，selftest **9/9**，scan、scan --json、proxy-reset dry-run、gui --smoke 均 rc=0。JSON 顶层与 finding 字段保持原结构，112 findings / 4 games；独立 dry-run 目录未创建，代理与 Connections 注册表快照不变。

命令、失败原因和范围见 [35 号验证记录](evidence/35-test-cleanup-verification-2026-11-09.md)。未执行真实系统修复或修改安全边界。

## 2026-11-08：剩余隐私动作与写入/回滚复核

该轮45个计划（37项设置）。完整unittest **154/154通过（16.546秒）**；selftest **9/9**；scan、scan --json、proxy-reset及两项新增设置的dry-run、gui --smoke均rc=0。JSON顶层仍为app/system/findings/games，本机112 findings、17 games。三个独立干跑GAMEFIX_HOME均未创建。新增测试覆盖静默写入未生效、类型读回不一致、回滚失败保留可重试状态，以及两个隐私动作的真实参数/权限/错误类型拒绝；全部37项设置继续由参数化测试覆盖备份先于写入和精确回滚。

没有执行真实修复或HKLM写入；自检只使用并恢复许可HKCU探针。分析与范围：[32页面文件](evidence/32-pagefile-safety-analysis-2026-11-08.md)、[33隐私动作](evidence/33-privacy-actions-analysis-2026-11-08.md)、[34实现记录](evidence/34-remaining-actions-implementation-2026-11-08.md)。

## 2026-11-08：接入 REA 已确认的安全动作

新增高性能电源切换与6个独立设置计划，现有43个计划（8项基础/电源、35项设置）。最终完整 unittest **151/151通过（16.490秒）**，selftest **9/9**；scan、scan --json、代理干跑、电源干跑、GUI smoke 全部 rc=0。JSON 顶层仍为 app/system/findings/games，本机111 findings、17 games。两个干跑使用独立不存在的 GAMEFIX_HOME，执行后目录仍不存在。

新增电源测试覆盖持久备份先于写入、原GUID精确回滚、失败/复核不一致保留备份、未知状态拒绝切换、已满足跳过、备份失败阻止切换、回滚预览及失败状态、扫描入口。原有设置参数化测试覆盖全部35项的干跑、先备份和精确类型回滚，包括新增 REG_SZ。未执行真实电源切换、HKLM写入或任何修复；自检仅使用许可的HKCU探针并恢复。范围、命令与限制见 [31号验收记录](evidence/31-rea-actions-implementation-2026-11-08.md)。

## 2026-11-05：统一桌面工作台重设计

按照用户确认的方向，环境体检与闲鱼选品并列进入同一个浅色 Windows 主窗口。
Windows Python 3.13.3 下，完整 unittest **142/142 通过（13.590 秒）**，
selftest **9/9**；scan、scan --json、代理 dry-run 和 GUI smoke 全部 rc=0。
JSON 字段保持一致，108 findings / 4 games，0 detect-error；
独立 dry-run 的临时 GAMEFIX_HOME 未创建。

新增交互测试覆盖主窗口嵌入两个工作区、跨页面保留未保存修改、
退出与丢弃编辑可取消、请求期间编辑控件禁用后恢复、
加载中切换页面后的自动读取，以及导航注册与页面清单一致。
启动服务进程后需要真实 API 响应才显示已连接，相关回归检查通过。
主窗口销毁时取消轮询回调，当前完整回归没有遗留 Tcl 回调报错。
监控端四个配置与数据文件校验值保持一致。

第一轮任务页面已查看；电脑控制随后收到 Esc 停止信号，
用户明确选择“先完成代码测试，稍后由我查看界面”。
最终视觉验收和基于最终截图的 finish review 尚未进行，
代码测试通过不等于视觉验收通过。
记录见 [重设计验证](evidence/20-desktop-redesign-2026-11-05.md)。

## 2026-11-05：软件内闲鱼选品工作台

Windows Python 3.13.3 下，完整 unittest **138/138 通过（12.378 秒）**，
selftest **9/9**，scan、scan --json、代理 dry-run 和 GUI smoke 全部 rc=0。
JSON 顶层和 finding 字段结构一致，108 findings / 4 games，无 detect-error。
独立 dry-run 临时目录执行后仍不存在。

工作台测试覆盖任务增删改与启停、AI 异步生成状态、生成后恢复用户选择的启用状态与
Cron、登录态导入、密钥保留/显式清除、日志/提示词、结果分页与状态标记、
出错后的按钮恢复和窗口关闭，以及固定回环服务启动参数。
HTTP 写请求另用本机回环测试服务验证 UTF-8 JSON 与 202 响应。
CSV 导出检查了原子替换失败时保留原文件、临时文件清理和公式转义。

原生任务页面已显示并检查排版；后续电脑控制被 Esc 停止，其他页面的交互通过自动化测试验证。
impeccable detect 返回空列表。原生默认沙箱无法读取本机 Tcl 安装文件，
GUI 验证通过 context-mode 的本机执行环境完成。
本机监控端 .env、config.json、docker-compose.yaml 和 app.sqlite3 的校验值保持一致。
未执行真实闲鱼任务、模型/通知外部调用或系统修复。
详细范围见 [工作台验证记录](evidence/19-monitor-workbench-2026-11-05.md)。

## 2026-11-04 第二轮：剩余写动作

六个新增 setting 计划接入备份/回滚后，完整 unittest **124/124 通过（10.922 秒）**，selftest **9/9**；scan、scan --json、代理 dry-run、GUI smoke 全部 rc=0，JSON 字段保持原结构，108 findings/16 games，无 detect-error。测试覆盖所有 29 个设置的主动差异干跑、备份先于写入、精确类型/字节回滚、快照失效拒绝写入、HKLM 未提权拒绝操作、二进制类型/长度检查与 JSON 序列化。没有执行真实系统修复。

本轮 REA 与 Lua 调用参数证据见 [16-lua-action-verification](evidence/16-lua-action-verification-2026-11-04.md)，动作范围见 [17-action-scope](evidence/17-action-scope-2026-11-04.json)，执行记录见 [18-action-verification](evidence/18-action-verification-2026-11-04.md)。只读项不计作修复；涉及目标 Explorer 重启的项仅计部分写动作。

## 2026-11-04 上传前最终验收

新增本地 DLL 架构线索、CLR/AnyCPU 不确定性、64 个本地 DLL 总限额与缓存、自动发现拒绝 UNC，以及无 Content-Length 下载流量上限/临时文件清理后，完整测试 **122/122 通过（11.403 秒）**、selftest **9/9**，scan JSON、代理干跑、GUI smoke 均 rc=0。JSON 结构不变，107 findings/16 games，无 detect-error。新增系统写路径仍使用 mock；未执行真实修复。历史测试数量保留如下。

> 全部证据在 `docs/evidence/`；命令均可复跑。测试环境：Windows 11（10.0.26300，26H2）、Python 3.13.5、**非管理员**会话。
> 运行时目录用临时 `GAMEFIX_HOME` 隔离，不污染真实 `%LOCALAPPDATA%\GameFixKit`。

## 2026-11-03：REA 对齐复核与 dry-run 回归

### 后续功能扩展的最终回归

- **114/114 unittest 通过（10.802 秒）**，selftest **9/9**；没有 skip 掩盖失败。新增覆盖运行环境、PAC/连接结构/代理下载、设置备份回滚、游戏 PE/目录限额/发现、CLI 和高风险保护。
- 指定 Python 3.13，设置 `PYTHONUTF8=1` / `PYTHONDONTWRITEBYTECODE=1` / 临时 `GAMEFIX_HOME`，通过 context-mode 的测试执行环境运行。`scan` / `scan --json` / `proxy-reset --dry-run --yes` / `gui --smoke` 全部 rc=0；真实只读 JSON 为 **107 findings / 16 games**，无 detect-error；顶层及 finding 字段不变。不同权限环境能读到的注册项/游戏数可能不同。
- 独立全新 GAMEFIX_HOME 的代理干跑与 game-check 均 rc=0，目录仍不存在。23 个新增设置 plan 各有主动差异 dry-run、备份先于写入、精确回滚测试；WinINET 默认/旧连接的每个字节除标志外保持，宽字符 hosts 拒绝修改。
- `net-reset --yes` 必须保留二次确认；无法读取/保存重置前目录则不执行 reset。新增 tests 用 mock，仅 fixtures/HKCU 探针和回环 HTTP 有真实允许副作用。
- 受限 shell 测试曾因 **WinError 5 / 10013** 阻止 HKCU 探针和回环连接而失败（并非跳过）；原始失败记录保留在 `evidence/11-alignment-verification-2026-11-03.json`。随后的完整通过结果见 [最终回归摘要](evidence/13-final-alignment-verification-2026-11-03.md)。
- 当前功能边界与未完成项见 [ALIGNMENT_STATUS](ALIGNMENT_STATUS.md)。测试全绿不代表未解密载荷、远端规则或真实系统修复已验证。

- 功能证据与差距见 [REPAIRMASTER_PARITY.md](REPAIRMASTER_PARITY.md)；按用户要求排除外接设备/打印机，未执行目标程序或真实修复。
- 本轮发现旧“零写盘”证据只断言 `backup.db` 不存在，未覆盖日志/缓存目录；不能据旧证据证明完全零写盘。现已修复 Executor 日志、安装器缓存路径、网络/hosts 预览路径、回滚 DB 和 CLI 回滚列表预览。
- `core.app_home/app_paths/backup_db_path(create=False)` 只解析路径；dry-run 日志只输出控制台且不向文件 logger 传播；回滚预览用 SQLite `mode=ro`，不存在 DB 时不创建；安装包预览不启动验签子进程。
- 新增 `tests/test_dry_run.py` 4 个回归：7 个计划（网络重置带显式授权参数，系统执行全 mock）、现有离线包预览、不存在 DB 的回滚/列表、已有 DB 的回滚/列表；断言目录不存在或全部文件字节不变、无下载/命令执行、hosts fixture 不变。
- 完整 unittest **42/42 通过**；selftest **9/9**；scan、proxy-reset dry-run、GUI smoke 均 rc=0。scan JSON 顶层仍为 `app/findings/games/system`，finding 字段仍为 `category/code/detail/evidence/repair_id/status/title`，本机 23 findings / 13 games。
- 独立 CLI 子进程在全新不存在的 `GAMEFIX_HOME` 执行 `repair proxy-reset --dry-run --yes`，rc=0，目录执行后仍不存在。
- `git diff --check` 通过。无新增依赖，无真实安装/网络重置/服务写入。实际系统修复效果不在本轮验收范围。

命令、环境和结果汇总：[evidence/09-parity-verification-2026-11-03.md](evidence/09-parity-verification-2026-11-03.md)。以下 §1–§7 保留初版历史记录，38 项测试数量是当时结果。

## 1. 测试矩阵（38 个 unittest + 9 项自检）

| # | 类型 | 命令 | 结果 | 证据 |
|---|---|---|---|---|
| 1 | 单元/集成 | `python -m unittest discover -s tests -v` | **Ran 38 tests — OK** | `evidence/06-unittest.txt` |
| 2 | 自检 | `python -m gamefixkit selftest` | **9/9 PASS** | `evidence/05-selftest.txt` |
| 3 | 真实体检 | `python -m gamefixkit scan` | rc=0；23 findings / 13 games；结论 2 项关注 | `evidence/01-scan.txt` |
| 4 | 游戏库 | `python -m gamefixkit games --json` | rc=0；Steam 13 个（路径存在） | `evidence/02-games.txt` |
| 5 | 修复计划 | `python -m gamefixkit plan` | rc=0；7 个修复项 + 风险/管理员/重启 | `evidence/03-plan.txt` |
| 6 | 干跑 ×7 | `repair <id> --dry-run --yes` | 全部 rc=0；**零写盘**（见 §2） | `evidence/04a~04g` |
| 7 | GUI 冒烟 | `python -m gamefixkit gui --smoke` | rc=0（构造界面→800ms 后自动关闭） | `evidence/07-gui-smoke.txt` |
| 8 | 跨进程持久化 | 见 §3 | 备份记录跨 4 个进程可读、可回滚、状态落盘 | `evidence/08-persistence.txt` |

### 测试覆盖（38 个用例的分布）

- `test_parsers.py`（10）：catalog 不变量、官方 URL、服务白名单、Steam vdf/acf、VC 年份/架构分类（含 2022/v14 新命名）、hosts 异常行（含默认行不误报）、DirectX 覆盖/非覆盖划分、修复别名、未知 id。
- `test_backup_rollback.py`（6）：备份库增查改、注册表快照/恢复、**dry-run 零写盘**、注册表回滚、文件回滚、非 applied 状态拒绝回滚。
- `test_download.py`（4）：回环 HTTP 下载+SHA 校验、SHA 不匹配拒绝、404 抛错、offline-dir 优先。
- `test_repair_exec.py`（4）：**mock 验证安装命令构造**（`vc_redist /install /quiet /norestart`、`directx /c /t: /q` → `DXSETUP.exe /silent`）、已安装时跳过、服务全正常时跳过。
- `test_cli.py`（10）：`--version`、`scan --json`、`plan --json`、`games --json`、dry-run 无写入、未知 id 非 0、net-reset 带 flag 干跑、rollback --list、`selftest --quiet`、GUI smoke。

## 2. dry-run 零写盘（回归重点）

`proxy-reset --dry-run --yes` 前后对 `HKCU\...\Internet Settings\ProxyEnable` 取快照对比：

- 单元测试 `test_dry_run_creates_no_store_and_no_write`：断言值不变 **且** `backup.db` 未创建；
- 设计修正：`Executor` 在 dry-run 下 `store=None`（早期版本会建 DB —— 这是测试发现的缺陷之一，见 §5）；
- `net-reset --dry-run` 同样只打印计划（`04g`）。

## 3. 持久化 / 重启（跨进程）

```
1) 进程A: 写入备份记录（op#1, kind=registry）
2) 进程B: python -m gamefixkit rollback --list   -> 看到 op#1/applied
3) 进程C: python -m gamefixkit rollback --last   -> 回滚成功，状态 rolled_back
4) 进程D: rollback --list                        -> 状态持久化为 rolled_back
```

证据：`evidence/08-persistence.txt`。

## 4. 依赖集成缝隙（契约两侧）

| 缝 | 验证方式 | 结果 |
|---|---|---|
| CLI ↔ core/detect/repair | 子进程真实调用（`test_cli.py`） | rc/JSON 结构一致 |
| repair ↔ BackupStore | `test_repair_exec`（mock run）+ `test_backup_rollback` | 每次写操作先记录；op 数与执行数一致 |
| repair ↔ 注册表 | 快照→改→恢复（`test_registry_snapshot_restore`） | 值可还原，无残留 |
| repair ↔ 子进程 | `core.run` 返回 `CommandResult`；mock 校验参数 | 命令拼接正确 |
| GUI ↔ 核心 | `gui --smoke` 构造/销毁 | 无异常 |
| 下载 ↔ 本地文件 | 回环 HTTP server（非外网） | SHA 一致、失败清理 `.part` |

## 5. 开发过程中"测试发现并修复"的缺陷（留痕）

| # | 缺陷 | 发现方式 | 修复 |
|---|---|---|---|
| 1 | VC++ 2022/v14 被误报缺失（Win11 实际是 `Microsoft Visual C++ 2022 X64 ...` / `v14 ...`） | 用真实卸载项核对，发现扫描结论与事实不符 | 扩充年份正则（`2022`/`v14`），加回归用例 |
| 2 | `d3dcompiler_44..47` 被当成"可由 Jun2010 修复" | 查系统实际 DLL 与 Jun2010 覆盖范围 | 新增 `DIRECTX_NOT_COVERED`，拆成"仅提示" |
| 3 | dry-run 仍创建备份库/记录 | 单元测试断言失败 | dry-run 下 `store=None`、`_record` 不落库 |
| 4 | `_track` 递归调用自己（批量替换引入） | 阅读 diff 时发现 | 改回 `operation_ids.append` |
| 5 | `plan --json` 混入人类可读输出导致 JSON 解析失败 | `test_plan_json` 失败 | 拆成 if/else 两条输出路径 |
| 6 | hosts 解析把 `127.0.0.1 <域名>` 误判为默认 | 单元测试断言 2 行只返回 1 行 | 规则改为"只有全部目标为 localhost 才算默认" |
| 7 | 未安装时也生成 installer 记录/执行 | 新增"已安装则跳过"用例 | `_missing_vcredist_arches` 不再回退到默认两架构 |

## 6. 未测（明确声明）

| 未测项 | 原因 | 用户侧验收方式 |
|---|---|---|
| 真实安装 VC++/DirectX 安装包 | 需要管理员 + 会真实改系统；本机官方源当前不可达（HTTPS 超时/SSL 失败），`--offline-dir` 也需用户提供官方包 | 联网/放好离线包后：`python -m gamefixkit repair vcredist --yes`，完成后重跑 `scan` 看是否转 OK |
| 真实 `netsh winsock reset` / `int ip reset` | 会重置网络栈、需重启，风险高 | 仅网络异常时：`repair net-reset --yes --i-understand-network-reset`，重启后复查 |
| GUI 手动交互（点选/线程更新/提权弹窗） | 自动化只做了 `--smoke` 构造 | 双击 `run_gui.cmd`：体检→选中可修复项→确认→看日志 |
| 其他游戏平台（Epic/Ubisoft/EA/WeGame） | 本机只检出 Steam 库 | 有对应平台后重跑 `games` 核对 |
| Win10 / 不同分辨率 | 只在 Win11 26H2 测试 | 需要时补测（差异点在注册表命名与 CEF/运行库版本） |
| 安装包 Authenticode 真实路径 | 没有真实官方包可验 | 首次真实修复时看日志 `authenticity=Valid`；非 Valid 会默认中止 |

## 7. 复跑全部证据

```powershell
cd D:\Projects\OpenSource\GameFixKit
$env:PYTHONUTF8 = '1'
$env:GAMEFIX_HOME = "$env:TEMP\gamefixkit-verify"
python -m unittest discover -s tests -v
python -m gamefixkit selftest
python -m gamefixkit scan
python -m gamefixkit plan
python -m gamefixkit repair proxy-reset --dry-run --yes
python -m gamefixkit gui --smoke
```
