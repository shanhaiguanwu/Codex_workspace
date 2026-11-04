# CHANGELOG

## 0.1.1 — 2026-11-01（诊断工具补充）

- 新增 `tools/` 诊断工具（纯标准库）：
  - `parse_minidump.py` / `dump_modules.py`：读 Windows/Steam minidump，输出异常码、故障模块、模块清单（**用于 CS2 崩溃定位**）；
  - `pe_bytes.py`：按 RVA 读 PE 字节（查看崩溃指令）；
  - `avx512_probe.py` / `avx512_trap_probe.py`：检查 CPUID vs XCR0 的 AVX-512 可用性，并在子进程内受控执行一条 EVEX 指令验证 #UD；
  - `scan_switch_strings.py` / `scan_cpu_strings.py`：扫描 PE 中与 CPU 特性/命令行开关相关的字符串。
- 新增案例文档 `docs/cs2-avx512-hyperv.md`：CS2 在 Hyper-V 下因 XCR0 缺 ZMM 位执行 AVX-512 触发 `0xC000001D` 的完整诊断与可逆处置（`tools/cs2fix/`）。

## 0.1.0 — 2026-11-01

首个可运行版本（MVP，个人使用）。

### 功能
- 只读体检：VC++ 运行库（2005–2022，含 2022/v14 新命名）、DirectX 旧组件（83 个 DLL，区分"修复包覆盖/非覆盖"）、.NET 桌面运行时、核心系统服务、网络（代理/hosts/DNS）、系统信息；
- 游戏库扫描：Steam（registry + libraryfolders.vdf + appmanifest）、Epic manifests、Ubisoft、EA/Origin、WeGame（目录启发）；
- 7 个修复项：`vcredist` / `directx`（官方安装包，SHA-256 + Authenticode 校验）、`services`、`net-flush`、`net-reset`（高风险，需显式 flag）、`proxy-reset`、`hosts-restore`；
- 备份库（SQLite）+ 回滚（注册表 / 服务启动类型 / 文件），跨进程持久化；
- CLI（scan/games/plan/repair/rollback/selftest/gui）+ tkinter GUI；
- dry-run 零写盘；`GAMEFIX_HOME` 隔离运行时目录。

### 质量
- 38 个 unittest（parsers / backup+rollback / download / repair-exec / CLI）全绿；
- `selftest` 9/9（含本机回环 HTTP 下载、注册表写/回滚、CLI JSON、GUI 导入）；
- 真实体检：23 findings / 13 Steam 游戏；7 项 dry-run 全通过；
- 证据：`docs/evidence/`；详见 `docs/VERIFICATION.md`。

### 修正（开发期测试发现）
- VC++ 2022/v14 误报缺失 → 正则覆盖；
- d3dcompiler_44–47 误归"可修复 DirectX" → 标记非覆盖、仅提示；
- dry-run 建备份库/写记录 → 改为零写盘；
- `plan --json` 混入人类可读文本 → 分离输出；
- hosts 默认行误判 → 只把"目标全为 localhost"视为默认；
- 已安装时仍执行安装记录 → 增加跳过逻辑。
