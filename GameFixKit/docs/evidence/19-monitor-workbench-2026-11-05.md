# 闲鱼选品工作台验证

2026-11-05，在 GameFixKit 当前工作区使用 PATH 中的 Python 3.13.3。
AGENTS.md 指定的 D:\Dev\Path\Python\python.exe 在本机不存在。
执行环境设置 PYTHONUTF8=1、PYTHONDONTWRITEBYTECODE=1，
各验证进程使用相互独立的临时 GAMEFIX_HOME。

| 命令 | 结果 |
|---|---|
| python -m unittest discover -s tests -v | 138 项通过，12.378 秒 |
| python -m gamefixkit selftest | 9/9，通过 |
| python -m gamefixkit scan | rc=0 |
| python -m gamefixkit scan --json | rc=0，108 findings / 4 games，0 detect-error |
| python -m gamefixkit repair proxy-reset --dry-run --yes | rc=0，临时 GAMEFIX_HOME 未创建 |
| python -m gamefixkit gui --smoke | rc=0 |
| git diff --check | rc=0 |

JSON 顶层字段为 app、findings、games、system。
finding 字段为 category、code、detail、evidence、repair_id、status、title。

## 界面与接口

标准库 Tkinter 的工作台包含结果、任务、账号、模型、通知、轮换、日志、提示词八个页面。
测试对管理 API 使用模拟实现，对传输层另使用 ThreadingHTTPServer 回环实例。
未连接真实闲鱼，不读取或导入真实账号凭据，不调用外部模型和通知服务。
本机服务启动的子进程使用 mock 验证，不实际启动后台采集服务。

- 任务 ID 为 0 时仍可编辑、启动、停止和删除。
- 新建 AI 任务通过生成作业接口并轮询进度，生成时不带 Cron。
  作业完成后单独恢复用户选定的 enabled 和 Cron，避免上游默认值意外安排采集。
- 密钥留空时不发送更新字段，明确勾选清除时才发送空字符串。
- API 失败后的按钮恢复、待处理请求期间关闭窗口均通过。
- 通知接口返回某渠道 success=false 时，界面显示测试未通过。
- CSV 原子替换失败时原文件保持，临时文件已清理；公式文本按普通文本导出。
- 启动参数固定为 --host 127.0.0.1 --port 8000，已运行进程不会重复启动。
- 任务页面使用模拟数据进行原生视觉检查；电脑控制随后被 Esc 停止。
- impeccable detect --json 对三个 UI 源文件返回 []。

## 本机数据保留

验证前后对 ai-goofish-monitor 的 .env、config.json、docker-compose.yaml、
data/app.sqlite3 比较 SHA-256，四个文件均一致。本报告不记录凭据内容或校验值。
真实闲鱼结果、真实通知和真实 AI 分析继续保持未验证。
