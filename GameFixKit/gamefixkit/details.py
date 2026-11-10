"""只读商品详情：翻译字段与状态，保留原值和未知扩展信息。"""

import math
from datetime import datetime


LABELS = {
    "is_recommended": "原分析是否推荐", "reason": "推荐理由", "analysis_source": "分析来源",
    "keyword_hit_count": "关键词命中数", "matched_keywords": "命中关键词", "value_score": "分析评分",
    "value_summary": "价值评价", "prompt_version": "提示词版本", "risk_tags": "风险标签",
    "error": "分析错误", "criteria_analysis": "逐项分析依据",
    "status": "结论", "comment": "说明", "evidence": "依据", "persona": "卖家画像",
    "analysis_details": "详细分析", "model_chip": "型号与芯片", "battery_health": "电池健康",
    "condition": "成色", "history": "使用与维修历史", "seller_type": "卖家类型",
    "shipping": "交易与发货", "seller_credit": "卖家信用", "temporal_analysis": "交易时间分布",
    "selling_behavior": "出售行为", "buying_behavior": "购买行为", "behavioral_summary": "行为总结",
    "observation_count": "观察次数", "current_price": "当前价（元）", "avg_price": "历史均价（元）",
    "median_price": "历史中位价（元）", "min_price": "最低价（元）", "max_price": "最高价（元）",
    "market_avg_price": "市场均价（元）", "market_median_price": "市场中位价（元）",
    "price_change_amount": "价格变化（元）", "price_change_percent": "价格变化（%）",
    "deal_score": "价格参考评分", "deal_label": "价格参考评价", "first_seen_at": "首次发现时间",
    "last_seen_at": "最近发现时间", "_status": "商品状态", "_effective_hidden": "当前是否隐藏",
    "_hidden_reason": "隐藏原因", "_matched_blacklist_keywords": "命中屏蔽词",
}
ENUMS = {
    "analysis_source": {"ai": "AI 分析", "keyword": "关键词规则"},
    "status": {"PASS": "通过", "FAIL": "不通过", "CONDITIONAL": "有条件通过", "UNKNOWN": "未知",
               "UNCERTAIN": "不确定", "PENDING": "待确认", "NEED_CONFIRM": "需确认"},
    "_status": {"active": "正常", "hidden": "已隐藏", "expired": "已过期"},
    "_hidden_reason": {"manual": "手动隐藏", "rule": "命中屏蔽词", "expired": "已过期"},
}
SECTIONS = ("筛选概况", "商品信息", "价格参考", "采集与状态", "卖家资料", "卖家发布的商品",
            "卖家收到的评价", "分析结论", "逐项分析依据", "分析扩展字段")
DISPLAY_LIMIT = 60_000


def _scalar(value, key):
    if key == "is_recommended":
        if type(value) is bool:
            return "推荐" if value else "不推荐"
        if value is None:
            return "未确定（原记录未提供）"
        return f"未确定（原值：{str(value)[:200]}）"
    if value is None:
        return "暂无"
    if type(value) is bool:
        return "是" if value else "否"
    if isinstance(value, float) and not math.isfinite(value):
        return f"无效数值（{value}）"
    if key == "评价时间" and (type(value) in (int, float) or
                            isinstance(value, str) and value.isascii() and value.isdigit() and len(value) in (10, 13)):
        try:
            stamp = float(value)
            local = datetime.fromtimestamp(stamp / 1000 if abs(stamp) >= 100_000_000_000 else stamp).astimezone()
            return f"{local.isoformat(sep=' ', timespec='seconds')}（原始值：{value}）"
        except (ValueError, OverflowError, OSError):
            pass
    if isinstance(value, str):
        if not value.strip():
            return "未提供"
        return ENUMS.get(key, {}).get(value, value)
    return str(value)


def render(sections):
    parts = []
    remaining = DISPLAY_LIMIT
    shortened = False

    def add(text):
        nonlocal remaining, shortened
        if len(text) > remaining:
            shortened = True
        parts.append(text[:remaining])
        remaining = max(0, remaining - len(text))

    def fields(value, depth=0, key=""):
        nonlocal shortened
        if remaining == 0:
            shortened = True
            return
        indent = "  " * depth
        if isinstance(value, (dict, list)):
            if depth >= 8:
                add(indent + "内容嵌套较深，请在「原始」页查看。\n")
                shortened = True
                return
            if not value:
                add(indent + ("无字段（原记录为空对象）" if isinstance(value, dict) else "无条目（原记录为空列表）") + "\n")
            for name, item in (value.items() if isinstance(value, dict) else enumerate(value, 1)):
                if remaining == 0:
                    shortened = True
                    break
                label = (LABELS.get(name, f"扩展字段（{name}）" if str(name).isascii() else str(name))
                         if isinstance(value, dict) else f"第 {name} 条")
                if isinstance(item, (dict, list)):
                    count = f"（共 {len(item)} 条）" if isinstance(item, list) else ""
                    add(indent + label + count + "\n")
                    fields(item, depth + 1, name)
                else:
                    add(indent + label + "：" + _scalar(item, name) + "\n")
            return
        add(indent + _scalar(value, key) + "\n")

    for title, value in sections.items():
        if remaining == 0:
            shortened = True
            break
        add(f"【{title}】\n")
        fields(value)
        add("\n")
    if shortened:
        parts.append("\n内容较长或嵌套较深，余下内容请在「原始」页查看完整记录。")
    return "".join(parts)


def record_details(record):
    product = record.get("商品信息")
    analysis = record.get("ai_analysis")
    seller = record.get("卖家信息")
    summary = {key: analysis.get(key) if isinstance(analysis, dict) else None
               for key in ("is_recommended", "analysis_source", "reason")}
    if isinstance(product, dict):
        product = {**dict.fromkeys(("商品标题", "商品ID", "当前售价", "发布时间", "发货地区")), **product}
    elif product is not None:
        product = {"数据格式异常（保留原值）": product}
    metadata = {key: value for key, value in record.items()
                if key not in ("商品信息", "卖家信息", "ai_analysis", "price_insight")}
    product_sections = {"筛选概况": summary, "商品信息": product, "价格参考": record.get("price_insight"), "采集与状态": metadata}
    if isinstance(seller, dict):
        seller_sections = {"卖家资料": {key: value for key, value in seller.items()
                                      if key not in ("卖家发布的商品列表", "卖家收到的评价列表")},
                           "卖家发布的商品": seller.get("卖家发布的商品列表"), "卖家收到的评价": seller.get("卖家收到的评价列表")}
    else:
        seller_sections = {"卖家资料": seller if seller is None else {"数据格式异常（保留原值）": seller}}
    if isinstance(analysis, dict):
        keys = ("is_recommended", "analysis_source", "reason", "value_score", "value_summary", "risk_tags",
                "matched_keywords", "keyword_hit_count", "prompt_version", "error")
        analysis_sections = {"分析结论": {key: analysis.get(key) for key in keys},
                             "逐项分析依据": analysis.get("criteria_analysis"),
                             "分析扩展字段": {key: value for key, value in analysis.items() if key not in (*keys, "criteria_analysis")}}
    else:
        analysis_sections = {"分析结论": analysis if analysis is None else {"数据格式异常（保留原值）": analysis}}
    return {"reason": render(product_sections), "seller_details": render(seller_sections), "analysis_details": render(analysis_sections)}
