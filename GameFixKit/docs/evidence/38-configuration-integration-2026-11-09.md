# 页面文件、DNS、桌面配置接入（2026-11-09）

## 发布与范围

按用户要求先更新GitHub，提交`202351ec58b7bd4c495670d6ffbb46300dd72f78`已推送至`shanhaiguanwu/Codex_workspace`的main，仅更新GameFixKit子目录22个文件，父仓库其它内容保留。随后开发的三类配置入口现纳入本次发布，已合并后续远程main更新，最新发布环境验证见[43号记录](43-configuration-publish-2026-11-09.md)。下文测试数保留为开发工作区的历史观测。

使用标准库和Windows自带PowerShell/CIM/注册表接口；设备/打印机仍排除，无真实系统修复、自动重启或目标载荷执行。三模块说明：[页面文件](35-pagefile-implementation-2026-11-09.md)、[DNS](36-dns-implementation-2026-11-09.md)、[桌面](37-desktop-implementation-2026-11-09.md)。

## 备份和恢复契约

| 入口 | 持久before与准入 | 恢复与失败处理 |
|---|---|---|
| pagefile-auto | 计算机身份、管理bool、全部PageFileSetting路径/初始/最大容量、PagingFiles原值类型/缺失状态；配置与CIM不一致拒绝；usage只观察 | 恢复管理模式和原PagingFiles，再复核CIM集合与原值；允许已知中间失败状态重试；不写ExistingPageFiles或物理文件，不恢复跨重启运行态 |
| dns-auto | 显式GUID接口，核对index/MAC/IP/IPv6/注册设置；原静态/自动来源、有序IPv4及NameServer精确存储；只允许来源明确的DHCP接口，无NRPT/组策略 | 先用IPv4 CIM实例改变活配置，再恢复原存储表示并核对两层；外部新静态配置/身份变化拒绝，失败保留原ID |
| desktop-migrate | 两处原Desktop值类型、源目录身份、全清单/哈希及目标父目录身份；新目标、保留源、无覆盖，有限额及文件形态限制 | 排他复制、归属日志与内容验证后改路径；回滚先核归属/内容/外部变化，恢复原值，仅清理本次拥有的数据，未知对象拒绝删除 |

统一由Executor在读取快照后打印目标摘要、强制二次确认，再_record持久成功后apply。缺少专用flag不读取动态快照；备份失败不调用apply。部分写入失败仍保留原记录，rollback失败不标rolled_back，可用同ID重试。干跑只显示步骤，不调用snapshot或写入模块；回滚预览只读已有DB。

自动页面文件/自动DNS已经满足时跳过，无新备份或写入。桌面目标出现用户新增/修改、源改变或归属无法证明时不承诺自动恢复；必须先保留两份文件。复制只覆盖受支持数据内容，非任意NTFS元数据/权限克隆，目标继承父目录权限。

## 查看与执行

先只读核对，snapshot输出不写DB或系统：

```powershell
python -m gamefixkit config-snapshot pagefile-auto
python -m gamefixkit config-snapshot dns-auto --interface "接口GUID"
python -m gamefixkit config-snapshot desktop-migrate --destination "D:\NewDesktop"
```

先预览；真实执行时去掉--dry-run并保留相应授权flag，仍须交互确认：

```powershell
python -m gamefixkit repair pagefile-auto --dry-run --i-understand-pagefile-change
python -m gamefixkit repair dns-auto --interface "接口GUID" --dry-run --i-understand-dns-change
python -m gamefixkit repair desktop-migrate --destination "D:\NewDesktop" --dry-run --i-understand-desktop-change
python -m gamefixkit rollback --list
python -m gamefixkit rollback --op 123 --dry-run
```

真实配置回滚使用`rollback --op 123 --i-understand-configuration-rollback`并再次确认。页文件/DNS通常需要管理员。GUI对带额外flag的计划和上述回滚展示CLI提示，不创建未确认的参数化写入路径。临时断网/运行态改变不因配置恢复而自动撤销，注销/重启由用户手动决定。

## 验证状态

使用Python3.13、PYTHONUTF8=1、临时GAMEFIX_HOME：

| 检查 | 结果 |
|---|---|
| python -m unittest discover -s tests -v | 最终217项全通过，18.363秒 |
| python -m gamefixkit selftest | rc=0，9/9 |
| python -m gamefixkit scan / scan --json | rc=0；顶层app/system/findings/games不变，本机113 findings、17 games |
| proxy-reset、pagefile-auto、dns-auto、desktop-migrate的repair --dry-run --yes | 全rc=0，四个独立GAMEFIX_HOME均未创建 |
| python -m gamefixkit gui --smoke | rc=0 |
| git diff --check | rc=0 |

页面文件专测14项、DNS专测12项、桌面专测16项；集成测试覆盖缺flag/确认拒绝时不写、持久备份先于apply、备份失败阻止apply、部分失败保留记录、回滚需独立确认、失败不标rolled_back及只读snapshot CLI。原有dry-run测试遍历所有计划，拦截子进程和系统写入，仍通过。当前plan总数49，包括并行会话已有的游戏加速入口；本轮新增为3项，设备/打印机仍无新增。

真实页面文件只读快照成功，当前系统已自动管理（未写）；其余写入、接口切换、系统注册表和失败恢复使用mock/fake。桌面文件操作只在临时fixture内验证（含Windows NTFS数据流拒绝和独占句柄删除）。没有真实页面文件/DNS/桌面变更或自动重启；模拟配置恢复不等于真实跨重启/断网验收。
