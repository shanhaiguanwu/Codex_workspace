# FileLens 1.3.0

## 更新内容

- “纸间”纯黑白阅读界面：压缩标题和导航，扩大正文；文档信息默认收起、按需展开。
- 图片、PDF 和 Office 原始页面可双击打开独立预览，支持 Enter 打开、Esc 关闭。
- 独立预览支持鼠标位置缩放、左键/中键/空格拖动、双击或 0 还原自适应。
- 在预览图片中拖选文字后 Ctrl+C 复制；支持 Ctrl+A、复制全部文字及拖动模式切换。
- 独立窗口保存图像和文字快照，主窗口切换文件不会改变已打开的预览。
- 保留连续阅读、目录导航、分页、查找、图片复制、OCR、Office 转换、缓存和错误诊断。

## 安装与验证

完整 Windows 11 x64 安装包内置 Python、OCR 和 ONLYOFFICE Community 离线转换器。下载地址：

[FileLens 1.3.0 Release](https://github.com/shanhaiguanwu/Codex_workspace/releases/tag/FileLens-v1.3.0)

发布附件提供 SHA256SUMS.txt、validation.json 和第三方源码说明。以 validation.json 中实际执行的项目为准，不将未执行的安装或升级检查标为通过。

## 已知限制

OCR 可能存在识别误差；缺少文字层时无法拖选图中文字。复杂文档排版仍可能有差异，源文件不会被修改。安装包未代码签名，原生窗口边框与滚动条随 Windows 主题。安装方式及第三方许可沿用 1.2.0；不替换已有 MSIX 安装。
