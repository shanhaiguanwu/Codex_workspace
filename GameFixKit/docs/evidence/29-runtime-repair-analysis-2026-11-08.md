# VC 与系统运行库修复调用点续查（2026-11-08，新样本）

本报告分析 `dll_fix` / `system_fix`，不涉及设备或打印机。只读解析 PE 资源和 Lua 字节码；没有运行目标、脚本、安装器、下载或注册 DLL，没有修改 GameFixKit 应用代码。

## 1. 样本与方法

当前 `A:\Program Files\RepairMaster\RepairMaster.exe` 为 **35,161,616 字节**，SHA-256 `b6eabbde9168db50465cdd3d89db8ef85173bfb3bb40bf8b01dc41fc6e03ecf5`。本轮独立调用 REA `inspect_pe_resources` 返回 Evidence `ev_af75e04d7af659f35f4bd09f89b4b398ff51de35177a7e0d2e3a3653815d396e`，其 ZIPRES 文件偏移 `10335636`、长度 `24116816`、SHA-256 `8592829bcdd4af8ade0fd8fe66a41030fa51c58015af1caa2c3a53707776679a`。

不能继续使用旧 `1f794a…` 主程序的资源偏移。按新偏移读取资源，再用历史 `A:\A_workspace\REA-RepairMaster\lua\luac_tool.mjs` 的 ZIP/Lua 纯解析函数提取结构；只加载 CLI main 之前的定义，不执行目标 Lua。PC 为零起始，原行号来自字节码调试信息。REA 证明资源身份，下述控制流事实由分析者独立解析派生，不冒称 native 反编译结果。

6 个本轮输入与对应历史 `.luac` **逐字节相等，6/6 断言通过**：

| 资源路径（均 `scripts/` 下） | 内层 Lua SHA-256 |
|---|---|
| dll_fix/dll_fix_check-2.data | `ebb38c40acac73ed5189a84105364e1cb13ae4c670da01ea3e983079ffcb223b` |
| dll_fix/dll_fix_process-2.data | `10d402e585595c03c8753e782e9c5d1aaa44746fa5e7e731f83ab06470a680bd` |
| system_fix/system_fix_check-3.data | `3f5181198bca4544b960f1dd10029233740d71beea12ce546de424bcdc6c74e6` |
| system_fix/system_fix_check.data | `11a4cc7f23a72ec88541ddafc3b98d78da527551190ee36193bc104956dcca5f` |
| system_fix/system_fix_process-3.data | `4e7dc41cf2bfe3291a8dc27885c69bcfdc96e0d6915cfb942c379fc63aa36209` |
| system_fix/system_fix_process.data | `77b70053d00b62409b1a966335b48a506fcbea039e8dcc6a05a29f05455cfb7e` |

## 2. VC 检测不只是“安装包是否存在”，但也不是二进制健康验证

`dll_fix_check-2` 的 Proto0.1（原行150–178）切换注册表视图，枚举子键并读取 `DisplayName`；其中 PC7 取得 `EnumSubKey`，PC28 取得 `GetValue`，PC39/46 取得 `string.find`。所选入口筛选含 `Visual C++`、`Redistributable` 的卸载显示名，再加入 `installvcpp`。

Proto0.2（原行182–198）先转换小写，转义 `+`/`-` 后做字符串匹配，并区分 `x86` / `x64`，对 2005 名称另有分支。扫描主体 Proto0.0（原行11–148）同时声明 2005/2008/2010/2012/2013/2015–2022/v14 及对应架构的安装文件映射；PC396–403 调用两次 `regemu`，PC499 判断 `ISOSX64`，后续分架构上报。

这些是卸载记录、名称和架构文本的判定，不是确认运行库 DLL 可被加载、版本满足游戏要求、依赖完整或文件签名有效。所选 6 个 Lua 的完整常量集合未发现 `GetFileVersion`、`WinVerifyTrust`、`Authenticode`、`MD5`、`SHA256` 等明确调用名；此有限负检索不排除宿主内实现这些检查。

### 持久“已安装”标记确实影响扫描结果

同一扫描主体 PC447/457 调用 `ExistValue`，检查 `HKCU\CLSID\{87E9FCA1-0263-F8CB-B930-0E8C2BC78C58}` 下以各架构安装文件名命名的值，分别保存第二返回值为 `exist64` / `exist86`。对 v14 还有 PC479 的兼容性标记读取。

明确的 x64 分支：PC513 调用 `inarray` 比对安装列表，PC514–518 将其结果和 `exist64` 与 `false` 比较；只有两者都为 `false` 才进入 PC519 起的异常上报，其它分支转入正常上报 PC527。因而在宿主返回值符合该脚本预期时，**持久标记可令扫描不再把卸载列表缺失当异常**。这不是文件健康验证；宿主 `ExistValue` 的错误/布尔协议仍未知。

## 3. VC 安装：下载状态有门槛，安装进程结果没有作为门槛

`dll_fix_process-2` 安装辅助 Proto0.4（原行149–182）的参数为功能文本、功能标识、安装文件名。

| PC | 调用/控制事实 | 限制 |
|---|---|---|
| 24–26 | `m_DownLoadFile` 请求 CDN `fix_master/vc_install_files/` 中指定安装文件，目标为本地目录，第三参数 `false`；与返回整数0比较，非0跳离该段 | 有下载返回值检查，宿主具体下载/验证实现未知 |
| 48 | `E_ExcuteAndWait(..., "/q", SW_HIDE)` | CALL C=1，不保存返回值 |
| 69 | `E_ExcuteAndWait(..., "/q /repair /norestart", SW_HIDE)` | 同上 |
| 97 | `E_ExcuteAndWait(..., "/quiet /repair /norestart", SW_HIDE)` | 同上 |
| 103 | 紧接选定安装分支调用 `SetValue`，上述 HKCU CLSID 路径、安装文件名、数值1、类型码1 | CALL C=1；未用安装调用返回值阻止写入标记，类型码解释仍由宿主决定 |
| 117 | 其它分支 `E_ExcuteAndWait(..., "/quiet /repair /norestart", SW_HIDE)` | CALL C=1，不保存返回值 |

上述 4 个安装 CALL 的 opcode 和 C=1 已独立断言。只能证明脚本请求隐藏执行，不能证明 installer 成功，也不能从调用名“Wait”推出原生等待/退出码协议。宿主抛异常可能中断；这里没有验证异常路径、真实安装、安装后重新扫描或回滚。

同脚本另有原行268–429的 DLL 补齐辅助，包含下载、复制以及 `regsvr32.exe` 请求。因此目标 VC 类目并非只运行微软运行库安装程序，还含单文件处理路线；不能将整个类目概括成官方安装器包装。

## 4. 其它系统依赖：产品名称匹配与静默安装请求

`system_fix_check-3` 的 Proto0.2（原行158–196）按注册表视图枚举卸载记录、读取 `DisplayName`；Proto0.1（原行119–155）对名称做小写、转义、查找。可见分支涉及 MSXML、XNA、GFWL、OpenAL、PhysX、Silverlight、AppLocale、Java 8 与多个 .NET Desktop Runtime 系列。字节码中还保存固定安装文件名，包括旧版 Desktop Runtime 和9.0预览构建；这些是样本内置选择，**不是本报告推荐当前使用这些版本**。

`system_fix_process-3` 安装辅助 Proto0.1（原行46–80）：

- PC23 从 CDN `fix_master/win32_dll/` 请求所选安装文件；PC24–25 检查下载返回值与0，不成功则跳离安装段。
- PC61/89/113/127 分别请求 `E_ExcuteAndWait`，参数字符串为 `/qn`、`/s`、`/passive`、`/quiet /norestart`，窗口参数均为 `SW_HIDE`。四处 CALL 均 C=1，断言通过。
- 安装请求后公共后继 PC139 调用 `E_UpAbnormalData`，内容为修复成功；没有依据上述安装调用返回值的判断。

所以该成功上报表明脚本到达报告点，不能代替安装退出码或依赖实际可用性验证。此处没有观察到匹配各安装器重启码、验收 DLL 加载、版本/架构重新检测的配套 Lua 控制流；宿主外层逻辑仍未知。

## 5. 系统 DLL：存在性判定后直接复制/注册的路线

`system_fix_check` 的扫描主体原行12–59声明 DLL 清单，所有 Proto 常量中有128个互异的 `.dll` 字面名称，包含大量 `api-ms-win-*` 以及 `atl110.dll` 等。这是常量集合数量，不是128个独立可修复条目或全部运行中必查的计数。原行62–124的辅助使用 `ISOSX64`、`windir`、`m_IsDir`、`OpenWow`/`CloseWow`；表明按架构路径检查，而没有在该辅助看到 PE 机器类型或导入加载验证。`m_IsDir` 名称本身也不证明宿主会检查哪种文件属性。

`system_fix_process` 主修复入口原行11–79，在用户选择列表、`scanmissdll` 及 `fixdll` / `dxfixdll` 辅助之间派发。两个补齐辅助原行116–215、217–314分别含架构/Windows路径分支，下载来源覆盖 `dll_fix/x86`、`dll_fix/x64`、`win32_dll/x86`、`win32_dll/x64`。

以原行116–215为复核样本：

- 下载 CALL：PC90、139、201、252、270、333、378（均接收一个返回值）。
- `CopyFile` CALL：PC104、157、214、288、345、390，均 C=1。
- `E_ShellExcute` CALL：PC114、174、224、305、353、405，均 C=1；常量含 `regsvr32.exe`、`/s `、`SW_HIDE`。

这确认有从暂存路径向所选系统架构路径复制、并请求静默注册的脚本路线；具体路径选择、WOW64视图、宿主权限处理、文件覆盖规则及命令实际成功仍须 native 或受控运行证据。本轮没有执行它们。

## 6. 对 GameFixKit 对齐的含义

目标的“运行库修复”含三种不同能力：卸载名称/标记判定、运行安装器、下载单个 DLL 并复制/注册。只实现其中一种不能声称三者已完全对齐。

GameFixKit 现有架构分别检测、官方来源、用户确认、备份与回滚，应继续作为自身边界；不能为追求目标动作数量而移植 CDN 单文件系统目录写入或隐藏安装路线。持久已装标记也不宜当作独立健康证据。这里记录行为差异，不新增实现或修改修复方案。

已回答：当前6个脚本身份与历史一致性、主要运行库名称/架构判据、标记参与分支、下载/安装/复制/注册调用及被丢弃的结果。未回答：宿主完整下载验证、安装退出码/异常协议、真实系统效果、完整恢复。只读结构断言通过；没有进行真实安装或修复测试。
