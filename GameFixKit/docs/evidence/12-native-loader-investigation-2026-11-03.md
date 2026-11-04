# Native loader 静态分析尝试（2026-11-03）

目的：尝试从当前 RepairMaster.exe 的 native 加载器建立 ops_release/HDO1 载荷行为证据。未运行目标程序、未执行载荷、未下载/安装工具、未改持久客户端配置。

## 已有引擎与过程

- 已安装 REA CLI：`C:\Users\48163\.codex\tools\rea\node_modules\rea-agents\scripts\rea.mjs`（6.7.0）。
- Node：`D:\Dev\Path\NodeJS\node.exe`。
- 已安装 Ghidra：`D:\Dev\Tools\Ghidra\ghidra_12.1.4_PUBLIC`。
- 已安装 JDK：`D:\Dev\Path\JDK\21`；REA providers 实测 Java 21.0.12.1、amd64、64 位完整 JDK，Ghidra 12.1.4 provider 可用。
- 只对单次 CLI 进程设置 `GHIDRA_INSTALL_DIR`、`JAVA_HOME`，未改 Codex/MCP 配置。

调用：`rea search "A:\Program Files\RepairMaster\RepairMaster.exe" "ops_release|HDO1|metadata.data" --mode regex --provider ghidra --format json`。

第一次因默认 sandbox 临时目录包含 `}`，Ghidra HeadlessAnalyzer 在创建项目时拒绝路径（`IllegalArgumentException: Path element contains invalid character: '}'`）。这不是引擎未安装，也不是目标功能不存在。

第二次仅改当前进程 TEMP/TMP 为不含花括号的工作区临时目录。Ghidra 完成启动、导入 PE，并选择 `x86:LE:32:default:windows` 后进入全程序自动分析；在 REA 默认 **330000ms** 启动预算内未完成，返回 `provider_timeout`。过程有反汇编/EH/类型/反编译警告。没有返回完整的字符串、函数或控制流 Evidence；不能从失败诊断推断载荷行为。

该 330 秒尝试结束后，没有把失败日志中的暂态解释当作成功分析结果。随后按 REA 文档的启动超时恢复方案进行一次变更预算的尝试：使用已安装的 MCP Client SDK 启动独立的临时 REA stdio 会话，仅对该进程设 `REA_GHIDRA_STARTUP_TIMEOUT_MS=900000`，直接请求已知字符串位置的 xrefs，并保留同一会话供后续查询复用，避免每条 CLI 查询重复冷导入。此尝试结果在完成后补记。

## 旧分析状态复用检查

检查 `A:\A_workspace\REA-RepairMaster\snapshots`：存在的 native 快照只属于 HttpLib.dll（SHA-256 `2ec30b890a98edda57b06d2b9a6cc104c2358597a4d58468541b444decb2b598`）与 LogicLib.dll（`22a27fb9490f736196e29b254c98c92d9305e5cb084c73884f43b8a9c11550ee`），不属于当前主程序/优化器，不能按主程序身份导入。

旧 `analyze-RepairMaster.json` 仅 435 字节，外层 `ok:true` 包裹的是 `provider_timeout`（list_documents，330000ms），不是成功的 native 分析。对旧分析目录内不超过 20MB 的 JSON 做目标 SHA/地址检索，只找到主程序资源/包报告，没有匹配主程序 SHA 的 native 快照或 0xc0be5c xrefs。LogicLib 的 4096 行过程清单没有发现含 decrypt/metadata/HDO/optimizer 字面的符号；没有将有限符号负检索视作功能不存在。

本次 provider 退出后确认临时 runtime/project 路径已不存在；创建的空分析临时目录已移除。未保存目标副本到项目。

## 独立的文件字节定位（不是 REA native Evidence）

样本 SHA-256：`1f794afef75408e3e67961cb2f2541f1fb16534e85f48c223c9a4948c81eff52`。

- 主程序 `.rdata` 的完整 UTF-16 文本 `ops_release\metadata.data` 起于文件偏移 **0x80b044**、首选 VA **0xc0be44**，ImageBase **0x400000**；其中 `metadata.data` 子串位于 **0x80b05c / 0xc0be5c**。应从完整字符串起点查 xrefs，不能把子串地址当作直接引用。
- `.text` 中有一个 little-endian `0xc0be44` 操作数字节匹配：文件偏移 **0x4cebe6**、首选 VA **0x8cf7e6**，前一个字节为 0x68，是候选 PUSH 指令 **0x8cf7e5**。这是普通字节定位，尚不是经解码确认的指令或控制流。
- 主程序完整文件中检出 66 个原始 ASCII HDO1，均位于已知嵌入资源区；不据此断言 native 加载器使用何种算法。
- 对 BmOptimizer.vmp.exe / LogicLib.dll 的完整字节做 ASCII 与 UTF-16 精确搜索，未检出 HDO1、ops_release、metadata.data、apply-、revert-。这只是有限编码的字面负证据，不能排除保护/间接构造。
- 对 66 个 HDO1 文件比较偏移：`[0:4]` 全相同，长度字段 `[4:8]` 有 60 个不同值；`[8:40]`、`[40:104]`、末 32 和末 64 字节均每文件不同。因此没有观察到可直接认作固定公共头的相同块。
- 仍只确认既有结构关系：文件长度 = 偏移 4 的 little-endian uint32 + 104。不能由此决定 104 字节是签名、nonce、密钥、hash 或其它字段。

没有复制专有脚本、反编译代码或密钥进项目。未知的 33 对载荷继续保持未验证，不能算作安全功能对齐。

## 2026-11-04 恢复说明

上次独立会话在 Ghidra 自动分析后等待握手/查询时中断，恢复时原 exec 会话 ID 已失效，未收到可验证的完整 xrefs Evidence。不能将日志中的 Analysis succeeded 当作 REA 查询成功；也没有把子串地址的查询当作完整字符串起点已检查。分析临时目录及目标副本已加入忽略项且不上传。本轮未宣称已解码 HDO1 或完成所有目标行为对齐。
