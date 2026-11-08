# 专项优化载荷与功能映射复核（2026-11-08）

本轮为只读静态分析，使用 REA `inspect_pe_resources` 与 Python 标准库 `zipfile / hashlib / struct / ElementTree`。未运行目标程序、优化器或载荷，未执行系统修复，未下载工具，未尝试猜测 ZIP 密码或恢复密钥。没有将专有脚本、反编译代码或载荷正文复制到项目。

## 1. 当前安装样本与证据层次

| 样本 | 文件字节数 | SHA-256 | 本轮 REA Evidence |
|---|---:|---|---|
| `A:\Program Files\RepairMaster\RepairMaster.exe` | 34466832 | `1f794afef75408e3e67961cb2f2541f1fb16534e85f48c223c9a4948c81eff52` | `ev_0e86d7851d34985b6b4f0c3665c7b7c69d734f8d939aec736ddfb7d3fd76ea30` |
| `A:\Program Files\RepairMaster\BmOptimizer.vmp.exe` | 14286864 | `90f2e04f601a7ce36efb23bdf653af5bf03b3b951a76736cd8e9df6f770caf53` | `ev_8595dd8c3d6bf4635115569fc303373ba2a698f055e4a4f51dcba7b7499f40cc` |

两次资源调用均成功，摘要和 Evidence ID 与既有记录一致。主程序是 x86 PE，优化器是 x86_64 PE。优化器资源表只有一个 manifest 资源：这不说明其代码没有其它功能，也不能据此确定主程序和优化器间的调用方式。

补记：后续 28 号调查发现安装路径主程序已更换为另一个 SHA，本报告只对本节旧样本有效。上述两条完整资源 Evidence 已包含在本地忽略目录 `rea-ghidra-20261108-r2/game-evidence.json` 的 6 条实际导出记录中；文件 `10824905` 字节，SHA-256 `c926f9139b8468b4181e538768cbd2d171dce7e9ca2f11368a991bf0fae2c25c`，不上传目标分析数据。

REA 确认主程序 `ZIPRES / IDR_ZIPRES / 2052` 的文件偏移为 `10316180`，长度 `23442328`，资源 SHA-256 为 `7bf2ebd17621c8632ffa1a38a5fc09e79482bd5c390ee5856d9e8eb8943110c0`。以下 ZIP、XML、HDO1 事实是对该范围的独立标准库解析结果，不冒充 REA 反编译或执行观察。

## 2. 本轮新增确定事实

1. `metadata.data` 内部目录可以读取：唯一成员名为 `metadata.json`，声明未压缩大小 **38304** 字节；内容仍受 ZIP 加密保护，没有取得 JSON 正文。
2. 33 个专项 ID 不仅有显示名称，也各有一个 `res_desc_<ID>` 功能说明。可以细化软件**宣称**调整的领域，但说明文字不是实际注册表/API/命令证据。
3. 66 个 HDO1 文件逐一与旧清单比对，**66/66 长度与 SHA-256 一致**。本轮没有发现新的载荷版本或缺失配对。
4. 静态 UI 存在优化进度、详情、停止区域及重启入口；未建立按钮到载荷执行/撤销的宿主控制流。

## 3. 33 对载荷和本地化说明的对应

逐个取 `ops_release/apply-<ID>.bin`、`ops_release/revert-<ID>.bin`，并以同一个 ID 关联 `language/zh-cn.xml` 的 `res_<ID>` 与 `res_desc_<ID>`。33 个 ID 均有且只有本轮集合中的一对文件，并均存在这两类文本记录。下列“宣称范围”是对资源说明的概括，**不是载荷行为验证**。完整载荷长度与哈希继续引用 [既有清单](repairmaster-inventory-2026-11-03.json) 的 `optimizer_pairs`，避免另建重复账本。

| ID | 功能标签 | 资源说明宣称的范围 / 本轮处置 |
|---|---|---|
| `BA3iRV167Cw4` | 优化网络性能 | Windows 网络、适配器行为、卸载、QoS、TCP；不能据此列出实际修改项 |
| `BM4LwJ5R95Jj` | 优化集成的英特尔GPU | 集成显卡设置；无寄存器、驱动配置或 API 证据 |
| `c80eOomhtZ0b` | 优化Radeon控制面板设置 | 覆盖层、更新提示、网页内容与驱动后台功能 |
| `cfTQ5wyHkhUX` | 禁用Windows游戏栏 | 游戏栏覆盖层；不确定是否涉及录制、服务或包 |
| `cPR2Xd3otCnq` | 优化图形展示延迟 | Windows 图形呈现与调度 |
| `dJ6ked6RNg2j` | 禁用 VBS 和 Hyper-V | 安全边界相关，仅记录标签，不分析关闭实现 |
| `ee5f9Kf8HqO9` | 禁用Windows服务 | 未列明服务清单；不可将 80 字节长度字段解释成服务操作数 |
| `eigRihpL4zIh` | 恢复传统启动菜单 | 旧式启动菜单、F8 高级启动入口；实际启动配置未知 |
| `eujQNPckJ528` | 禁用Windows Defender | 安全软件相关，仅记录标签，不分析关闭实现 |
| `GmENQNmBiQQQ` | 设置视觉效果以提高性能 | 减少部分动画和视觉效果；具体保留项未知 |
| `hrLbuVGjy3Qb` | 启用现代Windows内存管理 | 明确提及 Segment Heap；没有目标应用列表、作用域或写值证据 |
| `IblEsgTjopQW` | 禁用浏览器硬件加速 | 浏览器 GPU 加速；不确定覆盖哪些浏览器及其配置文件 |
| `IQlzkA45RREL` | 优化Windows资源管理器 | 多项资源管理器设置；具体项未知 |
| `jfZUbelAjgbx` | 禁用休眠 | 休眠与磁盘空间；命令与恢复语义未知 |
| `jh8P3TS8RlPm` | 禁用动态中断引导 | 中断路由与活动电源计划；没有硬件适用性或收益证据 |
| `JYoNZ2MNg7Nt` | 优化存储和内存 | 驱动器、I/O、内存管理、存储相关设置 |
| `NwJhRblbKVp1` | 禁用Superfetch（Sysmain） | 预加载服务；实际启动类型或停止方式未知 |
| `oBY409HXW27Q` | 禁用 OneDrive | 同步后台；不确定是策略、进程还是软件包操作 |
| `PsawglO5BDF0` | 优化NVIDIA性能 | 驱动与控制面板设置；具体 profile/属性未知 |
| `puLmzTLNzeo8` | 禁用大发送卸载 | 延续网卡硬件卸载排除范围，仅记映射 |
| `QuxXAjadzrlN` | 启用旧版NVIDIA锐化 | 恢复旧式图像锐化入口；具体版本条件未知 |
| `sf8e3svzeRcP` | 优化鼠标 | 延续外围设备排除范围，仅记映射 |
| `sGYwUQ0HeRkk` | 减少Windows后台活动 | 说明明确包含后台服务、计划任务和兼容性功能；不表示已证明有删除/禁用调用 |
| `sPqAZA6x4fZU` | 优化消息信号中断 | 延续外围设备排除范围，仅记映射 |
| `u6w2vdyd1dWt` | 禁用缓解措施 | 安全边界相关，仅记录标签，不分析关闭实现 |
| `v6nS2IPNIQ6P` | 禁用Xbox | Xbox 相关功能和服务；无具体列表 |
| `VTdsEuH8c2aA` | 优化设备亲和性 | 延续外围设备排除范围，仅记映射 |
| `W91Su4RbifsF` | 增强NVIDIA隐私 | 驱动的数据收集与遥测后台功能；实际操作未知 |
| `wb3BPCsseQZA` | 优化浏览器背景 | 说明明确点名 Chrome、Edge 的后台活动 |
| `ygyrHPYKTpEJ` | 优化帧率和输入延迟 | 游戏、输入、调度、计时器、优先级 |
| `yS4CuIgA1Pko` | 优化AMD GPU设置 | AMD 显卡设置；未证明与 Radeon 控制面板项的执行边界 |
| `yxXsSutE4tA1` | 启用最大性能电源模式 | 电源配置与节能行为；实际 scheme 和恢复方式未知 |
| `ZKdZuQljeDI6` | 禁用全屏优化 | Windows 全屏优化；未确定按应用还是全局作用域 |

`language/zh-cn.xml` SHA-256：`a52a9ff097261852a004bdeb1106ab54cd8294367a16e48682673c51e627bcea`。上述 ID 对应关系由 XML 和文件名共同建立；不能把“名称匹配”升级为已验证分支可达或实施成功。

## 4. metadata.data 的可见结构

| 字段 | 本轮结果 |
|---|---|
| 外层成员 | `ops_release/metadata.data` |
| 实际字节数 / SHA-256 | `3976` / `ca599181cbd69fce1fdbf973f3307f02a8d3c4fbcfc260fe659e25d8c8df9fc1` |
| 内层格式 | ZIP，开头为 `PK\x03\x04`，无 ZIP archive comment |
| 成员数 / 名称 | 1 / `metadata.json` |
| 通用标志位 | local header 与 central directory 均为 `1`，加密位已置位 |
| 压缩方法 | local header 与 central directory 均为 `8`（DEFLATE） |
| 目录声明的未压缩 / 压缩大小 | `38304` / `3816` 字节；压缩大小字段不等于纯明文压缩流长度 |
| 目录声明 CRC32 | `0x51b6421e`；没有取得明文，故没有校验此 CRC |
| 不提供密码读取 | `zipfile` 返回“encrypted, password required for extraction” |

因此可以确认“ZIP 目录中声明有一个加密 JSON 成员”，不能确认 JSON schema、33 项执行顺序、默认勾选项、适用 OS/硬件、重启标志、互斥关系或恢复所需状态。没有暴力破解，也没有把目录中声明的明文长度当作已解压验证的长度。

## 5. HDO1 封装与撤销配对边界

- `ops_release/` 下共 68 个 ZIP 条目：1 个目录、1 个 metadata.data、66 个 .bin；不是 68 个载荷。
- apply ID 集合与 revert ID 集合完全相等，大小均为 33；无孤立 ID。
- 66 个文件均以 `HDO1` 开头，均满足 `len(file) == little_endian_uint32(file[4:8]) + 104`，该关系用断言逐文件检查。
- 66 个文件 SHA-256 全部不同，且与既有清单逐个一致。apply 总字节数 `768885`，revert 总字节数 `746598`；最小文件 `184` 字节，最大 `607409` 字节。
- 5 对 apply/revert 长度相同：`QuxXAjadzrlN`、`VTdsEuH8c2aA`、`ee5f9Kf8HqO9`、`sPqAZA6x4fZU`、`v6nS2IPNIQ6P`；它们内容摘要仍不同。长度相同不表示操作互逆或无差异。
- 104 字节开销仍不能命名为密钥、nonce、签名或校验值；本轮未证明任何密码算法或明文格式。
- `revert-` 命名只建立**资源配对**。没有证明其恢复的是用户原值、系统默认值，还是另一套固定设置；没有证明它能撤销安装前的任意状态，更没有证明失败中途具有事务性。

## 6. UI 与控制链的可确认部分

`xml/optimize_detail.xml` 包含 `optimize_title`、`optimize_desc`、可滚动的 `optimize_list` 和 `optimize_progress`，与专项优化详情页相符。SHA-256：`258e5e72bdc53fdf237679d54851dc27bee4f7e1ad5e543feab21a27b1df5379`。

`xml/game_detail.xml` 声明 `optimize`、`optimize_detail`、`optimize_detail2`、`stop_optimize`，以及初始隐藏的 `stop_optimize_layout`、`optimize_reboot_layout`。后者包含引用 `res_restart_now` 的 `optimize_reboot` 按钮。SHA-256：`40e1468e035104ce799af5a5a6e0a43b1b7128d5a21a90b4e886096529d3283c`。

语言资源另有优化中、计数格式、部分优化需重启、需重启等状态文本。这支持“产品界面设计有优化进度和重启状态”的结论。XML 中 `stop_optimize` 的初始 text 仍是 `res_optimize`，不能据控件名推断点击后会执行全部 revert，也不能把初始隐藏状态当作运行时可见性。

未解析 native 点击处理、IPC 参数或子进程调用，故以下链条仍未成立：

`优化按钮 -> metadata 项选择/条件 -> apply 载荷 -> BmOptimizer 宿主 -> 原状态备份 -> revert -> 实际恢复`。

## 7. 复核结果与后续最小探针

已回答：当前样本身份；33 对文件的完整性；33 个标签与说明的资源映射；metadata 的可见 ZIP 目录；UI 声明中的进度与重启入口。

部分回答：专项优化“宣称覆盖什么”；apply/revert 的配对关系。前者是资源声明，后者是文件命名和集合关系。

仍未回答：metadata JSON 正文、HDO1 解码器、实际参数与调用、适用条件、备份/撤销实现、失败路径、真实系统效果与性能收益。后续应先在主程序中沿完整字符串 `ops_release\\metadata.data` 的起点追引用和调用，或在已知 UI 处理函数中查选择和派发逻辑；避免再次将受保护优化器全程序冷分析超时当作行为证据。此前候选位置与超时记录见 [12 号调查](12-native-loader-investigation-2026-11-03.md)。

本轮没有修改 GameFixKit 检测或修复行为，因此未新增或重跑实现测试；只运行上述只读解析及结构断言。没有将任何专项项的 GameFixKit 状态改成“已实现”或“已对齐”。
