# 2026-11-10 手动本地文字分析验证

用户要求先做本地文字分析，支持选中商品后手动分析、单独展示结果并保留原分析，本地与云端配置分开，跑完整验证；界面由用户检查。

## 实现与使用

选品结果中选择商品，点击排序栏「本地文字分析」。窗口默认 760×680、最小 560×600，包含本机地址、模型名称、等待上限和选品要求。填写已下载模型的实际名称后，可单独保存配置，再点击「开始本地分析」并确认发送；也可直接用未保存草稿分析。保存和分析是两个独立确认，不因保存而启动推理。

- 「发送文字预览」显示冻结的实际商品文字投影；输入仅含已知商品文字、有限卖家公开摘要和已有价格参考，不含原分析、图片字段、账号或未知扩展字段。长描述最多 2400 字符，卖家商品和评价各最多 5 条，其余字段也有限长，截短时明确标记。
- 「本地分析」单独显示请求模型、接口、完成时间、商品对象、推荐/不推荐/待确认、理由、风险、逐项依据和待确认问题；「原分析（保留）」复用既有中文详情格式。原记录、标签、筛选、原分析及监控端数据均不回写。
- 列表选择或自动刷新不改变已打开窗口的对象。可打开多个商品快照窗口，但同一结果面板的请求串行；请求期间本窗口输入冻结，支持停止等待。关闭窗口也停止等待，不保证终止模型服务计算。
- 新请求替换本窗口旧结果；失败、超时、取消、输出截断或格式错误显示未完成，不产生推荐判断。结果只保留在窗口中，关闭后清除，不自动发送通知或保存分析历史。
- 新增 `local_ai.py` 与 `local_analysis.py`，只用标准库；桌面直接请求本机模型，无需修改原项目后端、虚拟环境、依赖或云端设置。

## 独立配置与安全边界

本地配置 base_url/model/timeout/criteria 四字段单独保存，先接入 `Executor._record()`，kind 为 `local_ai_settings`、target 为 `text_analysis`，当前状态从最新 applied 记录读取。云端/原模型仍使用已有监控端设置接口，两者不互读或覆盖。

CLI `rollback --list` 可查看记录，`rollback --op ID` 按倒序回滚本地配置，重开分析窗口后生效；与浏览记忆共用已有状态回退逻辑，但按 kind/target 独立取最新值。未保存草稿和分析结果不落盘。选品要求按用户显式保存的配置进入备份库明文，不应填写密钥。配置 dry-run 直接返回，不建 HOME/DB、不写日志。

只接受 HTTP 回环地址、显式端口和固定 `/v1` 路径，允许 `127.0.0.1`、`localhost`（归一成字面 IP）、`[::1]`；拒绝远端主机、凭据、查询、片段、控制字符及 cloud 模型名。固定 POST `/v1/chat/completions`，不继承环境代理、不携带 Cookie/Authorization/云端密钥，不跟随重定向、不自动重试或回退云端。

首次仅支持无鉴权、支持 JSON Schema 结构化输出的兼容服务，常见地址为 Ollama `http://127.0.0.1:11434/v1`、LM Studio `http://127.0.0.1:1234/v1`。应用不调用模型下载/启动接口，也不把回环地址当作运行器绝不转发的证明；须使用实际在本机运行的模型，运行器的云端路由、代理或日志由其自身管理。

商品文字上限 48 KB、完整请求上限 64 KB、响应上限 256 KB、结果正文上限 32000 字符；Content-Length 须为限长 ASCII 数字且与实际响应一致。应用层严格校验结果字段、枚举、数量和文本长度，拒绝重复 JSON 字段、非有限值、空/未完成/错误结构响应。响应自由文本仅在只读 Tk 文本框中显示，不执行链接、HTML 或商品文本指令。

等待默认 180 秒，可设为 30–600 秒，连接超时与总时限共同限制。停止或到时关闭底层 socket 等待；服务侧可能继续计算，界面不伪报已终止模型进程。

## 自动验证

工作目录 `D:\workspace\ChatGPT_workspace\GameFixKit`，Python 3.13.3，`PYTHONUTF8=1`、`PYTHONDONTWRITEBYTECODE=1`，隔离临时 GAMEFIX_HOME。Tk/WebP 测试以当前用户权限在沙箱外运行；本地模型协议用真实回环模拟 HTTP 服务，原监控业务接口均模拟。

| 命令 | 最终结果 |
|---|---|
| `python -m unittest discover -s tests -v` | 351/351，56.472 秒，无跳过，0 Tcl 后台回调错误 |
| `python -m gamefixkit selftest` | rc=0，9/9 |
| `python -m gamefixkit scan` | rc=0 |
| `python -m gamefixkit scan --json` | rc=0，113 findings / 4 games，0 detect-error |
| `python -m gamefixkit plan --json` | rc=0，49 项计划 |
| `python -m gamefixkit repair proxy-reset --dry-run --yes` | rc=0，独立 HOME 未创建 |
| `python -m gamefixkit repair game-boost --dry-run --yes` | rc=0，独立 HOME 未创建 |
| `python -m gamefixkit gui --smoke` | rc=0 |
| `git diff --check` | rc=0 |

新增 22 个测试：

- `test_local_ai.py` 的 15 项覆盖回环地址校验/归一、文字白名单与截短、原分析和敏感/图片字段排除、不修改输入、严格结果/JSON 校验、独立配置与跨进程恢复、记录失败/锁库不丢旧值、倒序回滚与 dry-run 字节不变、真实回环 POST 的结构化契约、不继承代理或云端 Key、重定向和错误状态零重试、响应大小/类型/异常长度头/未完成输出、发起前取消零请求、在途断开与总时限。
- `test_market.py` 新增 6 项覆盖打开/取消零推理、配置不自动保存、冻结对象、原分析保留、本地结果与原结果分离、单并发、失败不报不推荐及控件恢复、停止/关闭请求安全、保存恢复及云端设置不变、非法配置与存储失败处理。
- `test_ui_layout.py` 新增 1 项本地分析窗口几何回归，并扩展原动作按钮断言。1000×680 下原商品动作行拥挤，已将入口放入排序/预览栏；长标题下分析窗口最小高度调整为 600，保留结果阅读区域。760×680、560×600 及主窗口 1000×680/1280×820 的控件均可见、不裁切。

第一次完整验证 351/351、56.634 秒；收尾补严异常响应长度头后，重新跑上述最终完整验证。不是沿用修改前的测试结果。

JSON 顶层仍为 app/system/findings/games，finding 字段仍为 category/code/detail/evidence/repair_id/status/title。干跑前后 Internet Settings 与 Connections 全值快照一致；完整验证前后 HKCU `Software\GameFixKit\selftest` 的 Probe/Probe2 恢复。闲鱼端 `.env`、`config.json`、`docker-compose.yaml`、`data/app.sqlite3` 四文件 SHA-256 一致，不记录凭据或具体哈希。

最终完整输出及 summary.json 位于 `C:\Users\EDY\AppData\Local\Temp\gamefixkit-local-analysis-final-20261110-z3p9g2fl`，临时文件可能被清理。

## 接口参考与未验收

通过 Context7 核对 [Ollama 兼容接口](https://docs.ollama.com/api/openai-compatibility)的消息、结构化输出及 token 参数；同时参考 [LM Studio 兼容接口](https://lmstudio.ai/docs/developer/openai-compat)与[结构化输出契约](https://lmstudio.ai/docs/developer/openai-compat/structured-output)。客户端只实现所需的文本 Chat Completions 子集，不承诺所有模型/版本均兼容。

未安装、下载或启动真实模型，未测试真实推理速度、内存占用或选品准确率；未访问真实闲鱼、模型云服务、通知或图片 CDN，未执行真实修复。测试不构成模型质量或隐私代理行为的保证。界面由用户检查，未使用电脑控制或视觉验收。本记录对应开发验证；验证完成后，用户另要求将改动与本记录提交、推送到 GitHub，并启动新版 GUI。
