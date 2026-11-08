# RepairMaster 宿主调用链调查（2026-11-08）

问题：从主程序定位 Lua 的 `SetValue`、`E_NotifyCommonMsg` 注册/处理及专项优化 metadata 的消费函数，补齐资源声明到宿主实现的证据。

## 环境与恢复

当前 REA MCP 无 active target。尝试用匹配 SHA 的历史 LogicLib 分析快照打开同一 DLL，返回 `evidence_integrity_mismatch`，未导入。随后不带快照打开，返回 `provider_unavailable`；诊断表明该 MCP 进程没有 `GHIDRA_INSTALL_DIR`、Java 绝对路径/Java home。没有把快照的失败或这些环境诊断解释为目标程序行为。

按技能连接恢复指南，转用现有 REA CLI `6.7.0` 的独立 MCP stdio 进程；只在该子进程设置既有 Ghidra 12.1.4、JDK21、无花括号 TEMP/TMP 和 `REA_GHIDRA_STARTUP_TIMEOUT_MS=900000`。未下载工具、安装依赖或修改持久客户端配置。

- REA：`C:\Users\48163\.codex\tools\rea\node_modules\rea-agents\scripts\rea.mjs`
- Ghidra：`D:\Dev\Tools\Ghidra\ghidra_12.1.4_PUBLIC`
- JDK：`D:\Dev\Path\JDK\21`
- 分析目标：当前 `A:\Program Files\RepairMaster\RepairMaster.exe`
- SHA-256：`1f794afef75408e3e67961cb2f2541f1fb16534e85f48c223c9a4948c81eff52`
- 临时结果目录：项目内已忽略的 `rea-ghidra-20261108/`。临时 native 输出不进入版本库，不复制专有函数正文到报告。

独立会话握手及 `open_binary(provider_id="ghidra")` 已成功返回当前 x86 PE 身份。该响应不代表自动分析、引用查询或反编译已完成。

## 静态字节候选，不冒充引用证据

| 字符串 | 文件偏移 | 按 PE 节表映射的链接 VA | 证据层次 |
|---|---|---|---|
| `SetValue` 完整名称 | `0x820570` | `0xc21370` | 当前文件字节 + .rdata 映射 |
| `E_NotifyCommonMsg` 完整名称 | `0x8205b4` | `0xc213b4` | 当前文件字节 + .rdata 映射 |
| `ops_release\metadata.data`（UTF-16LE） | `0x80b044` | `0xc0be44` | 当前文件字节复核完整字符串及终止符，与历史12号报告一致 |

`SetValue` 另有名称子串命中，不能与完整 Lua 名称的起点混用。单纯映射出地址也不能确认哪个函数引用了它，更不能确认被引用函数的权限、类型转换或失败语义。

进一步在当前文件中搜索上述链接 VA 的四字节小端表示，得到各一个 `.text` 字节候选：

| 名称 | 指针字节起点 VA | 紧邻的字节模式 | 后续最小验证 |
|---|---|---|---|
| SetValue | `0x97d0df` | 名称前出现 `68 80 ad 97 00 68` | 检查是否为 PUSH callback `0x97ad80`、PUSH name 的注册调用 |
| E_NotifyCommonMsg | `0x97d139` | 名称前出现 `68 70 87 97 00 68` | 检查是否为 PUSH callback `0x978770`、PUSH name 的注册调用 |
| UTF-16 metadata 路径 | `0x8cf7e6` | 指针前字节 `68`，之后字节 `e8` | 确认指令边界、包含函数、调用目标和数据流 |

这里的 PUSH/注册解释只是基于 x86 常见编码的**候选推断**，尚未通过 provider 的指令边界和引用模型验证；不能把任意文件字节匹配升级为已恢复的函数调用链。即使注册表项成立，回调的真实参数校验及写值语义仍须反编译或指令级证据。

## native 会话结果

`search_strings("Reexplorer")` 在约 901 秒后返回 `provider_timeout`，明确预算为 `900000ms`。完整原始响应保存在忽略目录 `3-search_strings.json`；诊断标注 `output_incomplete: true`，没有返回有效的字符串或 xrefs Evidence。

诊断中的 Ghidra 日志显示 `Total Time 570 secs` 和 `Analysis succeeded`，随后进入 `ReaGhidraBridge.java`；但 REA 的启动/桥接阶段仍超时。不能把 Ghidra 的自动分析成功日志当作 REA 查询已成功，也不能据此归因于目标保护机制、断言桥接故障的具体根因，或推断字符串不存在。

为就绪后使用而预排的 xrefs 请求在首次超时后触发了新一轮冷启动，没有得到有效结果。关闭请求排在未完成查询后，未能及时执行。已核验本轮 REA 子进程 PID 与命令身份，终止它及其拥有的 Ghidra/反编译子进程树，取消排队查询；没有再次等待相同冷导入，也未终止 RepairMaster 或用户的其他应用。随后确认本轮已知 REA/Ghidra PID 均不存在；连接工具的 `close_binary` 返回 `result: null`。不声称独立 CLI 会话完成了正常 snapshot 导出。

本轮未取得主程序有效的 native 引用、函数正文或可复用成功快照。因此前述字节候选保持推断，宿主行为保持未知。后续若继续这一路，应先排查“自动分析完成到 bridge 就绪”的阶段或采用有明确覆盖说明的精简分析配置，而不是重复同一 900 秒查询。本轮停止于该已明确的工具边界，已完成的脚本/资源分析不受影响。

## 保持未知

尚不据本轮 native 调查确认：SetValue 的 REG_BINARY 文本如何变成原始字节、Reexplorer 是否重启桌面以及失败处理、metadata/HDO1 解码器、宿主备份异常是否阻断修复、撤销是否恢复原值。可确认的 Lua 参数与调用事实分别见 [22](22-network-static-analysis-2026-11-08.md)、[24](24-backup-contract-analysis-2026-11-08.md)，专项资源事实见 [23](23-optimizer-payload-analysis-2026-11-08.md)。
