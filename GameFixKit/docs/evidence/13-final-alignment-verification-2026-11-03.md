# 2026-11-03 功能扩展最终回归

解释器：D:\Dev\Path\Python\python.exe（3.13）；工作目录 D:\Projects\OpenSource\GameFixKit。context-mode Python 子进程运行，PYTHONUTF8=1、PYTHONDONTWRITEBYTECODE=1、GAMEFIX_HOME 指向临时目录。此文件为实际执行摘要，不是完整控制台转录。

| 命令 | 结果 |
|---|---|
| python -m unittest discover -s tests -v | rc=0，Ran 114 tests in 10.802s，OK |
| python -m gamefixkit selftest | rc=0，9/9 PASS |
| python -m gamefixkit scan | rc=0 |
| python -m gamefixkit scan --json | rc=0，107 findings / 16 games，detect-error=[] |
| python -m gamefixkit repair proxy-reset --dry-run --yes | rc=0，报告 2 个注册表备份计划，ProxyEnable/PAC/两种连接标志预览，无修改 |
| python -m gamefixkit gui --smoke | rc=0 |
| git diff --check | rc=0 |

JSON 顶层为 app/findings/games/system；finding 字段为 category/code/detail/evidence/repair_id/status/title。

额外独立 CLI 进程：新临时父目录下 GAMEFIX_HOME=absent；代理干跑 rc=0、home_absent=True；game-check 临时目录 --store Steam --json rc=0/status=info，home_absent=True。

新增回归分布：运行环境 12、网络/离线/连接 16、下载代理 4、设置 7、游戏 PE/目录 13、发现 9、专项 CLI 2、高风险/hosts 安全 9，以及先前 dry-run 4。结合原 38 项共 114 项。

允许副作用：临时 GAMEFIX_HOME/测试 fixture，HKCU\Software\GameFixKit 探针恢复，本机回环 HTTP。安装器、服务、hosts、代理和 netsh 修复均使用 mock 或假文件/假注册表；无真实系统修复、无第三方依赖、无测试外网请求。

受限 shell 首次尝试被 Windows 应用 sandbox 阻止 HKCU 写（WinError5）与 loopback（WinError10013），失败记录保留在 11-alignment-verification-2026-11-03.json。没有删测或 skip；在具备项目允许测试能力的 context-mode 环境完整重跑后全部通过。两环境对注册表的可见性不同，scan 数量可不同。

功能验收范围：30 个 plan（7 基础+23 可选设置），11 核心/网络服务，94 个 DirectX 目录文件名。只读与可修复分别记录；剩余不透明专项载荷/远端规则/动作差距见 ALIGNMENT_STATUS.md，不作为已对齐计数。
