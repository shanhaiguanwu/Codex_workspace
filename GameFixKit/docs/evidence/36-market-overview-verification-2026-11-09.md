# 2026-11-09 闲鱼任务与运行状态总览验证

## 实现范围

在现有监控任务页增加运行概况和最近活动，沿用八页导航与原生桌面样式。复用本机监控服务的 `GET /api/dashboard/summary`，显示运行中/已启用任务数、结果集数、累计商品、推荐商品、最近采集时间、状态读取时间和活动记录。

读取任务后会读取概况；用户可点击「刷新状态」单独刷新。该操作只发送 GET，不重新读取任务编辑表单，更新已显示任务的运行状态时支持任务 ID 为 0。没有新增自动采集、定时刷新、系统写入或第三方依赖。

异步请求继续采用后台线程、queue 和主线程 after。概况请求失败或返回格式不兼容时恢复编辑控件，保留上次统计与活动并标明可能过期；服务缺少概况接口时任务列表与编辑仍可用。无活动时显示空状态，不把缺失统计默认为零。

## 引用项目核对

2026-11-09 通过 GitHub API 核对：

- [master 分支](https://github.com/Usagi-org/ai-goofish-monitor/tree/master) 当前提交为 `77f8d75869acd65f9dba72731b95c7c49ea67bdf`，与本机部署一致，无待拉取的主线更新。
- [该提交](https://github.com/Usagi-org/ai-goofish-monitor/commit/77f8d75869acd65f9dba72731b95c7c49ea67bdf) 于 2026-10-10 修复 AI 标准生成被 reasoning 截断的问题。
- [最新发布版 2.5](https://github.com/Usagi-org/ai-goofish-monitor/releases/tag/2.5) 发布于 2026-10-09，本机 master 已包含其后的上述修复。
- 概况接口契约对照本机同提交的 `src/api/routes/dashboard.py`、`src/services/dashboard_service.py` 与 `dashboard_payloads.py`。未导入监控服务运行时，也未启动真实监控服务。
- 本机 `docker-compose.yaml` 在本轮前已有未提交配置改动，保持原样。

## 环境与命令

工作目录：`D:\workspace\ChatGPT_workspace\GameFixKit`。使用 PATH 中 Python 3.13.3；项目约定的 `D:\Dev\Path\Python\python.exe` 在本机不存在。

设置 `PYTHONUTF8=1`、`PYTHONDONTWRITEBYTECODE=1`，`GAMEFIX_HOME` 指向独立临时目录。因默认沙箱限制 Tcl 与注册表访问，验证使用正常本机权限；没有改变系统权限或 Python 安装。

| 命令 | 结果 |
|---|---|
| `python -m unittest discover -s tests -p test_market.py -v` | 定向验证 18/18 通过，8.213 秒 |
| `python -m unittest discover -s tests -v` | 完整验证 159/159 通过，16.641 秒，无跳过 |
| `python -m gamefixkit selftest` | rc=0，9/9 |
| `python -m gamefixkit scan` | rc=0 |
| `python -m gamefixkit scan --json` | rc=0，112 findings / 4 games，0 detect-error |
| `python -m gamefixkit repair proxy-reset --dry-run --yes` | rc=0，独立运行目录未创建 |
| `python -m gamefixkit gui --smoke` | rc=0，构造界面并自动关闭 |
| `git diff --check` | rc=0 |

Impeccable 机械检查 `detect --json gamefixkit/market.py` 返回 `[]`，不代表视觉验收通过。

JSON 顶层字段精确为 `app/system/findings/games`；每条 finding 字段精确为 `category/code/detail/evidence/repair_id/status/title`。dry-run 前后对 Internet Settings 和 Connections 的全部值比较快照，结果一致。全部验证前后比较许可 HKCU\Software\GameFixKit\selftest 的 Probe、Probe2 值，确认已恢复。

验证前后比较监控端 `.env`、`config.json`、`docker-compose.yaml`、`data/app.sqlite3` 的 SHA-256，四文件均存在且哈希一致。本记录不包含凭据内容或哈希值。

全量命令原始输出与 summary.json 保存在本机临时目录 `C:\Users\EDY\AppData\Local\Temp\gamefixkit-overview-verify-20261109-3yjasxp8`（可被系统清理），本文件保留验收摘要。

## 新增回归覆盖

新增四个工作台测试，完整测试数量从 155 增至 159：

1. 正常统计、活动与 ID=0 任务运行状态更新；单独刷新只发送 GET，并保留未保存价格与表单修改标记。
2. 连接错误及 HTTP 404 后保留原统计/活动、提示可能过期、恢复按钮，不显示原始错误中的敏感文本。
3. 拒绝负计数、布尔冒充计数、无效时间、缺失字段、异常活动及运行状态类型；格式错误不替换已显示统计。
4. 零数据与无时间的空状态；旧版服务缺少概况接口时，任务列表仍可选择和编辑。

既有任务增删改、启停、AI 生成、跨页保留编辑、账号/模型/通知/日志/提示词、窗口关闭及初始化失败清理测试继续通过。GUI 业务接口使用模拟数据，HTTP 传输测试仅使用回环服务。

## 未验证范围

用户已要求不使用电脑控制并自行检查界面。本轮没有电脑控制操作；此前仅查看过 1280×820 模拟预览，1000×680 检查因 Esc 停止，不能据此宣称两尺寸视觉验收通过。自动化 GUI 构造和交互测试与人工视觉验收分别记录。

未运行真实闲鱼采集、外部模型或通知测试，也未执行安装、网络重置、服务修改等系统修复。未更改安全边界。受限沙箱内 Tcl/注册表访问限制仍存在。
