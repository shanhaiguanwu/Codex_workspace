# 第二轮写动作验收（2026-11-04）

工作目录 D:\Projects\OpenSource\GameFixKit；解释器 D:\Dev\Path\Python\python.exe。context-mode 子进程、PYTHONUTF8=1、PYTHONDONTWRITEBYTECODE=1、临时 GAMEFIX_HOME。以下为实际执行摘要。

| 命令 | 结果 |
|---|---|
| python -m unittest discover -s tests -v | rc=0；Ran 124 tests in 10.922s；OK |
| python -m gamefixkit selftest | rc=0；9/9 PASS |
| python -m gamefixkit scan | rc=0 |
| python -m gamefixkit scan --json | rc=0；108 findings/16 games；无 detect-error |
| python -m gamefixkit repair proxy-reset --dry-run --yes | rc=0 |
| python -m gamefixkit gui --smoke | rc=0 |
| git diff --check | rc=0 |

scan 顶层 app/findings/games/system，finding 字段 category/code/detail/evidence/repair_id/status/title 均保持。

新增六个独立 plan：setting-websitlrec、setting-taskbarweather、setting-taskbarweather-policy、setting-fixicontxt、setting-edgebrowserresidentclose、setting-edge-startup。总计36个计划、29个设置偏好。其中三个HKLM计划要求管理员；只修改已有且类型/形状匹配的值，link仅接受4字节REG_BINARY。全部写入前落_record，registry回滚恢复原始类型和值；无新增键值创建路径。

设置回归共9个测试函数，逐项覆盖所有29个偏好：差异干跑不建home/DB、不启动命令、不写注册表、不下载；持久备份先于模拟写入、精确DWORD/二进制回滚（含零值）；缺失、错误类型/长度和已满足时跳过；读取/快照不一致拒绝写入；写失败留备份；HKLM未提权拒绝；JSON证据可序列化。模拟系统注册表，未真实写HKLM。

仅旧有HKCU\Software\GameFixKit探针和本机回环HTTP执行允许的真实测试副作用。没有安装运行库、改系统服务、hosts、代理、Edge策略或终止Explorer。

这些测试验证实现与防护，不证明真实Windows策略已生效。任务栏/快捷方式写动作不包含目标Explorer重启，不能视为完整行为对齐；HDO1与远端专项规则依然未知。
