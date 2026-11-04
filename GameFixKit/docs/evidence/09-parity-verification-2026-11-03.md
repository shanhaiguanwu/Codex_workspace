# 2026-11-03 对齐审计验证记录

工作目录：`D:\Projects\OpenSource\GameFixKit`；Windows 11 10.0.26300，非管理员；Python `D:\Dev\Path\Python\python.exe`。

环境：`PYTHONUTF8=1`、`PYTHONDONTWRITEBYTECODE=1`，`GAMEFIX_HOME` 指向临时目录 `gamefixkit-agent-test-20261103`（context-mode 的临时环境内）。测试仅本机回环 HTTP，安装器/真实修复命令使用 mock；HKCU 探针由测试恢复。

本文件是实际执行结果摘要，不是完整原始控制台转录。

| 命令（python 为上述解释器） | 结果 |
|---|---|
| `python -m unittest discover -s tests -v` | rc=0；Ran 42 tests in 6.663s；OK |
| `python -m gamefixkit selftest` | rc=0；9/9 PASS |
| `python -m gamefixkit scan` | rc=0；23 findings / 13 games |
| `python -m gamefixkit repair proxy-reset --dry-run --yes` | rc=0；只报告 ProxyEnable 写值计划 |
| `python -m gamefixkit gui --smoke` | rc=0 |
| `python -m gamefixkit scan --json` | rc=0；JSON 解析通过 |
| `git diff --check` | rc=0 |

JSON 契约复核：顶层字段 `app, findings, games, system`；finding 字段 `category, code, detail, evidence, repair_id, status, title`。

额外独立进程检查：将 `GAMEFIX_HOME` 设为新临时父目录下不存在的 `absent-home`，执行代理修复干跑，rc=0；`home.exists()` 仍为 False。

新回归 `tests/test_dry_run.py`：

- 逐个运行 7 个计划，网络重置设 `network_reset_ok=True`；伪造缺失 VC++/DX、停用服务和异常 hosts，防止只覆盖“已正常而跳过”路径。禁止下载、注册表创建、真实子进程；每项运行目录仍不存在，hosts 字节不变。
- 离线包预览不启动 Authenticode 验签子进程、不创建运行目录。
- 无数据库时，rollback dry-run 返回无操作，CLI list dry-run 返回空列表，不创建目录/数据库。
- 有数据库时，rollback/list dry-run 前后 DB、目标和备份文件字节完全一致，无新日志目录。

REA 独立证据：主程序资源 14 项、优化器资源 1 项；Evidence ID 与二进制 SHA-256 详见 `repairmaster-rea-2026-11-03.json`。ZIPRES 465 条目、81/81 Lua 与旧产物逐字节一致、33 对优化载荷详见 `repairmaster-inventory-2026-11-03.json`。

未执行 RepairMaster/BmOptimizer/BMFixAgent；未执行真实系统修复。Native 反编译引擎未配置，未验证 HDO1 行为或远端游戏规则；完整功能尚未对齐。
