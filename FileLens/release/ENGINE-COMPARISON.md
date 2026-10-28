# Office 转换引擎评估（2026-10-28）

本次采用免费开源 ONLYOFFICE Community 10.0.0 转换器。六种格式均通过本项目样本验证，中文可复制、图片/表格/图表保留、Excel 两个工作表均导出，未发现水印。全部 SDK 排版资源、语言字典和兼容字体保留。与完整 LibreOffice 编辑器相比，分发独立转换组件直接降低安装与运行文件体积。

| 方案 | 大小证据 | 覆盖与限制 | 决定 |
| --- | --- | --- | --- |
| ONLYOFFICE Community 10.0.0 | 本次完整转换资源及兼容字体约 587.61 MiB，整个应用载荷约 890 MiB | 六格式实测通过；AGPL 及对应源码说明随包提供 | 采用 |
| MiniPdf 0.43.2 | 原生 exe 约 11.15 MiB | DOCX/XLSX/PPTX 可转换；DOC/XLS/PPT 实测不支持，无法保持全部格式 | 不采用 |
| ONLYOFFICE Document Builder 10.0.0 | 官方解压约 182.76 MiB | 六格式可转换；未授权实测有水印；Excel 默认仅活动工作表 | 免费模式不采用；商业授权需询价 |
| Aspose.Words/Cells/Slides .NET 26.10 | 三个 .NET Framework 核心 DLL 合计约 75.21 MiB，仅静态包清单测量，未含依赖或安装器 | 厂商宣称涵盖六格式；本轮未做完整授权版实测，不能视为已通过等价验证 | 付费备选，未接入 |

[Document Builder 官方许可说明](https://api.onlyoffice.com/docs/document-builder/get-started/installing/)：免费版带水印，去除限制需商业授权，未使用或修改其水印逻辑。

[Aspose.Total .NET 官方价格](https://purchase.aspose.com/pricing/total/net)：Developer Small Business US$3,999（一个部署地点），Developer OEM US$11,997（无限部署地点），SDK US$79,980。它们是不同授权类别，不应仅按起售价判断分发权限；实际应用分发需厂商确认。未购买、未接受新的付费协议。

旧版 Document Builder 8.2 虽实测无水印，但安装器附带商业 EULA，因此未作为免费开源替代品分发。Apache POI 等解析库不能直接替代完整页面渲染器，本轮没有用文字抽取来替换原页面排版。

复验工具 tools/evaluate_office_engine.py 使用合成样本，记录页数、提取文字、源文件哈希和逐页渲染图。它是开发评估工具，不进入安装包。复杂分栏、字体替代、特殊图形及合并单元格仍可能与 Microsoft Office 或旧引擎不同；样本验证不等于所有文档像素一致。
