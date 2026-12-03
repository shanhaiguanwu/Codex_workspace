# FileLens 1.3.4

Windows 11 x64 当前用户安装包，内含 Python、本地 OCR 和 ONLYOFFICE Community 预览组件。

## 新增源码预览

- 支持截至 PHP、Lua 的 15 种编程、脚本和查询语言，另支持 6 种文档与数据格式及 3 种语法变体，共 40 个文件扩展名。
- 源码以只读方式显示，支持语法高亮、行号、查找、复制和 Ctrl+G 跳转。异步着色保留阅读位置和选区。
- Markdown 中有 50 个围栏别名可使用对应语言的语法高亮。完整清单见 [使用文档](https://github.com/shanhaiguanwu/Codex_workspace/blob/main/FileLens/README.md#源码预览)。

## 验证与下载

已对 1.3.4 安装包完成独立安装、启动和卸载验证。PHP、Lua、Markdown 的源码阅读操作、Office 与 OCR 样本、双页 PDF 和扫描 PDF 转 Markdown 均通过。

可直接运行安装 EXE，或解压安装 ZIP 后运行其中的 EXE。安装包未签名，校验值与验证报告见 `SHA256SUMS.txt` 和 `validation.json`。ONLYOFFICE Community 对应源码与第三方许可说明见 `office-SOURCES.txt`。

[源码预览合并提交](https://github.com/shanhaiguanwu/Codex_workspace/commit/1f31f6b9b676f299e0a8dd2dd42257366c1a682f)
