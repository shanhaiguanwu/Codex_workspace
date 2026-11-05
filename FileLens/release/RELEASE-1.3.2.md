# FileLens 1.3.2

修复原始版式及独立图片预览中的表格文字拖选：按文字的视觉行及列间距计算选区，避免按内部存储顺序夹带其他行或相邻列的文字。复制内容、高亮和选区边界使用同一范围；列间空白不再连片高亮。

覆盖同一行、单列跨行、跨列、反向及部分文字拖选、缩放、查找和全选回归。列边界目前按文字间距推断，紧密排版、合并单元格及 OCR 定位误差仍可能影响结果。

包含 1.3.1 的程序内“打开方式…”及资源管理器“打开方式”集成。

Windows 11 x64 当前用户完整安装包，包含 Office 转换器、OCR 和 Python 运行环境，无需另装依赖。安装包未进行代码签名。

已实际覆盖安装到 1.3.2，核对主程序 SHA-256 与测试版本一致，无需重启。SelectionTests、PanTests、NavigationTests 通过；安装后使用自带运行环境通过六种 Office 格式、中文图片 OCR、扫描 PDF OCR 共 8 组验证。用户原始问题文件仍待实测。

安装包及校验文件见 [FileLens 1.3.2 Release](https://github.com/shanhaiguanwu/Codex_workspace/releases/tag/FileLens-v1.3.2)。
