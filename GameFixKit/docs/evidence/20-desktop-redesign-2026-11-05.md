# 统一桌面工作台验证

## 用户确认

- 环境体检和闲鱼选品为两个并列工作区。
- 首先服务个人选品和监控流程。
- 使用浅色、清晰的 Windows 桌面界面。
- 界面操作被 Esc 停止后，用户选择先完成代码测试，之后自行查看界面。

## 已实现的交互约定

主窗口提供持久的分组导航，MonitorPanel 嵌入工作区，
MonitorWindow 保留为兼容的独立窗口入口。
结果页采用商品列表和推荐依据并列布局。
任务表单有语义分组，价格条件提前，按筛选模式显示相应的分析字段。

表单编辑跨工作区切换保留；重新读取、切换编辑对象和退出时检查未保存修改。
请求期间管理编辑控件禁用并显示进度，结束后恢复。
加载过程中切换页面会在当前请求结束后读取新页面。
主窗口销毁时取消轮询回调。
环境修复入口只在选中有修复方案的结果且没有后台操作时启用。
已有系统修复的计划、确认、备份与回滚逻辑继续由原业务模块承担。

## 自动化验证

Python 3.13.3，PYTHONUTF8=1，PYTHONDONTWRITEBYTECODE=1。
各验证进程使用独立临时 GAMEFIX_HOME。

| 命令 | 结果 |
|---|---|
| python -m unittest discover -s tests -v | 142 项通过，13.590 秒 |
| python -m gamefixkit selftest | 9/9 |
| python -m gamefixkit scan | rc=0 |
| python -m gamefixkit scan --json | rc=0，108 findings / 4 games，0 detect-error |
| python -m gamefixkit repair proxy-reset --dry-run --yes | rc=0，未创建临时 GAMEFIX_HOME |
| python -m gamefixkit gui --smoke | rc=0 |
| git diff --check | rc=0 |

scan JSON 顶层为 app、findings、games、system，
finding 字段为 category、code、detail、evidence、repair_id、status、title。
管理界面使用模拟 API，传输层有本机回环 HTTP 测试。
服务进程启动本身不改变连接确认状态，只有 API 成功后才显示已连接。
监控端 .env、config.json、docker-compose.yaml、data/app.sqlite3 的 SHA-256 前后一致。
没有运行真实闲鱼任务、外部模型/通知测试或系统修复。

样式检查确认标题使用 18 号字体且未被默认 Label 字体覆盖。
正文/白底、次要文字/白底、次要文字/侧栏、选中文字/选中底色的
程序计算对比度分别为 14.10、6.03、5.26、5.25，均达到 4.5。
impeccable detect --json 对四个界面源文件返回 []。

## 视觉验收边界

第一轮查看过模拟任务页面，之后修正了标题字号、文本输入边界和长表单的可见性。
最终 1280×820 与 1000×680 的截图验收由用户延期。
未取得最终截图，不给出 impeccable finish-review 的 ship 结论。
产品约定在 PRODUCT.md，页面方向在 .impeccable/surfaces/desktop-workbench.md。
