# 剩余动作接入与安全验证（2026-11-08）

用户范围：继续分析和接入剩余功能，排除设备/打印机，先备份、可回滚。沿用纯标准库、禁止删键/ACL/任务禁用/安全软件操作的项目约定。本轮没有运行目标或真实修复，没有复制专有脚本代码或密钥。

## 新接入

- `setting-cortana`：已有HKCU Explorer\Advanced\ShowCortanaButton DWORD写0。只隐藏旧按钮，不写AllowCortana，不禁用助手，不自动重启Explorer。目标包含通知重启步骤，因此只计部分动作覆盖。
- `setting-consentstore`：已有HKLM CapabilityAccessManager\ConsentStore\location\Value REG_SZ写Deny。管理员权限，影响机器级偏好；地图、自动时区或查找设备等可能受影响，不保证阻断所有推测定位或跨版本支持。

准确入口、Proto/PC、类型及目标身份见[33号分析](33-privacy-actions-analysis-2026-11-08.md)。两个新设置复用既有设置模型，自动进入扫描、CLI计划/修复和GUI选择流程。AllowCortana保留只读，code从setting-Cortana改为setting-Cortana-policy；新setting-Cortana对应真实的按钮偏好，避免同code混淆和重复。

## 共享安全链补强

所有设置仍要求原值已存在且类型匹配，快照与首次读取相同，持久_record成功后才写入。新增写入后读回原始值/类型；不一致或无法读取不加入executed，保留备份并报告失败。

registry回滚在恢复后读回备份中有原值的各项，核对数据和类型；失败不改为rolled_back，允许用原ID重试。缺失原值的恢复沿用已有删除值路径，本轮37个设置只修改已有值，不创建这种原值缺失记录。类型/数据相等只证明读回时刻，不能证明系统策略已经生效或没有外部并发修改。

## 剩余功能处置

| 范围 | 本轮处置及原因 |
|---|---|
| 自动页面文件 | 不接入写入；只保存管理布尔值不足以还原多盘路径/大小及缺失状态，且配置与运行态可跨重启不同，见[32号安全分析](32-pagefile-safety-analysis-2026-11-08.md) |
| DHCP/DNS自动修改 | 继续只读诊断；原地址/DNS来源、接口身份及完整恢复尚无验证，不能按ping结果批量更改 |
| 桌面迁移 | 未实现；不能以覆盖式复制及单个注册表值备份保证用户文件完整恢复 |
| 旧调度/内存参数 | 保持观察；实际字面参数、适用性或收益未充分成立，不随意改成另一Windows参数 |
| HDO1/远端专项规则 | 明文、条件、真实写入和撤销语义仍未知，不执行未知载荷或调用私有接口 |
| 任务禁用、删键、改ACL、安全软件 | 不实施，违反项目边界 |
| 设备/打印机 | 按用户要求排除 |

本轮新增2个计划，合计45个（8项基础/电源、37项设置）。仍未宣称完整功能对齐。

## 验证

Python3.13，PYTHONUTF8=1，临时GAMEFIX_HOME。真实写入只限自检许可的HKCU探针并恢复；新增写入和失败场景均为mock/fake registry。

| 命令 | 结果 |
|---|---|
| python -m unittest discover -s tests -v | 154项全通过，16.546秒 |
| python -m gamefixkit selftest | rc=0，9/9 |
| python -m gamefixkit scan | rc=0 |
| python -m gamefixkit scan --json | rc=0，原顶层字段不变，112 findings、17 games |
| python -m gamefixkit repair proxy-reset --dry-run --yes | rc=0，独立HOME未创建 |
| python -m gamefixkit repair setting-cortana --dry-run --yes | rc=0，独立HOME未创建 |
| python -m gamefixkit repair setting-consentstore --dry-run --yes | rc=0，独立HOME未创建 |
| python -m gamefixkit gui --smoke | rc=0 |

新测试验证两设置的范围、权限和错误类型拒绝；模拟成功返回但未写入、读回值/类型错误、回滚未恢复时必须失败并保留记录；原有全部设置差异干跑、备份先于写入和精确回滚测试仍通过。
