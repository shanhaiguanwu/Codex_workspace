# 新样本与精简 native 分析配置（2026-11-08）

## 目标与变更理由

本轮使用当前1.6.1.210主程序的稳定副本，SHA-256 `b6eabbde9168db50465cdd3d89db8ef85173bfb3bb40bf8b01dc41fc6e03ecf5`，不沿用25号报告旧样本地址。仍是静态分析，没有执行 RepairMaster。

沿用既有 REA6.7.0/Ghidra12.1.4/JDK21，独立子进程的 startup预算为360000ms；将 `REA_GHIDRA_DISABLED_ANALYZERS` 设为 `Decompiler Switch Analysis,Stack,x86 Constant Reference Analyzer`。该设置仅在本轮辅助进程生效，没有修改持久客户端配置、安装或下载工具。

精简配置意味着自动 switch/间接流、栈分析和 x86 常量引用覆盖可能减少；即使取得结果，也不能把缺失引用当作程序没有该行为。这个 profile 与默认分析不同，不能混用快照或以更快完成冒充同等覆盖。

## 新样本的字节候选

| 名称/编码 | 文件偏移 | PE节表映射链接VA | 当前字节候选 |
|---|---|---|---|
| SetValue，ASCII | `0x824ea8` | `0xc264a8` | 名称指针字节在`.text`的`0x97eaef`；其前模式候选为 PUSH callback `0x97c790`、PUSH name |
| E_NotifyCommonMsg，ASCII | `0x824eec` | `0xc264ec` | 名称指针字节在`.text`的`0x97eb49`；其前模式候选为 PUSH callback `0x97a170`、PUSH name |
| ops_release\metadata.data，UTF-16LE | `0x80e8a4` | `0xc0fea4` | 指针字节在`.text`的`0x8cfc96`，邻近字节呈PUSH/相对CALL候选 |

这些是当前文件字节与PE节表的独立派生事实。PUSH、函数指针和注册关系仍是候选推断，必须通过 provider 指令边界、引用和函数证据验证。旧版 `0xc21370`、`0xc213b4`、`0xc0be44` 不是本轮查询目标。

## 会话结果

独立 REA 握手和 open_binary 已返回新样本 x86 PE 身份。随后查询 `inspect_native_instruction(0x97eaee)`，在360000ms预算后返回 `provider_timeout`，未取得有效的指令、引用或函数 Evidence。完整响应保存在已忽略目录 `rea-ghidra-20261108-r2/3-inspect_native_instruction.json`。

Ghidra日志报告自动分析耗时110秒、Analysis succeeded，并进入 ReaGhidraBridge.java；之后直到预算耗尽仍未得到查询结果。精简配置确实减少了自动分析时间，但没有解决就绪/桥接阶段的问题。不能把自动分析日志替代 REA 查询结果，也不能从超时推断目标是否具有相应功能。

为诊断分析器进程，曾对本轮拥有的 Java PID 请求 JDK Thread.print；15秒内没有取得线程转储，因此不能据此断言死锁存在或不存在，也未诊断出具体桥接根因。

超时后没有预排后续引用请求或触发重复冷导入；立即调用 close_binary，返回 result:null；独立服务随后 SERVER_EXIT 0，已确认本轮已知 REA/Ghidra PID 不再存在。关闭响应保存在忽略目录 `4-close_binary.json`。本轮没有导出有效 native 快照，也没有宣称已验证上述候选注册点。

## 结论

新样本字符串/字节位置已回答；回调注册、SetValue二进制转换、E_NotifyCommonMsg通知处理和HDO1消费链仍未回答。本轮在默认配置超时后使用不同profile得到更精确的工具边界，但未完成native功能还原。进一步推进应先修复或更换可就绪的静态分析会话；不通过重复同一查询或执行真实修复来填补证据。
