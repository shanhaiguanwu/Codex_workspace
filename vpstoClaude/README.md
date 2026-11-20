# vpstoClaude

个人 VPS 出口诊断工具与 Windows 全隧道客户端实验项目。在 MyIP 的 Claude 专项页对照浏览器、电脑终端和 VPS 宿主机访问 Claude 网页与 API 域名时的出口，分别记录电脑常态和开启代理后的结果。

[支持中国支付方式的美国 VPS 套餐清单](US-VPS-China-Payments.md)

## 源码与构建

基础项目为 [jason5ng32/MyIP](https://github.com/jason5ng32/MyIP)，基准提交为 [bddf984](https://github.com/jason5ng32/MyIP/commit/bddf98483b38d24b4660abbb9b9b411b749f32be)。本目录的 [定制补丁](myip-claude.patch) 包含专项页面、工具入口、六种语言资源、终端探针和回归测试。保留上游版权声明及 [AGPL-3.0 许可证](LICENSE)。

在本目录运行以下命令。需要 Git、Docker 和可访问上游源码与依赖的网络。最后一条命令将服务绑定到本机；如端口已被占用，可更换冒号左侧的端口。

```shell
git clone https://github.com/jason5ng32/MyIP.git MyIP
git -C MyIP checkout --detach bddf98483b38d24b4660abbb9b9b411b749f32be
git -C MyIP apply --check ../myip-claude.patch
git -C MyIP apply ../myip-claude.patch
docker build -t myip-personal:claude ./MyIP
docker run -d --name myip-personal -p 127.0.0.1:18966:18966 myip-personal:claude
```

## 使用与验证

打开 [本机 Claude 专项页](http://localhost:18966/tools/claude)。先在电脑常态采样，再自行开启代理并在同一页选中第二种环境复测。下载页面内的探针，在实际 Windows 终端或 VPS 宿主机用 Node.js 22+ 与 curl 生成对应 JSON，再在浏览器中导入。报告仅保留在页面内存中。真实 API 流式测试需要显式启用，可产生费用。

浏览器网络环境检测会分别保留两种环境的 IPv4／IPv6 网页出口、DNS 解析器样本、WebRTC 公网地址、语言和时区。第三方探针在点击“开始检测”后运行。Claude 域名出口与通用网页出口分栏显示。

### 彩色网络评估与 Claude 使用建议

检测完成后，“Claude 网络信号评估”会对照 Claude 网页与 API、通用网页出口和 WebRTC。出口只在相同地址族之间比较。

| 颜色 | 含义与使用建议 |
| --- | --- |
| 绿色 | 可比较的出口一致。先确认实际所在地属于官方支持地区，再通过 Claude 官网访问。 |
| 黄色 | 观测到出口差异。查看具体路径，在同一浏览器和网络下复测。 |
| 灰色 | 当前证据不足。可以补测，或从相应 Claude 域名的诊断页粘贴结果。 |
| 蓝色 | 已观测到 IPv6 网页出口或 DNS 解析器样本。 |

IPv6 或 DNS 缺少样本时会单独提示。账号风控和地区资格无法从这些网络样本判断。[Anthropic 支持地区政策](https://www.anthropic.com/legal/supported-regions) · [Claude 官方登录问题排查](https://support.claude.com/en/articles/12466728-troubleshoot-claude-error-messages)

既有本机验证记录：浏览器与 Windows 报告的两个官方域名均可对照；双场景页面已验证切换后保留前一次采样，相关构建及 71 项测试通过。可在已还原的 MyIP 源码目录用 Node.js 26 执行下列核心测试。

```shell
node --test tests/claude-environment.test.js tests/claude-terminal.test.js tests/claude-trace.test.js
```

## Windows 客户端实验包

v0.1.1 的主窗口新增 **VPS 连接配置**。可填写 VPS IPv4、WireGuard 端口和公钥、隧道地址、DNS、HTTPS 探针及预期出口，并在连接前校验格式。仅 IPv4 时可将 IPv6 三项留空。

直接打开构建产物即可试填。正式保存请在专用测试机打开已安装版本，授权管理员窗口，停止控制服务并确认保护已解除。首次保存通过独立的掩码框输入 Windows 端 WireGuard 私钥，使用 DPAPI 加密存储。已有配置留空可保留私钥。

- [Windows x64 v0.1.1 安装包](release/vpstoClaude-0.1.1.zip?raw=true) · [SHA-256 校验文件](release/vpstoClaude-0.1.1.zip.sha256?raw=true)
- [v0.1.1 离线安装与配置](client/INSTALL.md) · [构建、打包与恢复](client/README.md)
- 旧版归档 [Windows x64 v0.1.0](release/vpstoClaude-0.1.0.zip) · [SHA-256](release/vpstoClaude-0.1.0.zip.sha256) · [构建与依赖来源](release/BUILD-INFO-0.1.0.json)
- [WFP 与抓包原型](m0/README.md) · [客户端系统设计](Windows个人VPS代理客户端设计.md) · [M0 防泄漏测试清单](M0防泄漏测试清单.md)

候选包内含经校验的 wireguard-go 0.0.20250522 与签名的 Wintun 0.14.1。x64 编译、模拟状态机、本机命名管道、状态窗口与包内文件哈希已验证。真实 SCM 安装、隧道连接、冷启动和独立网关防泄漏验收仍待专用测试机完成。

公网出口采样只说明当前请求的路径。VPS 与真实付费流式请求尚未完成端到端验收。原始抓包和本机诊断日志由执行者本地限权保存。
