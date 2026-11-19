# 支持中国支付方式的美国 VPS 套餐

官网核对日期为 **2026-11-19**。以下为 Linux VPS 的公开参考价。¥ 为人民币，US$ 为美元。美国节点库存、可用支付方式、续费价及实付金额以对应账户的结账页为准。本次未下单或测试支付。

## 套餐对比

| 服务商与套餐 | 美国机房 | 规格与流量 | 官网参考价 | 支付方式与来源 |
| --- | --- | --- | --- | --- |
| 腾讯云中国站 · 轻量应用服务器入门型 | 硅谷、弗吉尼亚 | 2 vCPU / 2 GB / 40 GB SSD，512 GB/月，峰值 20 Mbps | **¥30/月** | 微信支付、QQ 钱包或网银充值，需实名认证。[价格表](https://cloud.tencent.com/document/product/1207/73452) · [充值说明](https://cloud.tencent.com/document/product/555/7425) |
| 腾讯云中国站 · 轻量应用服务器锐驰型 | 硅谷、弗吉尼亚 | 2 vCPU / 2 GB / 40 GB SSD，不限月流量，峰值 200 Mbps | **¥40/月** | 微信支付、QQ 钱包或网银充值，需实名认证。[价格表](https://cloud.tencent.com/document/product/1207/73452) · [充值说明](https://cloud.tencent.com/document/product/555/7425) |
| LightNode · Start | 硅谷、华盛顿特区 | 1 vCPU / 2 GB / 50 GB NVMe，1 TB 流量 | **US$7.71/月折算**，官网另列小时价 US$0.012 起 | 支付宝、银联。[美国套餐](https://go.lightnode.com/the-united-states-vps) · [支付宝说明](https://go.lightnode.com/alipay-vps) · [支付方式](https://www.lightnode.com/en-us) |
| LightNode · Agency | 硅谷、华盛顿特区 | 2 vCPU / 4 GB / 50 GB NVMe，2 TB 流量 | **US$14.70/月折算** | 支付宝、银联。[美国套餐](https://go.lightnode.com/the-united-states-vps) · [支付方式](https://www.lightnode.com/en-us) |
| RackNerd · KVM 512 MB | 公开列表包括洛杉矶、圣何塞、西雅图、达拉斯、芝加哥和纽约，按库存选 | 1 vCPU / 512 MB / 30 GB SSD，500 GB 流量，含 1 个 IPv4 | **US$26.99/年**，折合 US$2.25/月，一次付全年 | 支付宝。[KVM 套餐](https://www.racknerd.com/kvm-vps) · [支付说明](https://my.racknerd.com/index.php?language=english&rp=%2Fknowledgebase%2F7%2FWhat-payment-methods-do-you-accept.html) |
| Vultr · Cloud Compute Shared CPU | 洛杉矶、西雅图、新泽西等，按控制台选择 | 产品起步规格为 1 vCPU / 512 MB / 10 GB，按节点核对可选配置与 IP | **US$0.005/小时起**，所选美国节点和带公网 IPv4 的规格可能更贵 | 支付宝、银联。[规格与起价](https://docs.vultr.com/product-overviews/cloud-compute) · [机房](https://docs.vultr.com/vultr-server-status-json-endpoints) · [支付说明](https://docs.vultr.com/support/platform/billing/what-payment-methods-do-you-accept) |

LightNode 的月折算价用于比较，实际按控制台显示的计费周期结算。腾讯云的 Mbps 是峰值带宽，GB 是流量额度。

## 怎么选

- **微信支付、预算 ¥30/月**。先查腾讯云入门型在硅谷或弗吉尼亚的库存。每月流量预计超过 512 GB 时，再对比 ¥40/月的锐驰型。
- **支付宝、先测美国东西海岸的线路**。用 LightNode Start 或 Vultr 的小时计费方案，先确认所选节点有公网 IPv4，再用自己的网络测延迟和丢包。
- **低预算长期运行轻量服务**。RackNerd 的年付档可作候选。512 MB 更适合纯命令行和少量后台服务。下单前确认美国机房有货与次年续费价。

## 下单前核对

1. 结账页是否显示目标美国机房、实际支付入口、最低充值额、首期和续费金额。美元账单还应查看支付渠道的人民币折算。
2. 是否包含可直接访问的公网 IPv4，重建或更换实例时 IP 是否保留。需要做双栈测试时，也要确认该节点和套餐能分配公网 IPv6。
3. 用于项目的 WireGuard 测试时，确认实例与云防火墙支持入站 UDP，并核对峰值带宽、月流量及超额费用。
