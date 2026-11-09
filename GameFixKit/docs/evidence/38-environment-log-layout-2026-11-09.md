# 2026-11-09 环境体检日志阅读空间

## 复现与修复

用户提供当前环境体检窗口截图：检测列表占据主体，日志被压缩至约一行。原 `ttk.PanedWindow` 的 weight 不能保证各窗格最小高度，检测列表默认请求 16 行、每行 34 像素，挤压底部日志。

先新增布局回归，依次显示 1280×820、1000×680、1280×820 窗口：旧实现三个子场景均失败，日志正文可用高度约 21 像素，无法显示要求的至少 6 行。

将环境体检分隔控件改为原生 `tk.PanedWindow`，设置可见手柄和 8 像素分隔条；检测列表最小高度 120 像素、默认请求 8 行；日志窗格最小高度 160 像素，默认请求 8 行，使用 Consolas 10 点字及内边距。保留原有数据、滚动条、日志追加和用户拖动行为，不影响闲鱼日志页与其他工作区。

## 布局回归

`tests/test_ui_layout.py` 使用独立 Tk 窗口构造 `GameFixApp`，不控制用户已打开的窗口，不运行扫描、采集或真实修复：

1. 在两个支持尺寸之间来回缩放，根据字体实际 linespace 和文本框内边距计算可用高度，断言至少可同时阅读 6 行；检测列表保留多行空间。
2. 将分隔条移至最下端后，日志仍满足至少 6 行的可用高度。

两个测试通过；尺寸与拖动检查使用真实控件几何信息，不以配置值自证布局结果。

## 完整验证

工作目录 `D:\workspace\ChatGPT_workspace\GameFixKit`，Python 3.13.3，设置 `PYTHONUTF8=1`、`PYTHONDONTWRITEBYTECODE=1`，独立临时 `GAMEFIX_HOME`。在正常本机权限下执行，未改变 Tcl、注册表或系统权限配置。

| 命令 | 最终结果 |
|---|---|
| `python -m unittest discover -s tests -p test_ui_layout.py -v` | 2/2，0.549 秒，OK |
| `python -m unittest discover -s tests -v` | 176/176，22.893 秒，无跳过，0 Tcl 后台回调错误 |
| `python -m gamefixkit selftest` | rc=0，9/9 |
| `python -m gamefixkit scan` | rc=0 |
| `python -m gamefixkit scan --json` | rc=0，112 findings / 4 games，JSON 字段不变 |
| `python -m gamefixkit repair proxy-reset --dry-run --yes` | rc=0，独立运行目录未创建，代理及 Connections 快照不变 |
| `python -m gamefixkit gui --smoke` | rc=0 |
| `git diff --check` | rc=0 |

Impeccable 机械检查 `detect --json gamefixkit/ui.py` 返回 `[]`，不代替人工视觉验收。

全部验证前后许可 HKCU 探针 Probe、Probe2 恢复原值；闲鱼端 `.env`、`config.json`、`docker-compose.yaml`、`data/app.sqlite3` 的 SHA-256 一致。不记录凭据内容或哈希。原始输出和 summary.json 位于 `C:\Users\EDY\AppData\Local\Temp\gamefixkit-log-layout-20261109-61nqz9tc`，临时文件可能被系统清理。

## 范围

仅修正环境体检页布局，未新增依赖、修复动作或下载路径，未执行真实系统修复或闲鱼/模型/通知操作。按用户此前要求未使用电脑控制；人工界面检查仍由用户完成。其他 DPI 或更大系统字体下的视觉效果未验收。
