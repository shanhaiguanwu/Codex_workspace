# 案例：CS2 启动崩溃 — AVX-512 与 Hyper-V 的 XCR0 不一致（0xC000001D）

- 日期：2026-11-01（诊断与修复）
- 机器：MECHREVO Jiaolong（MRID6）· AMD Ryzen 7 7745HX · RTX 4060 Laptop · Windows 11 26H2（build 26300.9711）
- 现象：用户报告「CS2 启动不了」；Steam `dumps` 里 **16 个 `crash_cs2.exe_*.dmp`**，CS2 另有 `cs2_*_crash.mdmp`

## 1. 结论（根因）

**CS2 的 `tier0.dll` 用「原始 CPUID」判定 AVX-512 可用，但本机 Hyper-V 正在运行、XCR0 中 ZMM/opmask 状态未启用 → 执行第一条 EVEX 指令即 #UD，崩溃码 `0xC000001D`（ILLEGAL_INSTRUCTION）。**

- 崩溃点固定：`tier0.dll + 0x676D0`，字节 `62 F1 7E 48 6F 09 …`（EVEX `vmovdqu32 zmm` 拷贝循环）；
- 原始 CPUID leaf 7：`AVX512F=1`（CPU 确实支持）；
- `XCR0 = 0x7`：只有 SSE/AVX 状态，**ZMM_Hi256 / opmask / Hi16_ZMM（0xE0）全未启用**；
- `IsProcessorFeaturePresent(AVX512F)=False`（Windows 知道不可用）；
- `HypervisorPresent=True`、`hypervisorlaunchtype=Auto`、VBS 启用 → Hyper-V 向 guest 报告 CPUID 能力，但不暴露 AVX-512 的 XSAVE 状态；
- 受控验证：`tools/avx512_trap_probe.py` 在子进程执行一条 `vmovdqu32 zmm` → 进程报 `0xc000001d`（与 CS2 完全一致）。

> 依据：Intel SDM Vol.1 §15.2 与 BoringSSL 补丁说明 —— **只要 XCR0 的 ZMM 位不全，任何 EVEX 指令都 #UD**（即使只用 128/256 位也如此）。tier0 的检测少了一步 XCR0 校验，属于游戏侧缺陷；Hyper-V 屏蔽属预期行为。

## 2. 时间线

- 2026-11-01 01:24 CS2 更新（`game\csgo\steam.inf` mtime）→ 01:29 起开始崩溃；
- 昨天/今天共 16 次崩溃，全部同一签名；
- 本机未安装 WSL2/Docker/Sandbox/模拟器，Hyper-V VM 数量 **0**；内存完整性本来就关。

## 3. 处置（可逆）

1. 管理员执行：`bcdedit /set hypervisorlaunchtype off`（本机无 `vsmlaunchtype` 项）；
2. 重启；
3. 重启后双击 `tools/cs2fix/verify_after_reboot.cmd`：自动检查 `HypervisorPresent=False`、AVX-512 探针恢复、受控指令不再 #UD，并提示启动 CS2；
4. 回滚：双击 `tools/cs2fix/restore_hypervisor.cmd`（`bcdedit /set hypervisorlaunchtype auto`）+ 重启。

## 4. 影响与边界

- 关闭 hypervisor 后：Hyper-V 虚拟机、WSL2、Docker、Windows Sandbox、依赖 WHPX 的安卓模拟器将不可用；VBS 停止（本机内存完整性已关）。本机这些都没有在用，因此代价极小。
- 这不是永久修复：**Valve 应修 tier0 的 CPU 能力检测**（CPU 支持 ≠ OS 可用）；建议向 Valve 反馈本诊断。
- 与 Steam「内容服务器连不上」是两回事（那是网络问题，只影响更新，不影响启动）。

## 5. 复现/验证命令

```powershell
cd D:\Projects\OpenSource\GameFixKit
python tools\avx512_probe.py          # 看 CPUID AVX512F / XCR0 / HypervisorPresent
python tools\avx512_trap_probe.py     # 受控执行一条 AVX-512 指令（子进程），看退出码
python tools\parse_minidump.py "A:\Program Files\Steam\dumps\<最新>.dmp"
python tools\dump_modules.py "A:\Program Files\Steam\dumps\<最新>.dmp"
python tools\pe_bytes.py "A:\Program Files\Steam\steamapps\common\Counter-Strike Global Offensive\game\bin\win64\tier0.dll" 676D0 48
```

## 8. 第二轮复测与处置（2026-11-01 23:31）

**第一轮（只关 hypervisorlaunchtype）复测失败**：
- `HYPERVISORLAUNCHTYPE=OFF` 已生效，但 `HypervisorPresent=True`、VBS 状态=2；
- 事件日志：开机时 `Microsoft-Windows-Hyper-V-Hypervisor` **ID 1「虚拟机监控程序已成功启动」**（23:31:19）+ VmSwitch 初始化。

**原因**：VBS 主开关 `EnableVirtualizationBasedSecurity=1` 会强制启动 hypervisor，覆盖 `hypervisorlaunchtype=Off`；`Scenarios\WindowsHello Enabled=1`（Windows Hello ESS）也依赖 VBS。

**处置（第二轮）**：
1. `bcdedit /set vsmlaunchtype off`（原本无此项，已验证支持）；
2. `EnableVirtualizationBasedSecurity=0`、`Scenarios\WindowsHello\Enabled=0`（原值备份 `cs2-fix\vbs-original.json`）；
3. 再次重启 → `tools/cs2fix/verify_after_reboot.cmd` 验证。

**副作用**：Windows Hello 增强登录安全关闭（可能需密码/重设 PIN）、VBS 保护停止、Hyper-V/WSL2/Docker/Sandbox/模拟器不可用。回滚 `restore_hypervisor.cmd` 已同步更新为恢复这些注册表值。

## 9. 第三轮：真正的屏蔽层是 `XSAVEREMOVEFEATURE`（2026-11-01 23:45 复测）

**第二轮重启后**：`HypervisorPresent=False`、VBS=0、无 hypervisor 启动事件 —— 但 **XCR0 仍为 0x7**、`IsProcessorFeaturePresent(AVX512F)` 仍 False。

**新发现**：`winload.efi` 支持 `/XSAVEREMOVEFEATURE=`、`/XSAVEADDFEATURE0..7=` 等 XSAVE 特性策略参数（Windows 11 26H2 新增）；本机 BCD 中：

```
xsaveremovefeature      18446744073709551608   (= 0xFFFFFFFFFFFFFFF8 = -8)
```

`-8` 表示**移除 XSAVE 第 3 位及以上的全部特性**（只保留 x87/SSE/AVX 低 3 位）——与实测 `XCR0=0x7` **精确吻合**。这才是 AVX-512 不可用的直接开关（Hyper-V 只是并存的另一层；两者都已排除后仍被它屏蔽）。

**处置（第三轮）**：
- `bcdedit /set xsaveremovefeature 0`（不移除任何 XSAVE 特性）；
- BCD 存储已导出备份：`A:\A_workspace\REA-RepairMaster\cs2-fix\BCD-backup-20261101-235128`；
- 原值（-8）记录在 `vbs-original.json`，回滚脚本 `restore_hypervisor.ps1` 已同步；
- 重启后验证：预期 `XCR0=0xE7`（含 ZMM 位）、`IsProcessorFeaturePresent(AVX512F)=True`、受控 EVEX 指令可执行、CS2 可启动。

> 注：`-8` 的写入者未查明（GamePP/修复匠目录未发现该字符串；Windows 26H2 可能在新装/更新时按平台策略写入），但这不影响修复：BCD 值已显式覆盖为 0。

## 10. 最终验证：CS2 成功启动（2026-11-02 00:07，第三次重启后）

- `XSAVEREMOVEFEATURE=0` 已生效；`HypervisorPresent=False`、VBS=0、无 hypervisor 启动事件；
- **AVX-512 恢复**：`XCR0=0xE7`（opmask/ZMM_Hi256/Hi16_ZMM 全开）、`IsProcessorFeaturePresent(AVX512F)=True`、受控 EVEX 指令退出码 0；
- **CS2 实测启动成功**：`steam://rungameid/730` → 约 40 s 后 `cs2.exe` 出现（PID 14180，内存 3.9 GB，窗口「反恐精英：全球攻势」），观察 80 s 无崩溃；
- **无新增崩溃转储**：Steam dumps 与 CS2 mdmp 数量保持 17/17 不变。

**当前系统状态（修复后）**：

| 项 | 值 | 说明 |
|---|---|---|
| `hypervisorlaunchtype` | Off | Hyper-V 虚拟机/WSL2/Docker/Sandbox/WHPX 不可用 |
| `vsmlaunchtype` | Off | — |
| `EnableVirtualizationBasedSecurity` | 0 | VBS 停止（内存完整性原本就关） |
| `Scenarios\WindowsHello\Enabled` | 0 | Windows Hello ESS 关闭（可能需密码/重设 PIN） |
| **`xsaveremovefeature`** | **0** | 真正开关；原值 -8（移除 XSAVE 高位特性） |
| BCD 备份 | `cs2-fix\BCD-backup-20261101-235128` | 可 `bcdedit /import` 还原 |

**注意**：若以后 Windows 功能更新或某些“优化/安全”工具又把 `xsaveremovefeature` 写回 `-8`，CS2 会再次崩溃。届时运行 `tools/cs2fix/enable_avx512.ps1`（管理员）再重启即可。

**可选的进一步优化（未做）**：现在 `xsaveremovefeature=0` 后，Hyper-V/VBS 也许已不再是屏蔽源（此前两者同时存在，无法单独归因）。如果希望恢复 VBS/Hyper-V 的安全特性，可以尝试：恢复 `hypervisorlaunchtype auto` + VBS=1（保留 `xsaveremovefeature=0`）→ 重启 → 用探针看 `XCR0` 是否仍为 0xE7；若仍是，则可在保留虚拟化的前提下玩 CS2。此测试需要 1-2 次重启，暂未执行。
