# 2026-11-10 本地模型列表与连接测试验证

用户要求继续完善本地文字分析，补齐本地模型列表读取和连接测试，保留显式操作确认，改完跑完整验证；界面由用户检查。

## 功能范围

- 本地文字分析窗口的地址行新增「读取模型」。确认显示实际地址后，仅 GET `/v1/models`，不发送正文、商品、选品要求，不调用推理。打开窗口、展开下拉框、输入或选择名称均不请求。
- 模型输入改为可编辑下拉框，成功读取后只填充候选，不覆盖已有手填值、不自动选取或保存。接受标准 `data` 数组，最多 500 条，每个 ID 非空、最多 200 字符且无空白/控制字符，按原顺序去重并过滤包含 cloud 的名称；不回显 owner/label 等自由元数据。
- 空列表报告服务可达但没有可选模型；仍可手工填入名称。列表可见性不等于模型支持聊天、已加载或能用于选品。修改地址会清空旧候选，异步返回若已不属于当前地址则丢弃。
- 模型行新增「测试连接」。须单独确认地址和所选模型，明确说明可能触发本机模型加载并占用资源。只发固定测试文字和简单 JSON Schema，最多输出 128 tokens，不传商品、原分析、快照或选品要求。
- 仅接受完整结束的兼容响应，且正文严格为 `{"ok":true}`；字符串/数字真值、false、额外字段、空/截断/错误结构响应都不算通过。报告所测模型及操作往返用时，并说明简单测试通过不代表选品效果或复杂分析请求必然成功。
- 测试/读取状态显示在操作提示区，不替换本地分析页、原分析页或商品文字快照，不改云端设置或监控端文件。修改地址或模型会使原测试通过提示失效；旧地址或模型的异步测试结果不作为当前成功。
- 与实际分析共用请求队列、单在途约束、输入冻结、停止等待和关闭取消。所有 Tk 更新回主线程；关闭窗口后不访问已销毁控件，不自动重试或开始下一次分析。

配置白名单和存储格式仍是原有四字段，新增候选与测试状态仅存内存，没有新增写盘路径。读取/测试不自动保存配置，仍须用户单独确认保存；现有备份、回滚、dry-run 行为保留。

## 请求边界与取消修正

三个操作复用 `LocalRequest` 的回环地址校验和传输。只允许既有字面回环/规范化 localhost、显式端口与 `/v1` 路径；GET 固定 `/v1/models`，POST 固定 `/v1/chat/completions`。不继承环境代理、不发送 Cookie/Authorization/云端 Key、不跟随重定向、不自动回退云端，不调用模型下载或服务启动接口。运行器可能按用户确认的推理测试自动加载已有模型。

保留请求 64 KB、响应 256 KB、JSON/长度/重复字段校验、30–600 秒总时限。仅支持无鉴权兼容服务；回环地址本身不能证明第三方运行器不转发，仍须使用实际在本机运行的模型。

测试发现 Windows 下短连接的 buffered response 正在等正文时，单独 shutdown、甚至保留重复句柄也不能稳定中断等待。最终使用公开 socket API 将原句柄 detach 后关闭，防止文件对象继续等待或之后重复关闭复用的句柄；finally 显式释放 HTTPResponse、HTTPConnection 和 socket 引用。停止仍不保证终止模型端计算。

回归固定在响应头已被客户端读完、正文尚未返回的时序后取消，要求等待线程两秒内退出；总时限测试将 30 秒定时器替换为 0.1 秒并要求调用两秒内返回，避免仅检查取消标志而实际仍等完正文的假通过。专项测试启用 `-W error::ResourceWarning`，最终完整日志另检查无资源警告。

## 自动验证

工作目录 `D:\workspace\ChatGPT_workspace\GameFixKit`，Python 3.13.3，`PYTHONUTF8=1`、`PYTHONDONTWRITEBYTECODE=1`，隔离临时 GAMEFIX_HOME。Tk/WebP 测试在沙箱外以当前用户权限运行。模型协议使用真实回环 HTTP 模拟服务，UI 与原监控业务请求模拟，不调用真实模型。

| 命令 | 最终结果 |
|---|---|
| `python -m unittest discover -s tests -v` | 361/361，55.637 秒，无跳过、0 Tcl 后台回调错误、0 ResourceWarning |
| `python -m gamefixkit selftest` | rc=0，9/9 |
| `python -m gamefixkit scan` | rc=0 |
| `python -m gamefixkit scan --json` | rc=0，113 findings / 4 games，0 detect-error |
| `python -m gamefixkit plan --json` | rc=0，49 项计划 |
| `python -m gamefixkit repair proxy-reset --dry-run --yes` | rc=0，独立 HOME 未创建 |
| `python -m gamefixkit repair game-boost --dry-run --yes` | rc=0，独立 HOME 未创建 |
| `python -m gamefixkit gui --smoke` | rc=0 |
| `git diff --check` | rc=0 |

新增 10 个测试：

- 5 个协议/解析测试：模型 ID 校验/去重/cloud 过滤/空列表/条数上限，真实 GET 无正文和凭据，固定测试 POST 不含私有要求或商品，严格布尔探针结果，列表与测试共享的重定向/状态/大小拒绝及发起前取消。
- 5 个 UI 流程测试：打开/选择/取消零请求，列表填充保留草稿且不保存，空要求也可测试但不分析商品/改云端配置，空列表/错误/非法地址恢复控件且不报旧成功，操作串行/地址变更丢弃旧回包/停止/提前关闭安全。
- 扩展既有取消测试为固定时序并断言真正退出，扩展总时限耗时断言；扩展 760×680、560×600 布局检查包含两个新按钮。主窗口 1000×680 与 1280×820 的既有动作区继续通过。

第一次完整执行因取消测试失败而中止，未把该结果当成功；完成根因修正后重跑全部命令，以上为最终结果。

JSON 顶层仍为 app/system/findings/games，finding 字段仍为 category/code/detail/evidence/repair_id/status/title。干跑前后 Internet Settings 与 Connections 全值快照一致；完整验证前后 HKCU `Software\GameFixKit\selftest` 的 Probe/Probe2 恢复。闲鱼端 `.env`、`config.json`、`docker-compose.yaml`、`data/app.sqlite3` 四文件 SHA-256 一致，不记录凭据或具体哈希。

最终完整输出及 summary.json 位于 `C:\Users\EDY\AppData\Local\Temp\gamefixkit-local-models-final-20261110-m_j_qujy`，临时文件可能被清理。

## 接口参考与未验收

经 Context7 核对 [Ollama 兼容模型列表与聊天接口](https://docs.ollama.com/api/openai-compatibility)、[LM Studio 模型列表](https://lmstudio.ai/docs/developer/openai-compat/models)和[结构化输出](https://lmstudio.ai/docs/developer/openai-compat/structured-output)。LM Studio 的可见列表受 JIT/加载状态影响，不将列表缺失直接判断为本机没有下载该模型。

未安装、下载、启动或连接真实模型运行器，未做真实推理速度/准确率测试；未访问真实闲鱼、模型云服务、通知或图片 CDN，未执行真实系统修复。界面由用户检查，未使用电脑控制或视觉验收。本记录对应本地开发验证；验证完成后，用户另要求将改动与本记录提交、推送到 GitHub。
