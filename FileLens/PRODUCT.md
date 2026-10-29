# FileLens

<!-- impeccable:product-schema 1 -->

## Platform

Windows desktop, .NET Framework WinForms (not a web surface).

## Users

日常阅读文件、快速预览文档的 Windows 用户。

## Product Purpose

从本地打开文件并阅读原始版式或自适应内容。此次重设计优先扩大阅读区域、减少界面干扰。

## Capabilities and Constraints

保留文本、图片、PDF、Office 预览、OCR、复制、查找、页码跳转、缩放、同目录导航、最近打开和诊断功能。保持本地只读预览和已有快捷键。沿用 WinForms 与系统字体，不引入 UI 框架。

## Product Principles

- 内容优先，常用操作可发现。
- 文档信息按需展开。
- 窄窗口也能阅读和操作。

## Brand Commitments

用户选择“纸间”方向；界面配色仅使用纯黑 #000000 与纯白 #FFFFFF。保留源文档和图片本身的颜色，不篡改文件内容。

## Evidence on Hand

FileLens.cs、README.md、Tests.*.cs 和 Assets/ 中的截图与文件样本。
