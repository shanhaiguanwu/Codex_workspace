# 2026-11-09 浏览记忆、总览价格和活动跳转验证

## 实现范围

按用户指定顺序补齐跨重启的结果集/筛选记忆、总览价格图和活动跳转。继续使用 Python 标准库，不修改监控项目、真实配置或数据；人工界面验收由用户完成。

浏览记忆保存 filename、filter、include_hidden、sort_by、sort_order 五个字段。读取来自最新有效的 `market_preferences` 记录；不存在数据库时只返回默认值，不创建目录或数据库。严格校验字段、枚举、布尔类型及最多 255 字符、不含路径/控制字符的结果文件名；不保存账号、密钥或商品内容。

写入调用 `Executor._record()`，before/after 本身就是偏好状态，无额外 JSON 文件。350 ms 合并连续修改、相同值跳过、界面销毁时补存。`BackupStore` 增加按 kind/target 读取最新 applied 记录和可选锁等待参数，原默认等待仍为 5 秒，偏好读写使用 0.1 秒。存储不可用时独立提示，保留旧数据并允许浏览；损坏的记录不被自动覆盖。

`repair.rollback()` 增加偏好类型，真实回滚在写事务内检查是否为该类最新记录并标为 rolled_back；读取自然回到前一条有效状态，全部撤销后恢复默认值。拒绝乱序撤销，dry-run 只读。偏好记录与系统修复共用备份列表，故 `rollback --last` 可能命中偏好；用户应核对类型/ID。运行中的界面不自动重载回滚结果，重开后生效。

总览下部使用「重点结果价格」「最近活动」标签。价格通过原 insights 接口读取，复用结果页的完整数据校验与 PriceTrend，显示均价/中位价、明确结果来源，支持日期点选/键盘查看和展开。来源变化清空主图/展开图，旧来源迟到数据不应用；同一来源读取失败保留有效图并标过期，价格失败不影响概况更新。

活动使用表格选择、按钮/双击/Enter 导航。有文件的活动先校验文件名并重新查询结果列表；已删除目标不导航，也不替换当前结果。任务活动进入任务页并保留草稿；没有明确目标的活动提供提示，不接受活动里的外部 URL。既有任务/总览结果跳转共用同一存在性检查。

## 回归覆盖

新增 12 个测试：偏好存储 6 个、工作台集成 6 个；扩展既有活动断言与布局检查。

- 独立 Python 子进程读取持久状态，界面销毁重建恢复文件与全部筛选/排序，页码回到 1。
- 无数据库读取与偏好干跑不创建目录；相同状态不产生重复记录，备份 before/after 正确。
- `_record` 失败或数据库排他锁定不丢旧状态；非法字段、路径、类型和损坏记录拒绝。
- 偏好回滚严格倒序，逐份恢复直至默认值；回滚干跑前后数据库字节不变。
- 旧结果删除时回退有效文件并保留筛选；保存失败提示且不泄露原始错误，之后可重试。
- 重点价格读入、展开复用、数据源改变同步清空、拒绝旧来源数据、无结果空状态和价格接口失败独立恢复。
- 活动重排后保持选择，结果/任务导航保留编辑，已删除或非法目标不错误跳转。
- 1000×680 与 1280×820 的既有 Tk 几何检查继续通过，新增总览展开入口可见性检查。

初次偏好回滚测试完成后，测试日志文件句柄未关闭导致临时目录清理失败；测试改用无文件的隔离 logger 后完整回归通过。未改变生产日志行为。

## 最终命令与结果

目录 `D:\workspace\ChatGPT_workspace\GameFixKit`，Python 3.13.3，`PYTHONUTF8=1`、`PYTHONDONTWRITEBYTECODE=1`，临时 `GAMEFIX_HOME`。使用本机权限运行隔离 Tk 测试窗口，不控制用户窗口。

| 命令 | 结果 |
|---|---|
| `python -m unittest discover -s tests -v` | 232/232，34.903 秒，无跳过，0 Tcl 后台回调错误 |
| `python -m gamefixkit selftest` | rc=0，9/9 |
| `python -m gamefixkit scan` | rc=0 |
| `python -m gamefixkit scan --json` | rc=0，112 findings / 4 games，0 detect-error |
| `python -m gamefixkit repair proxy-reset --dry-run --yes` | rc=0，独立运行目录未创建，代理快照不变 |
| `python -m gamefixkit gui --smoke` | rc=0 |
| `git diff --check` | rc=0 |

JSON 顶层仍为 app/system/findings/games，finding 字段仍为 category/code/detail/evidence/repair_id/status/title。验证前后 HKCU 探针 Probe/Probe2 恢复；独立干跑前后 Internet Settings 与 Connections 快照一致；闲鱼端 `.env`、`config.json`、`docker-compose.yaml`、`data/app.sqlite3` 四文件 SHA-256 保持一致，不记录凭据或具体哈希。

机械检查 `detect --json gamefixkit/market.py gamefixkit/shopping.py` 返回 `[]`。原始输出和 summary.json 位于 `C:\Users\EDY\AppData\Local\Temp\gamefixkit-memory-dashboard-20261109-4lrhtxsd`，临时文件可能被清理。

## 限制

未执行真实采集、模型、通知、图片 CDN 请求或系统修复，未使用电脑控制，人工界面验收仍由用户完成。

恢复的是结果集和筛选/排序，不恢复上次页码、商品选择或自动刷新开关。多个窗口最后保存的整份记忆生效；强制结束进程或断电可能丢失尚在 350 ms 合并窗口内的修改。只读/锁定/损坏存储会显示失败并使用可用默认状态，不保证在不可写设备上持久化。偏好记录随实际变化增加，不在此轮自动删除历史备份。

总览只显示服务端重点结果的价格，任务表选择不改变价格来源；数据缺失、接口错误与采集时效不由曲线验证。WebP/自动列表图片、网页专属布局和扩展字段卡片仍保持原差异。
