# 闲鱼功能对照

基准：本机引用的 [Usagi-org/ai-goofish-monitor](https://github.com/Usagi-org/ai-goofish-monitor) master，提交 `77f8d75869acd65f9dba72731b95c7c49ea67bdf`（2026-10-10）。2026-11-09 已核对 GitHub 主线，与本机一致。下表按业务操作对照当前 API 路由、Vue 页面及原生实现，不把按钮存在或模拟测试通过当成真实采集已验收。

## 业务操作

| 原项目能力 | GameFixKit 入口与实现 | 使用的原项目接口 |
|---|---|---|
| 任务与结果统计、最近活动 | 独立运行总览、任务/结果表、AI 与关键词推荐统计、最近活动及所选结果入口 | `GET /api/dashboard/summary` |
| 总览优化建议 | 沿用原规则填入所选任务的页数、发布时间、包邮与个人卖家条件；不自动保存或启动 | 只读任务/账号接口，后续由用户保存 |
| 任务列表与详情 | 监控任务页列表/分组表单，列表响应已包含任务详情 | `GET /api/tasks` |
| 普通任务创建、更新、删除 | 新建/保存/删除，账号策略、价格、地区、时间、页数、Cron 与分析参数保持原字段 | `POST /api/tasks/`、`PATCH/DELETE /api/tasks/{id}` |
| AI 新任务生成与进度 | AI 模式保存、生成进度、异步轮询，完成后恢复用户选择的启用状态与 Cron | `POST /api/tasks/generate`、`GET /api/tasks/generate-jobs/{id}` |
| 已有 AI 任务标准刷新 | 修改详细需求或切换到 AI 后保存，确认费用，等待最多 180 秒 | `PATCH /api/tasks/{id}`，由原服务重生成标准 |
| 启用与定时调度 | 表单启用开关与 Cron，保存带定时规则的启用任务需确认 | 同一任务更新接口 |
| 地区选择与常用定时 | 本机原地区 JSON 的省市区级联选择、14 个同原项目的 Cron 预设，保留手工输入 | 只修改表单，无新增接口 |
| 单次启动、停止 | 启动一次/停止任务 | `POST /api/tasks/start/{id}`、`POST /api/tasks/stop/{id}` |
| 账号列表、新建、读取、修改、删除 | 闲鱼账号页；文件导入与 JSON 编辑两种输入方式 | `GET/POST /api/accounts`、`GET/PUT/DELETE /api/accounts/{name}` |
| 账号到新建任务 | 用此账号新建任务，预置固定账号，保留现有任务列表，不自动保存或启动 | 只读任务/账号接口，后续由用户保存 |
| 默认登录态上传与删除 | 导入/删除默认登录态，读取配置状态 | `POST/DELETE /api/login-state` |
| 模型设置与测试 | 模型设置页；原字段和测试接口 | `GET/PUT /api/settings/ai`、`POST /api/settings/ai/test` |
| 通知设置、全部/单渠道测试 | 通知设置页；ntfy、Bark、企业微信、PushPlus、Gotify、Telegram、Webhook | `GET/PUT /api/settings/notifications`、`POST /api/settings/notifications/test` |
| 账号与代理轮换 | 账号与代理页，全部原设置字段 | `GET/PUT /api/settings/rotation` |
| 配置与运行状态 | 检查连接，闲鱼账号页的配置与运行状态 | `GET /api/settings/status` |
| 提示词列表与编辑 | 提示词页打开、保存；未保存内容保留与确认 | `GET /api/prompts`、`GET/PUT /api/prompts/{filename}` |
| 结果集与分页 | 选品结果页按任务名称切换结果集、翻页；元数据失败退回文件名 | `GET /api/results/files`、`GET /api/results/{filename}`、`GET /api/tasks` |
| 推荐与隐藏筛选 | AI/关键词推荐、包含隐藏/过期商品 | 分页接口的原筛选参数 |
| 四种排序与升降序 | 采集时间、发布时间、价格、关键词命中数 | `sort_by`、`sort_order` |
| 商品、卖家、分析与价格记录 | 商品详情区保留完整原始记录，原页打开入口 | 分页响应的 `商品信息/卖家信息/ai_analysis/price_insight` 等字段 |
| 商品图片查看 | 应用内选择并逐张确认加载，内存缩略图；仅两个固定阿里 CDN、JPEG/PNG/GIF/BMP | 分页响应的图片地址，显式 HTTPS 图片读取 |
| 市场统计、历史与每日价格趋势 | 中文统计、每日均价/中位价曲线、点选/键盘日期查看、可展开曲线窗口 | `GET /api/results/{filename}/insights` |
| 隐藏、恢复、过期、屏蔽词 | 显式确认后更新；规则隐藏/过期商品不能直接恢复 | `PATCH /api/results/{filename}/items/{id}/status`、`GET/PUT /api/results/{filename}/blacklist-rules` |
| 全部筛选结果导出 CSV | 导出全部筛选结果，保留当前排序和筛选；另保留当前页导出 | `GET /api/results/{filename}/export` |
| 原始结果下载与结果集删除 | 下载原始 JSONL/删除结果集 | `GET/DELETE /api/results/files/{filename}` |
| 日志历史、增量更新、清空 | 日志页更早日志、每 2 秒自动刷新、确认后清空 | `GET /api/logs/tail`、`GET/DELETE /api/logs` |

## 原生呈现与安全差异

- 沿用中文 Windows 桌面工作台，功能按原服务接口工作，没有移植 Vue 页面、网页登录/语言切换或浏览器布局。浏览器版仍由独立监控项目提供。
- 商品图片在应用内选择并显式确认加载，不像网页列表自动显示远程图片；最多接受 32 个去重后的允许来源地址，每张不超过 8 MB、2000 万像素，生成最长边 512 像素的静态缩略图。WebP、其他来源、超限或解码失败仍需打开商品原页，不提供原图缩放或保存。价格曲线用原生 Canvas 绘制均价和中位价，提供中文统计及日期选择；界面布局与网页卡片呈现仍不同，不能称为网页逐项复刻。
- 总览优化建议操作所选任务；没有选中时采用重点结果关联任务或首个任务。无关联任务的旧结果不会自动生成任务，可在监控任务页新建。规则沿用原项目的固定阈值，不代表模型分析或收益保证。
- 原项目的 WebSocket 通知在桌面端采用本机 API 轮询：概况每 15 秒、日志每 2 秒，只在对应页面读取，可关闭；因此状态更新可能有轮询延迟。不会因此启动采集或外部模型/通知。
- 业务记录继续由独立监控服务持久化；系统修复备份库不接管这些数据。破坏性操作单独确认并说明不可撤销，不自动重试写请求。
- 所有导出先取得响应，再原子替换目标文件。CSV 额外转义公式单元格；JSONL 保留原始字节。JSON 响应上限 4 MB，显式 CSV/JSONL 导出上限 64 MB，超限拒绝保存，不生成不完整成功结果。
- 密钥留空保留、显式清除；账号 JSON 编辑区按原业务需要显示登录态，须避免向他人展示或共享。错误响应正文不回显。

以上是本地协议与模拟业务回归结果，不代表已完成真实闲鱼登录、采集、模型推理或推送通知的端到端验收。人工界面验收由用户完成；详细记录见 [37 号验收记录](evidence/37-market-parity-verification-2026-11-09.md)、[39 号价格曲线记录](evidence/39-price-curve-verification-2026-11-09.md) 和 [40 号功能补齐与布局记录](evidence/40-market-completion-verification-2026-11-09.md)。
