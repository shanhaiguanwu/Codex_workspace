# REA 已确认动作接入与验收（2026-11-08）

依据27号报告的调用参数事实，接入7个独立可选动作。没有复制目标脚本、下载第三方依赖或使用其私有接口。保留设备/打印机排除及项目安全红线。

| 新计划 | 行为与边界 |
|---|---|
| power-high-performance | powercfg切换高性能GUID；先记录原方案，检查退出码及回读；支持power_scheme回滚；不创建/导入方案 |
| setting-closenonedrivesync | 已有HKLM OneDrive策略DisableFileSyncNGSC=1；会影响同步，不删除文件 |
| setting-aedebugauto | 已有HKLM AeDebug Auto写REG_SZ字符串0；影响崩溃后自动调试 |
| setting-doreport | 已有HKLM PCHealth\ErrorReporting DoReport写DWORD 0 |
| setting-doreport-ui | 同键ShowUI写DWORD 0；与发送设置分别确认/备份 |
| setting-disreport-legacy-policy | 已有HKLM Policies\Microsoft\PCHealth\ErrorReporting DoReport写DWORD 0 |
| setting-disreport | 已有HKLM Policies\Microsoft\Windows\Windows Error Reporting Disabled写DWORD 1 |

6个设置均复用_setting的已有值/类型校验、快照一致性检查、Executor._record及registry_restore。新增REG_SZ类型支持，保留DWORD和REG_BINARY行为。不存在/类型不匹配不创建，HKLM未提权拒绝。错误报告偏好可能减少诊断数据，旧值不保证被当前Windows采用，不作为故障或性能优化承诺。

电源操作单独plan，不通过修改ActivePowerScheme注册表冒充切换。真实执行先用powercfg /getactivescheme提取唯一GUID，持久记录成功后才/setactive；退出码不为0、读回不一致或无法读取均报失败。后两者有备份时保留原方案供rollback --op恢复；不把失败标记为恢复成功。读取和切换不是事务，外部程序并发改变方案仍可能影响最终状态；原方案删除或管理策略阻止时恢复也可能失败。

扫描提供相应repair_id，沿用CLI/GUI现有选中项目、风险展示和确认流程；--yes是现有显式授权入口，不新增隐蔽执行路径。干跑不执行powercfg、不建DB、不创建GAMEFIX_HOME；回滚预览只打开已有只读DB并预览命令。

## 验证

使用D:\Dev\Path\Python\python.exe（Python3.13），PYTHONUTF8=1，临时GAMEFIX_HOME：

| 命令 | 结果 |
|---|---|
| python -m unittest discover -s tests -v | 最终151项全通过，16.490秒 |
| python -m gamefixkit selftest | rc=0，9/9 |
| python -m gamefixkit scan | rc=0 |
| python -m gamefixkit scan --json | rc=0，顶层app/system/findings/games，111 findings、17 games |
| python -m gamefixkit repair proxy-reset --dry-run --yes | rc=0，独立GAMEFIX_HOME仍不存在 |
| python -m gamefixkit repair power-high-performance --dry-run --yes | rc=0，独立GAMEFIX_HOME仍不存在 |
| python -m gamefixkit gui --smoke | rc=0 |

电源变更及失败场景全部mock；35项设置的差异干跑、先备份和精确类型回滚在fake registry中验证。未执行真实修复、真实电源切换或HKLM写入；自检仅写许可HKCU探针并恢复。

## 未接入的分析项

未解HDO1、远端游戏规则、宿主回调不明的动作仍缺充分实现证据。计划任务禁用、删键、改ACL和安全软件操作违反项目约定，不实现；桌面迁移、固定DNS切换、自动页面文件和未经证明有效的旧调度/内存参数仍保留只读或分析状态。本次7个新增计划不是完整功能对齐。
