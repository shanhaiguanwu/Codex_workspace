# 游戏专项规则、本地发现与工具入口复核（2026-11-08）

仅分析，不实现。除设备/打印机之外继续调查游戏专项功能；未运行修复工具、目标脚本或安装器，未联网、未调用私有 API，未读取 Cookie、Token 存储或披露凭据。以下将当前样本、历史网页缓存、旧日志严格分开。

## 1. 本轮发生的样本身份变化

此前 23 号报告实际读取的主程序为 `34466832` 字节、SHA-256 `1f794afef75408e3e67961cb2f2541f1fb16534e85f48c223c9a4948c81eff52`。本支线开始复用旧资源偏移时解析失败，随后重新读取哈希并重新调用 REA，确认安装路径的文件已经变化。本报告不使用失败结果，也不把旧偏移套到新样本。

当前主程序：

- 路径：`A:\Program Files\RepairMaster\RepairMaster.exe`。
- 字节数：`35161616`。
- SHA-256：`b6eabbde9168db50465cdd3d89db8ef85173bfb3bb40bf8b01dc41fc6e03ecf5`。
- REA `inspect_pe_resources` Evidence：`ev_af75e04d7af659f35f4bd09f89b4b398ff51de35177a7e0d2e3a3653815d396e`。
- ZIPRES 文件偏移 `10335636`，长度 `24116816`，SHA-256 `8592829bcdd4af8ade0fd8fe66a41030fa51c58015af1caa2c3a53707776679a`；共 473 个 ZIP 条目。
- 独立字节解析在文件偏移 `34825384` 找到 `VS_FIXEDFILEINFO` 签名及结构版本 `0x10000`，其文件版本字段为 `1.6.1.210`。版本是资源声明，SHA-256 才是本报告的样本绑定。

以下 XML/ZIP/Lua 结果均对新资源范围解析；原生字符串则对该新 EXE 的完整字节做 ASCII/UTF-16LE 精确定位。后者不是反编译控制流。

本支线会话已用 REA `export_evidence_bundle` 导出完整账本至本地忽略目录 `rea-ghidra-20261108-r2/game-evidence.json`：`10824905` 字节、SHA-256 `c926f9139b8468b4181e538768cbd2d171dce7e9ca2f11368a991bf0fae2c25c`，实际 6 条记录，包含本轮旧/新样本资源、优化器资源、完整 JS 父分析、summary 与 trace。已解析导出文件验证完整父分析记录及 graph/semantic_graph 存在；不是将 summary receipt 冒充完整 Evidence。该文件包含目标分析数据，只保存在忽略目录，不随项目上传。

## 2. 三条能力应分别记账

| 能力 | 本轮可见证据 | 尚缺证据 |
|---|---|---|
| 本地运行库/DLL 体检与补齐 | 内嵌 game_fix 的 Lua 字节码、宿主函数 CALL 点、系统目录和 DLL 常量 | 宿主各原语的实际效果、所有条件及真实修复结果 |
| 本机游戏发现、手动路径与启动入口 | 扫描字段、平台线索、路径选择 XML、游戏详情 XML | 完整 native 枚举和判定逻辑、边界与优先级 |
| 按游戏展示的专项工具/权限入口 | game_id/tool_id、工具列表与限制检查 API 字面、工具状态 XML | 真实远端工具目录、规则正文、会员判定及下载/执行控制流 |

不能把第一条已取得的本地 Lua 证明，当作第三条远端规则已经完整恢复；也不能把第二条发现游戏，当作已知道游戏实际依赖哪些运行库。

## 3. 当前原生字节中仍存在的协议线索

下表 offset 均为**文件偏移**，不是运行地址、xref 或已调用接口。URL 模板仅表明客户端包含候选协议，未发送请求。

| 字面数据 | 编码 / 文件偏移 | 可支持的最窄结论 |
|---|---|---|
| `/api/common_bll/v2/game_scan_data` | ASCII / `8480908` | 存在游戏扫描数据接口路径候选 |
| `/api/common_bll/v2/pc/games/%d/fix_tool` | ASCII / `8443184` | 存在按数值参数选取游戏工具的路径模板 |
| `/api/common_bll/v1/game/%d/tool/limit_check` | ASCII / `8445148` | 存在游戏工具限制检查的路径模板；检查参数和返回语义未知 |
| `scan_key` / `scan_val` | ASCII / `8455428`、`8455440` | 候选扫描数据字段名；匹配算子及格式未知 |
| `LocalGameInfo` / `EpicGameItemFileInfo` | ASCII / `8455576`、`8455648` | 存在本地游戏/Epic 记录类型名称线索 |
| `tool_open_state` | UTF-16LE / `8443224` | 工具开启状态字段/配置名称线索 |
| `-filepath` | UTF-16LE / `8443284` 等 | 路径命令行参数候选；实参来源、引用和校验未知 |
| `-hidetool` / `-autorun` | UTF-16LE / `8443340`、`8443360` | 工具隐藏/自动执行参数候选；未证明本分支实际使用 |
| `-nowait` | UTF-16LE / `8445232` | 等待策略参数候选；不能据此判定同步/异步执行结果 |

相邻字符串区还存在 `game_id`、`tool_id`、`tool_error_code`、`position`、`GameToosItem::CommonRepair`、`CustomTool.cpp` 和 `GameToosItem.cpp`。邻接关系不能替代调用关系；没有将这些片段拼成已验证 HTTP 请求或进程命令行。

当前字节内找到 Steam、Epic、Ubisoft、WeGame、Rail 相关名称。它们与本地发现功能相容，但无法证明各平台分支均可达，也不能证明联网规则已经完整加载。对 `vip_free` 做两种编码的精确检索未命中；不能把旧报告的该配置名直接移植到新版本，也不能由负检索否认免费项。

## 4. 当前 game_scan_info 只能确认编码层

当前 `A:\Program Files\RepairMaster\game_scan_info`：

- 长度 `1540096` 字节，SHA-256 `6873fa5d705a48061b4e915487ded885ae0960509ed6bb6315d71e5050f94b8b`。
- 全文件通过 `[0-9a-fA-F]+` 匹配，可按 hex 解码为 `770048` 字节。
- 解码长度能被 16 整除。

没有取得明文 schema、游戏目录或依赖规则，也没有建立该文件与 `game_scan_data` 响应的写入调用链。hex、高熵或块大小特征都不足以证明 AES、ECB、具体密钥或“先压缩后加密”；文件也可能具有其它封装。旧报告称其“很可能为 AES 加密接口响应”仍只能保留为未证实假设。

## 5. 游戏路径、工具列表与会员标记的 UI 结构

| 当前 ZIP 内文件 | SHA-256 |
|---|---|
| `language/zh-cn.xml` | `b4cd898bdbd97c8c262e5dd23c4a249cc4f3101548fd9af6f506a5659289c852` |
| `xml/game_detail.xml` | `e6a713c12318bcdbb116254874f2a9b8ce5bfdd0dfb4c792268efdb7d187bf64` |
| `xml/GameToosItem.xml` | `3be7c3e7e61feb1c4ca8d8e1f33414380b52c9ad3f0c0e583d041b3d704a9247` |
| `xml/ChooseGamePathWindow.xml` | `98913ee4bd4c28a0c8767837cc82242b5d6059ec263c75e2f1bb2bc598e1bc7f` |
| `xml/AllToolsHost.xml` | `ae9575a2cb24c6109fbd7664fae113036a2a6c739c50ccc49450393967aff9d6` |
| `xml/vip_dialog.xml` | `d4b51e42f6ec7e5eb06d16603756b6bbce784ab2516454d761e3c1cb38cb18fc` |

确定的静态关系：

- 游戏详情页有 `game_tools_host`、`tool_toggle`、`tool_feedback`，也有 `start_game`/`start_game2` 和手动/详情入口。工具列表与启动游戏是不同控件。
- `GameToosItem.xml` 为同一工具行声明名称、图标、开关、已开启状态、更新提示、下载中区域、点击覆盖层及会员徽标。`toolitem_sw`、`toolitem_status`、`toolitem_newupdate`、`toolitem_downloading`、`toolitem_vip` 均初始隐藏。说明该模板能够表达多种工具状态，不能证明每项都具备这些状态或哪些工具仅限会员。
- `AllToolsHost.xml` 含全部工具容器和申请工具按钮。语言资源的“1000+”是宣传文案；本地没有得到可核对的 1000 项目录，因此不把该数当成已确认功能数量。
- 路径窗口含平台按钮容器、浏览文件按钮、自动搜索按钮、多版本容器、路径输入框及确认按钮。输入框静态 `maxchar=50`，确认按钮静态 `enabled=false`。未定位宿主更新逻辑，不能断言实际路径被截断到 50 字符，也不能声称所有发现结果都必须经过手动确认。
- 路径窗口还含“不影响加速效果”一类沿用文案。文案不能证明本工具实现了网络加速。
- 当前语言资源含付费会员提示和会员中心入口，`vip_dialog.xml` 含修复按钮。这只能证明付费提示界面存在，不能确定限制发生在点击前、服务端授权、下载前还是执行前。

当前 `game_detail.xml` 与 23 号旧样本记录的哈希不同，不能照搬旧版布局状态；game_fix 与 global 的字节一致性单独核查如下。

## 6. 本地 game_fix 与旧版相同，但它不是远端游戏专项目录

| 新 ZIP 内成员 | 内层 Lua 字节数 | 内层 Lua SHA-256 | 与旧清单 |
|---|---:|---|---|
| `scripts/game_fix/game_fix_check-2.data` | 4930 | `d4623ca958fc8abbb4b01cfb0abe3966ae4287a78b66c359e905aa82184cad2d` | ZIP 本身及 Lua 内容均相同 |
| `scripts/game_fix/game_fix_process-2.data` | 5762 | `f9899ef3b65e8d9aac4be31e1c618ae565f451ec8f1699834808f7a49eddf800` | ZIP 本身及 Lua 内容均相同 |
| `scripts/global.data` | 125410 | `ac1bfd07fb7732c3b54f4af5fa21ad6e8619af15d234d1039720cae390651688` | ZIP 本身及 Lua 内容均相同 |

旧清单来源：[repairmaster-inventory-2026-11-03.json](repairmaster-inventory-2026-11-03.json)。先验证新内层 SHA 与旧值一致，再复用旧输入调用纯字节解析器；没有运行 Lua VM。复用解析器 `A:\A_workspace\REA-RepairMaster\lua\luac_tool.mjs` 的 SHA-256 为 `f3476e4e77272e5d5d1cc3fec9806b0c3a1a74b439eae191da38a4e5b6b7778b`，只截取数据解析函数，不执行其 CLI 写文件分支。首次加载因 shebang 处理失败，移除 shebang 后解析成功；失败结果未作为证据。

按零起始 PC 解码得到的明确函数绑定/CALL 点：

| process 子 Proto / 原始行范围 | PC | 调用点事实 |
|---|---|---|
| `0.0` / 12–78 | 2 | 调用全局 `E_getfixlist`，参数从全局 `UUID` 取得 |
| `0.2` / 115–212 | 90、135、197、248、266、329、374 | 调用全局 `m_DownLoadFile` |
| 同上 | 102、153、210、284、341、386 | 调用全局 `CopyFile` |
| 同上 | 110、170、220、301、349、401 | 调用全局 `E_ShellExcute` |

这里只登记 CALL 目标和位置，不将简化线性寄存器跟踪得到的残留 URL 前缀、动态拼接路径或 `/s` 前缀误称完整实参；没有求解所有 CFG 可达性和错误分支。

该 Proto 的常量同时包含系统目录、架构分类、运行库 DLL 名、下载路径类别、`regsvr32.exe` 和隐藏窗口模式名称。check 的报项前缀与 `11832dx`/`11864dx` 分类也可见。结合上述明确 CALL，可以把这条本地能力缩小为“宿主选定修复项后的 DLL 文件补齐/执行链候选”。不能据此宣称它是每个 `game_id` 的依赖检查，也不能证明任何下载、复制或注册实际成功。

## 7. 历史网页缓存的证据边界

本轮对历史 `A:\A_workspace\REA-RepairMaster\webui\js` 调用 REA `analyze_javascript_application`，静态解析 `chunk-f000007.js` 与 `chunk-f000008.js`，未运行 bundle。目录身份 SHA-256 `879b882bc54d8abf018544973894a141ed162a12797b77a8626b45a68f41a830`：

- 完整父 Evidence：`ev_6da509d6345f82b3a705459e373394744aaa2e56238535a928d1384cb6549401`。
- summary Evidence：`ev_bbf1019277463b57e28618bec693c418630b7b73250a2a89f7f3dd4aff151981`。
- `chunk-f000007.js`：143332 字节，SHA-256 `f290241c6bf4f3830d8ffcbd39ff2f361f5df7dc297c3440a411f741bad9c8f6`。
- `chunk-f000008.js`：55157 字节，SHA-256 `95d7bff6eafd081aaeb179ce9ec247fe39d2d1e1411769e2055b6b5c874396eb`。

在 chunk-f000007 的静态 JS 中可见：会员身份变化会派发 `AUTH_IDENTITY_CHANGED`；订单构造收集 SKU、customer.user_id、units、coupons；本地将订单二维码状态设置为当前时间加 300000ms。这些是历史支付前端的客户端逻辑，不是游戏修复会员权限的服务器规则；本地倒计时也不证明服务器支付失效时间。

以 `AUTH_IDENTITY_CHANGED` 作精确字符串 seed 的 REA trace 返回 no-match，Evidence `ev_dae5de97fbe99173df8cec1a4a6b63a3a49e91101be891924eaeeab1344ef031`。源图 partial，语义 unknown 达到预算，5 个库存源文件未分析；因此没有用该负结果推断事件不存在，更没有据此宣称游戏专项前端不存在。此处 JS 是历史提取物，未证明属于当前 EXE，也未证明等于服务器当前版本。

另对六个 `chunk-f000003.js` 至 `chunk-f000008.js` 的有限精确检索，未找到 `fix_tool`、`limit_check`、`game_scan` 或 `mbQuery`。这仅说明在这些文本中未见相同拼写，动态构造、未缓存页面和 native 处理仍未知。

## 8. 日志能证明什么

本轮只读 `A:\Program Files\RepairMaster\log\RepairMaster.log`，长度 `21322` 字节，SHA-256 `4bdc388a5aef66fa28056c97d05ed0b25bdd45dbdc93e3d669ef874e74936245`。日志同时包含 11 月 1 日和 11 月 8 日记录，不能假设全部由当前 EXE 生成。

- 第 38、42、48、54、58 行记录兑换/支付 WebView 页面加载状态 200；这支持“磁盘日志记载页面加载”，不证明支付成功、会员已购买或具体工具被拒绝。
- 第 5、23、179、190、198、212 行记录 login_status HTTP 401；没有将 401 推断成未付费、访客身份或具体会员过期原因。
- 本轮选定的 GameScan/game_scan/GameToos/CustomTool/limit_check/fix_tool/会员/WebView 日志关键词范围内，没有取得工具列表响应正文或成功执行专项工具的记录。

报告不复制带查询参数的页面 URL 或任何认证值；仅记录事件位置、状态和页面类别。

## 9. 需要收回或缩小的旧断言

参考历史文件 `findings-webui.md`（SHA-256 `fd7a134b82174fcbf357fb7b6f7e0617f8ff1177c1f7bf16ab61290ccfd47c6c`）和综合报告（SHA-256 `12d9bb01eadce4567f7f805c63c294361496968b3b7a8bfbf892f94c95df86e8`）：

1. “规则 100% 内置”：81 个已提取 Lua 的有限字符串检索不能覆盖 native、远端数据及 HDO1。应改为“该批本地 Lua 已提取，不证明规则全集”。
2. “发现 decrypt 错误字符串即证明远端加密 Lua 通道”：还缺请求、响应到 LuaRunner 的数据流与可达调用，保留假设。
3. “game_scan_info 是 AES 接口响应”：本轮只能证实 hex 编码，算法、来源和明文均未证实。
4. “1000+ 修复工具已提供”：目前是本地营销资源声明；缺实际工具目录和逐项功能证据。
5. “付费提示出现即证明工具服务器拒绝”：支付页面的提示可以由客户端构造，缺会员判断值、对应工具和服务端结果。

## 10. 与 GameFixKit 对应及剩余缺口

当前 GameFixKit 的 `game_discovery.py` 含 Rail/Tencent 注册项、受限卸载项回退和 UWP manifest 解析；原有 `detect.py` 负责其它游戏平台发现。`game_checks.py` 通过 `parse_pe`、`runtime_hints`、`inspect_game` 给出 PE 架构/导入依赖线索和平台验证指引。这些是本地只读检查，不能记作复现 RepairMaster 的云端 game_id 映射、工具目录、会员授权或专项修复脚本。

本轮未改任何 GameFixKit 检测、修复、UI 或会员功能代码；也没有为对齐而引入第三方工具下载或隐藏执行参数。

后续最小调查入口：在匹配当前 SHA 的 native 分析中，分别沿 `GameToosItem::CommonRepair`、工具限制路径、`scan_key/scan_val` 使用点追踪；确认请求体、结果检查、下载校验、命令参数拼接与错误返回之后，再建立端到端行为结论。服务端规则正文及实际会员限制若没有可用的本地留存响应，本轮保持未知，不联网补齐。
