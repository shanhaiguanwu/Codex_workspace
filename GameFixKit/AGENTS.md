# AGENTS.md — GameFixKit 项目约定（给 AI/协作者）

> 事实真源：本目录 `README.md` / `docs/*.md`。本文件给后续 AI 会话的**硬约束**，优先级高于临时指令。

## 1. 一句话

Windows 个人用的「游戏运行环境体检 + 安全修复」工具：只读检测 + 显式确认 + 先备份可回滚；纯标准库（Python 3.13）。

## 2. 技术栈与目录

| 项 | 约定 |
|---|---|
| 语言/运行时 | Python 3.13（`D:\Dev\Path\Python\python.exe`），**只用标准库**（tkinter/sqlite3/ctypes/urllib/winreg/subprocess） |
| 入口 | `python -m gamefixkit <subcommand>`；GUI 双击 `run_gui.cmd` |
| 代码 | `gamefixkit/{catalog,core,detect,repair,cli,ui,selftest}.py` |
| 测试 | `tests/test_*.py`（unittest）；证据 `docs/evidence/` |
| 文档 | `README.md`（入口）· `docs/{DESIGN,SECURITY,VERIFICATION,ROADMAP}.md` |

## 3. 安全红线（不得违反）

1. **不新增"静默执行/隐藏下载"路径**；所有下载只能来自 `catalog.py` 里的官方 `https://` 地址，或用户 `--offline-dir` 指定的本地文件。
2. **不删除注册表键/服务、不改 ACL、不禁用计划任务、不碰安全软件**；只允许改值/启动类型/启动服务/写 hosts（全部先备份）。
3. 任何**新的写操作**必须接入 `Executor._record()`（备份库）+ `repair.rollback()` 支持；`dry-run` 必须零写盘（不建 DB、不下载、不执行）。
4. 高风险动作（网络栈重置、重启类）必须：单独 plan + 显式 flag + 二次确认 + 文档标注不可逆。
5. 新增第三方依赖前**先问用户**；默认只加标准库。

## 4. 修改后必须做的验证

```powershell
cd D:\Projects\OpenSource\GameFixKit
$env:PYTHONUTF8='1'; $env:GAMEFIX_HOME="$env:TEMP\gamefixkit-agent-test"
python -m unittest discover -s tests -v      # 必须全绿
python -m gamefixkit selftest                # 必须 9/9
python -m gamefixkit scan                    # rc=0，JSON 结构不变
python -m gamefixkit repair proxy-reset --dry-run --yes   # 必须无写入
python -m gamefixkit gui --smoke             # rc=0
```

- 改了检测/修复行为：同步更新 `docs/VERIFICATION.md`（命令+结果）与 `docs/evidence/`。
- 改了安全边界：同步 `docs/SECURITY.md` 与 README「安全边界」。
- **禁止**在自动化/测试里执行真实修复（安装包、网络栈重置、改系统服务）。

## 5. 测试允许的副作用

- 只允许写：`GAMEFIX_HOME` 指向的临时目录、`HKCU\Software\GameFixKit\*` 下探针值（测完恢复）。
- 不允许：写 HKLM / 系统目录 / hosts / 服务；不允许联网（测试用本机回环 HTTP）。

## 6. 已知坑（改代码前先看）

- Windows 中文输出需 `PYTHONUTF8=1`，否则控制台 GBK 乱码/报错；
- `sc query` 输出是 OEM 代码页，解析只依赖 ASCII token；
- VC++ 卸载项有 2022/v14/Additional Runtime 多种命名，`classify_vc_entry` 的正则必须覆盖（已有回归用例）；
- `d3dcompiler_44..47` **不在** DirectX Jun2010 包内，不要承诺用 `directx` 修复项解决；
- tkinter UI 更新只能走主线程（项目用 `queue + after`）。

## 7. 与「暴喵修复匠」分析的关系

本工具的功能思路来自对安装态软件的分析（`A:\A_workspace\REA-RepairMaster`），但**没有复制其代码/脚本/密钥/私有接口**，并且**刻意反向设计**：不做静默执行、不删键、不禁计划任务、不碰安全软件；所有改动可回滚。
