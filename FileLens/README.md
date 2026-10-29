# FileLens 基础版

[返回工具目录](../README.md)

## 介绍

Windows 本地只读文件识别和预览原型。通过 Magika 识别内容，支持 UTF-8 文本、PNG/JPEG/GIF/WebP 图片、PDF 分页预览和 DOC/DOCX、XLS/XLSX、PPT/PPTX 排版分页预览，其他文件显示前 64 KiB 十六进制。识别仅供参考，不代表文件安全或完整。

## 安装使用

### 安装包

完整 MSIX 的本地构建和验证状态见 [release 说明](release/README.md)。EXE 安装包通过 GitHub Release 分发；未进行代码签名。MSIX 构建另见 release 说明。

源码运行请先完成下方“构建方法”中的环境准备，再启动 `FileLens.exe`。

### 原始版式缩放与编辑中预览

切换到“原始版式”后，可用工具栏“− / ＋”、100% 和“适应窗口”调整页面；支持 Ctrl+滚轮、Ctrl++、Ctrl+-，Ctrl+0 恢复适应窗口。手动缩放范围为 10%–400%，放大后可使用横向和纵向滚动条，也可以点击工具栏“拖动”后用左键拖动页面；再次点击退出拖动模式，恢复左键选择文字。还支持鼠标中键拖动，或按住空格加左键临时拖动。没有文字层的图片可直接左键拖动。平移限制在页面滚动范围内，不将页面拖出视口。缩放保留当前文字选区，翻页保留缩放比例并清除旧页选区；打开新文件时恢复适应窗口。100% 指预览位图的像素比例，放大不会重新生成更高分辨率的页面。

文件读取允许其它应用同时读写和替换文件，可预览被 Word、Excel 等应用打开、且允许共享读取的已保存文件。预览不包含原应用尚未保存的修改，也不会关闭原应用或修改源文件；文件被完全独占或正在写入不完整内容时仍可能无法读取，请保存后重新打开，必要时关闭占用应用。

预览工作进程以 UTF-8 接收文件路径；完成后的界面更新通过窗口消息队列返回界面线程，关闭窗口后不再应用过期结果。

### 预览缓存与自动重试

文件被其它应用独占时，FileLens 会显示该文件、该页上次成功生成的缓存预览，并在阅读区上方持续标注“缓存预览”、缓存时间和“非当前内容”。复制文字、切换版式等操作不会隐藏缓存提示，也不会更新缓存时间。未预览过的页面不借用其它页的内容。

首次失败后，间隔 1 秒自动重试，最多额外重试 3 次。文件释放后自动读取当前已保存内容，更新缓存并清除缓存提示；达到上限后停止自动重试。切换文件、主动翻页或关闭窗口会取消原请求的待执行重试。首次打开即被独占且没有缓存时，会明确提示无可用缓存。

缓存按完整文件路径和页码保存在当前用户的 `%LOCALAPPDATA%\\FileLens\\PreviewCache`，重新打开程序后仍可使用。只缓存成功的文本/页面预览，包含预览文字、页面图像及识别信息，不复制源文件，也不上传内容。只保存已访问的页面。

- 缓存有效期为 24 小时；读取过期项或写入新缓存时清理。
- 最多保留 16 个页面条目、总计 64 MiB；单条超过 16 MiB 时跳过缓存。缓存目录不可写或缓存损坏不会阻止正常预览。
- 只有共享占用错误触发缓存回退；文件被删除、没有读取权限或出现其它错误时，不使用旧缓存掩盖问题。
- 缓存可能与当前内容不同，不包含原应用尚未保存的修改。文件被长期独占时仍无法获取最新内容。
- 需要清空缓存时，关闭 FileLens 后删除上述目录中的缓存文件即可。

### 预览失败诊断

预览失败时，阅读区标题下方和“文档信息”会显示具体原因，区分文件不存在、文件占用或无权限、缺少组件，以及 PDF 解析/渲染错误。“文档信息”为可滚动的只读文本框，可选中文字后按 Ctrl+C，也可 Ctrl+A 全选。左侧“复制诊断信息”按钮或 Ctrl+Shift+C 会复制完整文件路径、当前诊断文字、状态和缓存提示；窗口缩窄时按钮仍可使用。长标题提示可悬停查看。占用错误继续按缓存与有限重试规则处理。

### 打开文件与阅读界面

纯黑白笔记工作台，包含本次打开的最近 8 个文件、只读阅读区和文档信息栏。按 Ctrl+O 打开文件；窗口缩窄时自动隐藏右侧信息栏。内容分布图按字节值每 32 个一组统计采样占比，最多采样 5 MiB + 1 字节，不表示文件安全性。

### 右键菜单

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install-context-menu.ps1
```

右键文件选择“使用 FileLens 预览”；Windows 11 通常位于“显示更多选项”。菜单仅注册到当前用户，只支持选中一个文件；移动目录后需重新安装。卸载：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\uninstall-context-menu.ps1
```

### Office 排版预览

1.2.0 改用 runtime/office 中未修改的 ONLYOFFICE Community 10.0.0 独立转换器，不再分发 LibreOffice 程序。转换在本机离线执行，无需 Microsoft Office，无水印或页数限制。Office 转换接口继续返回临时 PDF，原页面选择、默认自适应排版和 OCR 流程保持一致。

社区组件的 AGPL、第三方许可、准确源码版本和构建说明位于 `release/office-SOURCES.txt` 及安装目录 runtime/office。字体、所有转换器库、SDK 排版资源和语言字典保留。

### 复制预览内容

Office、PDF 和图片原页面可直接拖选文字后 Ctrl+C；默认内容预览自动换行并重新对齐，包含图片与表格，无需进入文字视图。点击“原始版式”可查看纸面位置。“复制本页”复制当前页全部提取文字，默认预览有选区时复制选区。图片和没有文字层的扫描页自动进行 OCR，识别后支持选择和复制文字，也可单独“复制图片”。原文文本继续支持选中复制。文字提取每页最多 500,000 字符；PDF 字体映射和复杂表格可能影响文字顺序，扫描图片会自动进行本地 OCR，识别结果可能有误，请核对。

### 图片与扫描 PDF 的 OCR

已配置 RapidOCR 1.4.4 及随包中文/英文模型。首次在新环境运行 setup.ps1 或安装 requirements.txt；模型随 Python 包一起安装，识别时不上传文件，也不需要联网下载模型。图片自动 OCR；PDF 当前页没有文字层时自动 OCR，不覆盖已有文字层。直接在图片或 PDF 原页拖选后按 Ctrl+C，也可点击“复制选中”；无选区时“复制文字”/“复制本页”复制全部提取文字。“复制图片”独立保留。

### 原页面直接拖选

在图片、PDF（包括扫描页）及 Office 原排版预览上直接按住鼠标左键拖选，按 Ctrl+C 或点击“复制选中”；支持反向和跨行选择。Ctrl+A 选择本页文字层，Esc 清除选区。默认预览可直接复制，不必切换视图。选区采用黑白反色反馈，不修改原图。

### 默认页面自动排版

Office、PDF、图片及扫描页在打开后默认显示自适应内容预览。按当前页文字位置重建段落、标题、表格和插图；正文随窗口宽度自动换行、两端对齐，表格列宽和插图尺寸同步适配。文字可直接拖选后 Ctrl+C，不需要切换到文字视图。窗口缩窄不会给复制内容增加软换行。没有可提取文字或重建失败时保留原页面。

## 构建方法

### 环境准备与本地启动

需要 Windows、.NET Framework 4.x 和可通过 `py -3` 启动的 Python 3。首次在项目目录的 Windows PowerShell 中运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
.\FileLens.exe
```

setup.ps1 在项目目录创建 .venv 并安装 requirements.txt 中的 Magika、Pillow 和 pypdfium2，需要能访问包源；也可通过 pip 配置本地 wheel 源。安装完成后运行不需要联网。高级用法：设置 FILELENS_PYTHON 为已安装上述依赖的 Python 可执行文件绝对路径。

### Office 转换组件

新环境使用 `tools/setup_office.py --vc-redist <VC143-CRT可再发行目录> --font-source <兼容字体Fonts目录>`；脚本核对固定 SHA-256 后从官方社区发行包提取转换器及字体工具。也可传 `--cache <下载缓存目录>`。构建时为提取字体工具需要下载社区服务器安装包，但不会安装服务器或将其完整打包。兼容字体可通过 `tools/setup_legacy_office.py` 准备，LibreOffice 仅用于开发字体来源及旧格式样本生成，不进入新版安装包。安装包已包含所需组件，最终用户不需要运行这些脚本。

安装包及完整 MSIX 的构建流程见 [release 说明](release/README.md)。

## 已知限制

### 文件大小、超时与进程隔离

图片最大 50 MiB、4,000 万像素，仅显示动画首帧；PDF 最大 100 MiB，分页渲染为图片，不执行脚本或打开外部链接，无法预览需要密码的文件。渲染最长 30 秒，失败回退十六进制。文本最多读取 5 MiB，超过上限时以十六进制显示。识别和预览使用独立进程，但目前没有 Windows 沙箱、网络隔离或内存配额，不能视为安全隔离。

### 依赖缺失与运行环境

若 Magika 不可用，界面明确提示并退回有限的签名识别；如果渲染库不可用，保留十六进制视图并提示失败。现有 .venv 可能使用本机已有 Python 包，不是可分发的独立安装包。

### Office 兼容性与缓存

支持 DOC、DOCX、XLS、XLSX、PPT、PPTX；原文件保持不变。Word 保留图片、表格、页眉和分页，Excel 按原打印设置分页，PPT 每张幻灯片作为一页。字体、复杂效果或缺失资源可能导致外观差异；PPT 动画和视频不播放。Office 文件最大 50 MiB，转换最多 60 秒；首次转换后复用本地 PDF 缓存，文件内容变化自动重新转换。缓存位于系统临时目录 FileLensOfficePreview，下次使用时清理超过 24 小时、16 份或 512 MiB 的旧缓存。

### OCR 识别边界与缓存

透明图片先合成为白底，按 EXIF 方向校正，识别输入最长边 2400 像素。扫描 PDF 为 OCR 单独渲染到最长边 2400 像素。识别过程独立运行，25 秒超时后保留图片预览和图片复制；输出最多 500,000 字符。模糊、手写、复杂表格和特殊方向文字可能识别不准，需核对结果。混合页面若已有文字层，当前优先复制其文字层，不自动补识别其中的图片。

OCR 结果缓存位于系统临时目录 FileLensOCRPreview，按图像内容复用。使用时清理超过 24 小时、64 项或 64 MiB 的旧缓存。原图和原 PDF 不变。测试样本可用 `.\.venv\Scripts\python.exe tools\make_ocr_fixtures.py` 生成。

### 文字定位与自动排版

PDF 使用原生字符框，扫描页和图片使用 OCR 逐字框；相对坐标跟随图片居中缩放，翻页/换文件清空选区。已核对带 90/180/270 度旋转、裁剪的 PDF 与真实像素对齐。拖选层最多 20,000 个字符框，超密页面其余文字可通过默认内容预览或整页复制获取。OCR 定位、复杂分栏和竖排可能有误，复制后请核对。

“原始版式”用于按原来的纸面位置查看和拖选。自适应排版会改变纸面位置，复杂分栏、合并单元格、字体及 OCR 误差可能影响重建效果，原文件不变。纯文本使用中文阅读字体与软换行；十六进制保持等宽固定列。

## 测试验证

以下为已有验证记录及复验入口，本次文档整理未重新执行这些测试。

### 基础识别与右键菜单

运行测试：`.\.venv\Scripts\python.exe -m unittest -v test_worker test_real_model`。已在 Windows 11 的“显示更多选项”中验证图片和 PDF 的右键启动、Magika 识别和预览，PDF 翻页正常。Windows 11 第一层菜单的开发版已在本机安装，并确认通过该入口打开 PDF 时识别、预览和翻页正常，详情见 modern-menu。右键注册需要当前用户注册表写入权限。

### 格式支持与预览样本

详细矩阵见 [FORMAT-SUPPORT.md](FORMAT-SUPPORT.md)。Office 文件优先转换为本地临时 PDF，再分页预览，保留排版和图片；DOCX 在转换失败时回退文字预览。无须安装 Microsoft Office。测试：`.\.venv\Scripts\python.exe -m unittest -v test_worker test_real_model test_formats test_office test_ocr test_text_layer`。界面检查前运行 `.\.venv\Scripts\python.exe Assets\make_preview_fixtures.py` 生成样本，再编译运行 Tests.UI.cs。

Office 测试样本生成（需开发环境中的 LibreOffice，见 tools/setup_legacy_office.py）：使用内置文档 Python 运行 tools/make_office_fixtures.py（仅测试需要 python-docx、openpyxl 和 python-pptx）。这些库不是应用运行依赖。

### 界面、选择与排版回归

界面回归检查：编译 FileLens.cs 和 Tests.UI.cs，指定 `/main:UIReview` 后运行；检查图表分组、重置、文本加载和窄窗口布局，并输出 Assets/ui-notebook*.png。

复验：Python 回归含 test_text_layer；C# 控件检查入口 /main:SelectionTests（FileLens.cs + Tests.Selection.cs），窗口检查入口 /main:UIReview。

回归：Python 增加 test_reflow；将 FileLens.cs 和 Tests.Responsive.cs 编译为 /main:ResponsiveTests，覆盖默认页面打开、宽窄窗口换行、图片实际绘制、表格、选区复制及复制内容稳定性。Tests.TextLayout.cs 检查纯文本排版，Tests.UI.cs 检查六种 Office、PDF 翻页和原图拖选。

### 缩放、占用文件与窗口关闭回归

将 `FileLens.cs` 和 `Tests.PreviewFix.cs` 编译为 `/main:PreviewFixTests` 后运行。测试启用跨线程控件访问检查及未处理异常直接抛出，覆盖中文路径下被读写占用的 DOCX/XLSX、文本预览、源文件不变、独占提示、缩放上下限、滚动、适应窗口、选区复制、翻页和窗口关闭。已有 `Tests.Responsive.cs` 同时启用严格异常与跨线程检查。

本轮验证通过：新增预览回归连续运行 6 次，以及自动排版和文字选择回归。占用场景使用持有读写句柄的测试进程模拟，未自动控制真实 Word/Excel。

### 缓存与有限重试回归

将 `FileLens.cs` 和 `Tests.Cache.cs` 编译为 `/main:CacheTests` 后运行。测试启用跨线程访问检查，并捕获测试异常以避免系统错误弹窗。使用隔离的临时缓存目录和独占句柄，覆盖：跨窗口持久缓存、时间与旧内容标记、3 次重试上限、自动恢复与缓存更新、切换文件和关闭取消、无缓存/缺页/删除/过期/损坏、Office 多页与缓存缩放，以及条目数、单条容量、总容量和缓存存储不可用的边界。

本轮通过缓存回归、`Tests.PreviewFix.cs`、`Tests.Responsive.cs`、`Tests.Selection.cs` 和 `python -m unittest -v test_worker`（6 项）。占用由测试进程模拟，未自动控制真实 Word/Excel。

### 非项目目录启动的 PDF 回归

`Tests.PdfLaunch.cs` 引用已构建的 `FileLens.exe` 编译运行，传入一份至少两页的 PDF 路径；可以从系统目录等非项目目录启动测试。测试开启跨线程检查，验证真实程序的打开、前两页渲染与翻页，失败时将原因写入标准错误并返回非零退出码。测试文档由运行者提供，不纳入仓库。

### 中文路径与诊断复制回归

预览进程明确使用 UTF-8 标准输入输出，不依赖资源管理器继承的控制台编码。`Tests.PathEncoding.cs` 编译为 `/main:PathEncodingTests` 后，依次传入 Python 可执行文件、worker.py 和 PDF 的完整路径；测试时将父进程环境设为 `PYTHONUTF8=0`、`PYTHONIOENCODING=gbk`，验证中文路径仍能正确传递。环境覆盖仅作用于 FileLens 启动的预览进程，不修改系统设置。

`Tests.Diagnostics.cs` 检查长诊断文字的可选择性、完整路径与错误报告、窄窗口复制入口及缓存状态。本轮在上述非 UTF-8 环境中通过两页 PDF 打开与翻页、诊断控件、缓存重试和缩放关闭回归。

### 原始版式平移回归

将 `FileLens.cs` 和 `Tests.Pan.cs` 编译为 `/main:PanTests` 后运行。覆盖拖动模式、中键、空格加左键、连续拖动坐标、四边限制、文字选区保持、松键/取消/失去鼠标捕获、无文字图片、适应窗口页面，以及窄窗口工具栏和拖动按钮状态。本轮同时通过 `Tests.Selection.cs` 与 `Tests.PreviewFix.cs` 回归。
