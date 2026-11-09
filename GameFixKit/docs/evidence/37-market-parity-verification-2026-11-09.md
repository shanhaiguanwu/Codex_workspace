# 2026-11-09 原项目业务功能对齐验收

## 范围

对照引用项目同提交的 `src/api/routes/`、`src/domain/models/task.py`、`src/services/dashboard_service.py`、`dashboard_payloads.py` 以及 Vue 的 API、composables、页面和任务/结果组件，补齐桌面端缺失的业务入口。接口和原生差异逐项记录在 [MARKET_PARITY](../MARKET_PARITY.md)。保留此前概况页改动，不修改引用项目部署或运行数据。

本轮新增结果排序、完整记录、趋势读取、全部筛选 CSV、原始 JSONL、结果集删除；账号 JSON 新建/读取/编辑、默认登录态、账号到任务与任务到结果导航；配置状态、通知分渠道测试；增量日志、历史前插、自动刷新、清空，以及概况自动刷新。已有 AI 任务切换模式/修改需求时先确认费用，并按原服务语义等待标准重生成。

导出仅从回环 API 取回数据，不执行文件；写入失败保留原文件。原服务 CSV 未统一转义公式，桌面导出对所有单元格再进行转义。修改安全说明以区分监控业务数据与系统修复备份、JSON 和文件响应上限，以及不可撤销的业务删除操作。

## 环境与完整验证

工作目录 `D:\workspace\ChatGPT_workspace\GameFixKit`，Python 3.13.3，`PYTHONUTF8=1`、`PYTHONDONTWRITEBYTECODE=1`，独立临时 `GAMEFIX_HOME`。正常本机权限下执行，避免默认沙箱对 Tcl 和 HKCU 探针的限制。

| 命令 | 最终结果 |
|---|---|
| `python -m unittest discover -s tests -v` | 174/174，22.316 秒，OK，无跳过，0 Tcl 后台回调错误 |
| `python -m gamefixkit selftest` | rc=0，9/9 |
| `python -m gamefixkit scan` | rc=0 |
| `python -m gamefixkit scan --json` | rc=0，112 findings / 4 games，0 detect-error |
| `python -m gamefixkit repair proxy-reset --dry-run --yes` | rc=0，独立运行目录未创建，代理快照不变 |
| `python -m gamefixkit gui --smoke` | rc=0，构造后自动关闭 |
| `git diff --check` | rc=0 |

JSON 顶层精确为 `app/system/findings/games`，finding 字段精确为 `category/code/detail/evidence/repair_id/status/title`。dry-run 前后对 Internet Settings 和 Connections 全部值取快照比较，结果一致。许可 HKCU\Software\GameFixKit\selftest 中 Probe、Probe2 的值在验证后恢复。

闲鱼端 `.env`、`config.json`、`docker-compose.yaml`、`data/app.sqlite3` 四文件的 SHA-256 前后一致，不记录凭据或哈希内容。原有 docker-compose 本地改动保持原状。

最终命令输出及 summary.json 保存在 `C:\Users\EDY\AppData\Local\Temp\gamefixkit-parity-final-20261109-km32smbl`（临时目录可能被清理）。本文件保留验收摘要。

## 新增回归与修正

相比上一轮 159 个测试新增 15 个，完整测试达到 174 个：

- 账号读取、修改、新建和取消；非法名称/JSON 不发送写请求；未保存内容退出确认；默认登录态导入/删除与状态读取。
- 从账号准备固定账号任务，读取既有任务列表，清除旧任务文本，且只发 GET、不自动创建/启动任务；任务 ID=0 的结果导航与不合法文件名拒绝。
- 已有 AI 任务改变需求时取消不发请求，确认后按 PATCH 契约传递新需求并使用 180 秒等待；分渠道通知确认取消不发送，企业微信正确使用 `wecom`。
- 日志按字节位置增量追加，历史日志前插；文件截断后重置读取位置；清空需确认；离开页面不轮询，关闭面板取消定时器。
- 结果排序参数、价格趋势、商品完整详情；全量导出沿用筛选参数，公式单元格转义，原始下载保留字节，原子替换失败保留原文件并清理临时文件。
- 删除/保存对话框取消不发请求；异常趋势响应恢复控件；规则隐藏商品不能直接恢复；文件响应验证 Content-Type、回环地址与 64 MB 读取上限。

定向测试曾发现测试手动调用轮询回调时遗留旧计时器，已在回调入口取消原 ID，并增加销毁清理断言。最终完整输出没有 `invalid command name`。从账号新建任务的显示回调先完成表单初始化，再启动概况读取，避免禁用状态下的旧文本无法清空。

## 验收限制

没有使用电脑控制，未声称人工视觉验收通过。原生界面和原版网页的图片、图表、语言/登录呈现与状态更新机制存在已记录差异。

未执行真实闲鱼采集、真实模型或通知测试、安装包执行、网络重置、服务修改或其他系统修复。新增管理操作只由模拟 API 验证；真实监控服务及其外部依赖仍需用户端到端验收。没有新增第三方依赖，也没有提交或推送本轮改动。
