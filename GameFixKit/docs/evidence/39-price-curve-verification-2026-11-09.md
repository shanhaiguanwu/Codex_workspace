# 2026-11-09 原生价格曲线验证

## 实现与对照

对照引用项目同提交的 `web-ui/src/components/results/PriceTrendChart.vue` 和 `src/services/price_history_service.py`，将现有 `GET /api/results/{filename}/insights` 数据用于原生 Canvas 均价/中位价曲线。源项目默认统计最近 30 天；桌面最多接受 366 个每日点，限制绘制工作量，超过时拒绝显示新响应而不静默截断。

选品结果页的「读取价格趋势」更新「价格统计」和「价格曲线」。曲线可点选日期，或用左右方向键、Home、End 查看价格；日期以实际天数间隔排列，空值断线，零价保留为零。单点与恒定价格居中显示，不发生除零。数据不足时展示空状态，不生成演示价格。

价格统计将市场、历史和每日样本数/商品数及均价、中位价、最低价、最高价改为中文和金额格式。缺失值显示暂无，验证非负有限数值及合法、唯一的 ISO 日期。选择其他结果集或重新读取商品时清空旧价格数据；错误响应不替换已显示的有效统计/曲线。

主图空间不足时可点击「展开价格曲线」，打开应用内非模态 680×440 窗口（最小 480×320）。重复点击复用窗口；数据更新/清空同步到展开图，关闭后可重开，应用退出时一并销毁。沿用现有颜色、字体、后台读取与主线程显示规则，无新增依赖或网络入口。

## 新增回归

`tests/test_price_trend.py` 新增五个测试：

- 日期排序、零价与缺失价格的区分。
- 拒绝非法/重复日期、非列表或超量数据、布尔或字符串价格、负数、NaN/Infinity 与过大整数。
- 中文统计、缺失值不补零、计数与价格类型校验。
- 均价缺失时不跨空值连线，中位价独立绘制，真实日期间距、点击和键盘日期选择。
- 单点零价、窗口缩放、有限且在画布内的点坐标，以及全空价格状态。

`tests/test_market.py` 新增两个模拟工作台集成测试：展开窗口复用/关闭重开、结果变化同步清空；异常价格/统计/快照类型时保留有效数据并恢复控件。原价格读取测试同步断言中文金额。

## 验证结果

工作目录 `D:\workspace\ChatGPT_workspace\GameFixKit`，Python 3.13.3，`PYTHONUTF8=1`、`PYTHONDONTWRITEBYTECODE=1`、临时 `GAMEFIX_HOME`。正常本机权限下运行独立测试窗口，不控制用户已有窗口。

| 命令 | 结果 |
|---|---|
| `python -m unittest discover -s tests -p test_price_trend.py -v` | 5/5，0.165 秒 |
| `python -m unittest discover -s tests -p test_market.py -v` | 34/34，14.868 秒 |
| `python -m unittest discover -s tests -v` | 183/183，23.581 秒，无跳过，0 Tcl 后台回调错误 |
| `python -m gamefixkit selftest` | rc=0，9/9 |
| `python -m gamefixkit scan` | rc=0 |
| `python -m gamefixkit scan --json` | rc=0，112 findings / 4 games，0 detect-error |
| `python -m gamefixkit repair proxy-reset --dry-run --yes` | rc=0，运行目录未创建，代理快照不变 |
| `python -m gamefixkit gui --smoke` | rc=0 |
| `git diff --check` | rc=0 |

JSON 顶层和 finding 字段与既有结构一致。dry-run 前后比较 Internet Settings 和 Connections 全部值，结果一致；验证前后 HKCU 许可探针 Probe、Probe2 恢复原值。闲鱼端 `.env`、`config.json`、`docker-compose.yaml`、`data/app.sqlite3` 四文件 SHA-256 不变，不记录凭据或哈希内容。

机械检查 `detect --json gamefixkit/shopping.py` 返回 `[]`，不代表人工视觉验收。最终原始输出和 summary.json 位于 `C:\Users\EDY\AppData\Local\Temp\gamefixkit-price-curve-20261109-np_3pf5u`，临时文件可被系统清理。

## 限制

未使用电脑控制，视觉验收仍由用户完成。未调用真实闲鱼、模型、通知，也未执行系统修复。曲线只显示监控服务已有统计，数据可靠性与采集时效不由图表验证；金额按元显示到两位小数，极大值用科学计数法。没有新增持久化或改变安全边界。
