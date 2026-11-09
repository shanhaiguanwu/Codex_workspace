# 2026-11-09 测试清理与 GUI 验证

## 原因与修复

- 初始默认沙箱验证：154 个测试，6 failures / 13 errors。Tcl 初始化失败、HKCU 探针写入被拒绝；GUI 测试在 setUp 失败前启动的 patch 未撤销，进一步污染 shopping 测试。
- 本机 Python 3.13.3 的 Tcl 文件存在。正常本机权限下，未改代码的 `gui --smoke` rc=0，selftest 9/9，确认 GUI 与注册表失败来自执行环境限制。
- `tests/test_market.py` 用 `self.enterContext` 管理 patch，根窗口创建后立即 `addCleanup`，确保 setUp 中途失败时也清理资源。
- 新增 `test_failed_tk_initialization_restores_backend_patches`，主动令 Tk 抛出 TclError，检查内层测试报告初始化错误，并确认 market.request、shopping.request、messagebox.askyesno 恢复原对象。修复前该回归失败，修复后通过。

## 最终验证

工作目录：`D:\workspace\ChatGPT_workspace\GameFixKit`。
使用本机 Python 3.13.3，设置 `PYTHONUTF8=1`、`PYTHONDONTWRITEBYTECODE=1`、`GAMEFIX_HOME` 为独立临时目录。完整验证在正常本机权限下执行。

| 命令 | 结果 |
|---|---|
| `python -m unittest discover -s tests -v` | 155 tests，14.339 秒，OK，无跳过 |
| `python -m gamefixkit selftest` | rc=0，9/9 |
| `python -m gamefixkit scan` | rc=0 |
| `python -m gamefixkit scan --json` | rc=0，112 findings / 4 games |
| `python -m gamefixkit repair proxy-reset --dry-run --yes` | rc=0，新 GAMEFIX_HOME 执行后仍不存在 |
| `python -m gamefixkit gui --smoke` | rc=0 |

JSON 顶层字段精确为 `app/system/findings/games`；每个 finding 字段精确为 `category/code/detail/evidence/repair_id/status/title`。dry-run 前后对 Internet Settings 与 Connections 的全部值取快照，结果一致。

原始本机验证输出保存在临时目录 `C:\Users\EDY\AppData\Local\Temp\gamefixkit-verify-20261109-52d0kgsv`（可被系统清理），本文件保留结果摘要。

## 范围与限制

只修改测试清理及验证文档，没有修改 GUI 运行代码、系统权限、Python 安装或安全边界。测试仅使用临时文件、回环 HTTP 和许可的 HKCU\Software\GameFixKit 探针并恢复。未执行真实安装、网络栈重置、服务修改或其他系统修复；GUI 检查覆盖构造/销毁与自动化交互，没有人工视觉验收。默认沙箱对 Tcl 和注册表的访问限制仍存在，受限环境失败应与代码缺陷分别记录。
