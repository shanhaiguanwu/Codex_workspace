# 配置功能发布验证（2026-11-09）

本次仅发布页面文件、单接口IPv4 DNS、桌面复制迁移及其CLI/回滚、测试和文档。基于GitHub main `97607b0f175db3e29ee8a7f6b333b0c74d25a6a4` 合并，保留已发布的选品界面、浏览记忆回滚、数据库清理和超时处理；未混入本地并行会话未发布的game-boost功能。父仓库其它目录不变。

在隔离发布工作区、Python3.13、PYTHONUTF8=1、PYTHONDONTWRITEBYTECODE=1及临时GAMEFIX_HOME验证：

| 命令 | 结果 |
|---|---|
| python -m unittest discover -s tests -v | 282项全通过，42.391秒 |
| python -m gamefixkit selftest | rc=0，9/9 |
| python -m gamefixkit scan / scan --json | rc=0，JSON顶层app/system/findings/games不变，112 findings |
| python -m gamefixkit plan --json | rc=0，48个计划 |
| proxy-reset/pagefile-auto/dns-auto/desktop-migrate 的 repair --dry-run --yes | 全rc=0，四个独立GAMEFIX_HOME均未创建 |
| python -m gamefixkit gui --smoke | rc=0 |

源码、测试和35–38号分析/集成记录一并发布。38号中的217项/49计划是开发工作区当时的历史观测（含并行game-boost）；本次远程发布基于更新后的选品代码，使用本表282项/48计划，不能将两个环境混为同一版本。

未执行真实系统修复、真实DNS变更、页面文件切换或桌面迁移；不上传安装程序、私有载荷、原始样本和临时分析目录。设备/打印机仍排除。完整快照、专用flag、不可绕过确认、写后复核与失败保留备份的边界不变。真实跨重启和短暂断网恢复未验收。
