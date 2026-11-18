# vpstoClaude

个人 VPS 出口诊断工具。在 MyIP 的 Claude 专项页对照浏览器、电脑终端和 VPS 宿主机访问 Claude 网页与 API 域名时的出口，分别记录电脑常态和开启代理后的结果。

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

既有本机验证记录：浏览器与 Windows 报告的两个官方域名均可对照；双场景页面已验证切换后保留前一次采样，相关构建及 71 项测试通过。可在已还原的 MyIP 源码目录用 Node.js 26 执行下列核心测试。

```shell
node --test tests/claude-terminal.test.js tests/claude-trace.test.js
```

## 设计与限制

Windows 全隧道客户端处于设计阶段。[客户端系统设计](Windows个人VPS代理客户端设计.md) · [M0 防泄漏测试清单](M0防泄漏测试清单.md)

公网出口采样只说明当前请求的路径。VPS 与真实付费流式请求尚未完成端到端验收；M0 清单中的数据是示例。项目当前提供诊断功能，没有已发布的 VPN 客户端安装包。
