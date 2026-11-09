# CHANGELOG

## 2026-11-09（GameBoost 套餐发布）

### 功能

- 新增组合计划 `game-boost`：一次接入桌面 `GameBoost.bat` 的四项偏好（游戏模式=1、关闭 GameDVR 后台录制、关闭应用捕获、开启 HAGS）并切换高性能电源；电源沿用 `power_scheme` 备份/复核，注册表逐项先备份后写入。
- CLI 增加别名 `boost` / `gameboost`；合并三项配置功能后，`plan` 现列出 49 个计划；GUI 工具栏新增「游戏加速」入口，与「修复选中项」共用确认、提权与备份流程。
- `detect()` 新增只读「游戏加速套餐」行（信息级）：有任一待调整项或电源待切换时才提供修复入口。

### 质量

- 新增 `tests/test_boost.py` 13 项：白名单与管理员/重启约束、与 `setting-gamemodoff` 的方向互斥、干跑零写盘、备份先于写入、逐条精确回滚（含电源）、缺失/错类型不创建、快照不一致拒绝写入、单项写入失败不中断其余目标、电源失败隔离、方案 GUID 不可读时不切换。
- 与 `.bat` 的差异：不创建系统还原点、不生成 `undo.bat`/`.reg`、不执行 `reg import`；缺失值不创建；HAGS 需管理员并重启。
- 本次发布完整 unittest 295/295、selftest 9/9、scan / dry-run / `gui --smoke` 全绿（见 `docs/VERIFICATION.md` 与 `docs/evidence/44-local-changes-publish-2026-11-09.md`；35号记录保留最初接入时的167项历史验收）。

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
