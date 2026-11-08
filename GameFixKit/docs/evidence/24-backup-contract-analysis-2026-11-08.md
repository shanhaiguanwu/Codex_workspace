# RepairMaster 备份调用与失败门槛复核（2026-11-08）

本轮只读分析当前安装资源，不执行 RepairMaster、Lua VM、宿主回调或修复。以下是 Lua 字节码调用事实及其边界，不是目标运行成功/失败的重放记录。

## 样本和方法

- 主程序：`A:\Program Files\RepairMaster\RepairMaster.exe`，SHA-256 `1f794afef75408e3e67961cb2f2541f1fb16534e85f48c223c9a4948c81eff52`。
- REA 资源父 Evidence：`ev_0e86d7851d34985b6b4f0c3665c7b7c69d734f8d939aec736ddfb7d3fd76ea30`；当前身份由本轮重新计算完整文件摘要并与 REA 资源观察交叉检查。
- ZIPRES：文件偏移 `10316180`，长度 `23442328`，SHA-256 `7bf2ebd17621c8632ffa1a38a5fc09e79482bd5c390ee5856d9e8eb8943110c0`。
- `scripts/global.data` 内 Lua SHA-256：`ac1bfd07fb7732c3b54f4af5fa21ad6e8619af15d234d1039720cae390651688`。
- `scripts/slowly_fix/slowly_fix_process.data` 内 Lua SHA-256：`ac5953bc2d69c8eaff3e4d09077802f417acb8dbc3bf093eb1d8665beb9774dd`。
- 复用历史 `lua/luac_tool.mjs` 的 ZIP/Lua 纯字节解析定义，只加载 CLI main 之前的解析函数，不执行目标字节码。来源目录为 `A:\A_workspace\REA-RepairMaster`。PC 和 Proto 下标均为零起始；原行号来自 Lua 调试信息。

REA 证明 PE 资源身份；以下 Proto/指令/调用点来自分析者对该资源的独立解析，不冒称为 REA native 反编译结果。

## 1. db_backup 是有特定用途的辅助函数

`global` 主 Proto 的 PC1102 装载名称 `db_backup`，PC1103 取得子 Proto194 的闭包，PC1104 写入环境表。子 Proto 的原行范围为 5530–5617，共 206 条指令、8 个参数：`uuid`、`regpath`、`regkey`、`isx86path`、`subid`、`fixtype`、`itemtext`、`solutionid`。

它取得 ProgramData 路径，构造 `opthistory.db`，按需调用 `E_ExecuteSql` 建立 `opthistory` 表；根据注册表键/值是否存在取得记录内容，加入日期、注册表视图和功能标识，再插入一行历史。表结构含注册表路径、键名、类型、原值及 `isdel` 字段。这能支持“存在注册表操作历史记录设计”，不能支持“所有操作均有完整可恢复快照”。

关键边界：本函数是记录辅助，未在此观察到按历史恢复注册表、恢复服务或恢复文件的控制流。文件名含 history、表中含原值、存在 revert 载荷，三者均不能单独证明成功撤销。

## 2. 创建失败会返回，但插入结果没有在函数内检查

| 位置 | 指令/调用事实 | 能得出的结论 |
|---|---|---|
| PC35 | `E_ExecuteSql(dbfile, create-table SQL, "1")`，CALL C=2 | 接收一个返回值 |
| PC36–41 | 保存返回值，比较零；非零分支返回 `create database fail` | 有创建错误返回路径，具体零/非零宿主约定仍需 native 证据 |
| PC197–201 | 取得 `E_ExecuteSql`、数据库路径、构造的 INSERT 字符串、`"1"`，CALL C=2 | 接收一个插入返回值 |
| PC202 | 将插入返回值保存到全局 `iret` | 保存本身不是成功检查 |
| PC203–204 | 装载整数 0，RETURN1 | 正常到达此处时返回 0，不依据刚保存的插入结果分支 |

因此，**该 Lua 辅助函数没有把 INSERT 返回状态转成拒绝后续写入的门槛**。这不排除宿主通过抛出异常中断 Lua；也不证明磁盘写满、数据库锁定等失败已经在真实运行中发生。

INSERT 文本在 PC147–195 的片段中，由单引号分隔片段和 `tostring` 转换后的字段直接 CONCAT 构造；在这段构造路径没有看到参数绑定或对单引号的替换。若普通 SQL 执行语义直接接收带单引号的字段，存在语法失败的可能。这是输入与构造方式的推论；宿主 `E_ExecuteSql` 的内部预处理、错误协议和异常行为仍未知，不据此声称已验证漏洞或任意 SQL 执行。

## 3. 调用者丢弃备份辅助函数的返回值

对当前资源中全部 81 个 Lua 输入进行递归 Proto 遍历：精确匹配 `GETTABUP ... "db_backup"` 的调用点共 **34 处**，均在 `scripts/slowly_fix/slowly_fix_process.data`。每处随后的对应 CALL 均为 C=1，即不保留返回值。计数和 C 字段已经以断言复核。

该统计仅覆盖此名称的直接全局引用；不能排除别名、间接调用、其他宿主备份或 native 外层处理，因此不把“其他脚本没有这个直接调用”写成“其他模块绝无备份”。

一个可复核例子：子 Proto 原行 165–179，PC10 取得 `db_backup`，PC19 CALL C=1；接着检查体系结构并按需调用 `CloseWow`，PC25 取得 `SetValue`，PC30 发出写值请求。PC19 与 PC30 之间没有读取备份函数返回值并据此拒绝写入的分支。这里证明的是**备份调用后会继续请求写入，Lua 没有校验备份返回值**；不是证明写入必然成功。

## 4. 对功能说明的修正

此前“SQLite 备份原值，可能用于回滚”的描述，应收紧为：

> 当前样本存在 opthistory 注册表历史记录辅助函数。选定慢速优化脚本有 34 处直接调用，但调用者不检查其返回值，辅助函数也未按 INSERT 结果失败返回；完整恢复、宿主异常中断及外层事务尚未验证。

不能把这套记录设计当作 GameFixKit“持久备份成功后才执行、失败中止、独立回滚支持”的等价证据。本轮不新增 GameFixKit 写操作，也不因目标存在某条记录路径就扩大安全修复范围。

已回答：辅助函数身份、参数、建表/插入调用、插入结果处理、直接调用者数量及一个写入后继路径。

未回答：宿主 SQL/注册表实现、真实数据库错误行为、全部外层异常/事务、撤销入口与实际恢复效果。只读结构断言通过；未进行真实修复或故障注入。
