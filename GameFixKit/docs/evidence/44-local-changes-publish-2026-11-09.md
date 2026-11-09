# 本地未发布改动同步验收（2026-11-09）

基于远程main `05761433d281ca290cc5f6ce12c1b7ab5bfc7c0c` 发布当前本地项目改动：GameBoost白名单组合/CLI别名/GUI入口、信息级检测、对应13项测试及设计、安全、变更记录。保留远程已有的页面文件/DNS/桌面配置、选品界面和浏览记忆功能，父仓库其它目录不变。

本地会话记忆 `.memsearch/` 加入.gitignore；运行数据、原始样本、私有载荷及rea-ghidra临时目录均不上传。

在隔离发布目录，Python3.13、PYTHONUTF8=1、PYTHONDONTWRITEBYTECODE=1、临时GAMEFIX_HOME下验证：

| 命令 | 结果 |
|---|---|
| python -m unittest discover -s tests -v | 295项全通过，42.550秒 |
| python -m gamefixkit selftest | rc=0，9/9 |
| python -m gamefixkit scan / scan --json | rc=0，顶层app/system/findings/games不变，113 findings |
| python -m gamefixkit plan --json | rc=0，49项计划 |
| python -m gamefixkit repair proxy-reset --dry-run --yes | rc=0，独立GAMEFIX_HOME未创建 |
| python -m gamefixkit repair game-boost --dry-run --yes | rc=0，独立GAMEFIX_HOME未创建 |
| python -m gamefixkit gui --smoke | rc=0 |
| git diff --check | rc=0 |

未执行真实系统修复、采集或模型调用，不创建系统还原点、不生成撤销脚本、不执行reg import。GameBoost仅修改已存在且类型匹配的白名单值，逐项备份及读回复核，HAGS需管理员及用户手动重启；完整撤销需倒序恢复相关全部记录，不保证性能收益或驱动实际采用配置。
