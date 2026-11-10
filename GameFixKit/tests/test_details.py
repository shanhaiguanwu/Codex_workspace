import copy
import unittest

from gamefixkit import details


def full_record():
    return {
        "任务名称": "演示显卡任务", "爬取时间": "2026-11-10T08:30:00+08:00", "_status": "hidden",
        "_hidden_reason": "rule", "_matched_blacklist_keywords": ["维修"],
        "商品信息": {"商品ID": "123", "商品标题": "演示商品", "当前售价": 0, "商品描述": "仅用于测试\n保留完整描述",
                     "商品标签": ["包邮", "个人"], "商品图片列表": ["https://img.alicdn.com/fixture.jpg"]},
        "卖家信息": {"卖家昵称": "演示卖家", "卖家注册时长": "5年", "作为卖家的好评率": "100%",
                     "卖家发布的商品列表": [{"商品标题": "旧显卡", "商品价格": "2000", "商品状态": "已售"}],
                     "卖家收到的评价列表": [{"评价内容": "包装完整", "评价类型": "好评", "评价来源角色": "买家"}]},
        "ai_analysis": {"is_recommended": False, "analysis_source": "ai", "reason": "需确认维修历史", "value_score": 0,
                        "risk_tags": ["维修历史待核实"], "matched_keywords": [], "keyword_hit_count": 0,
                        "prompt_version": "fixture-v1", "criteria_analysis": {
                            "model_chip": {"status": "PASS", "comment": "型号一致", "evidence": "商品标题"},
                            "seller_type": {"status": "CONDITIONAL", "persona": "个人玩家", "analysis_details": {
                                "buying_behavior": {"comment": "需进一步核实", "evidence": "原始评价记录"}}}},
                        "future_analysis": {"other_fact": "保留扩展依据"}},
        "price_insight": {"observation_count": 0, "min_price": 0, "market_avg_price": None, "price_change_amount": -100},
        "future_root": {"value": "保留采集扩展"},
    }


class RecordDetailTests(unittest.TestCase):
    def test_full_record_is_grouped_translated_and_never_mutated(self):
        record = full_record()
        before = copy.deepcopy(record)
        result = details.record_details(record)
        for value in ("【商品信息】", "商品ID：123", "保留完整描述", "最低价（元）：0", "价格变化（元）：-100",
                      "商品状态：已隐藏", "隐藏原因：命中屏蔽词", "保留采集扩展"):
            self.assertIn(value, result["reason"])
        for value in ("【卖家资料】", "演示卖家", "5年", "100%", "【卖家发布的商品】", "旧显卡", "第 1 条", "包装完整"):
            self.assertIn(value, result["seller_details"])
        for value in ("原分析是否推荐：不推荐", "分析来源：AI 分析", "分析评分：0", "风险标签", "结论：通过",
                      "结论：有条件通过", "卖家画像：个人玩家", "购买行为", "依据：原始评价记录", "保留扩展依据"):
            self.assertIn(value, result["analysis_details"])
        self.assertEqual(record, before)

    def test_missing_false_zero_and_unrecognized_recommendations_are_not_confused(self):
        for value, label in ((None, "未确定"), (False, "不推荐"), (True, "推荐"), ("false", "未确定"), (0, "未确定")):
            with self.subTest(value=value):
                text = details.record_details({"ai_analysis": {"is_recommended": value, "keyword_hit_count": 0}})["analysis_details"]
                self.assertIn("原分析是否推荐：" + label, text)
                self.assertIn("关键词命中数：0", text)
        text = details.record_details({"商品信息": {"当前售价": 0}, "_effective_hidden": False})["reason"]
        self.assertIn("当前售价：0", text)
        self.assertIn("发布时间：暂无", text)
        self.assertIn("当前是否隐藏：否", text)

    def test_keyword_mode_unknown_fields_and_future_status_are_kept(self):
        text = details.record_details({"ai_analysis": {"analysis_source": "keyword", "reason": "命中指定词",
            "matched_keywords": ["4070"], "criteria_analysis": {"future_rule": {"status": "FUTURE", "comment": "新增条件"}}}})["analysis_details"]
        for expected in ("分析来源：关键词规则", "命中关键词", "4070", "扩展字段（future_rule）", "结论：FUTURE", "新增条件"):
            self.assertIn(expected, text)

    def test_malformed_sections_and_nested_mixed_values_do_not_crash(self):
        result = details.record_details({"商品信息": "旧版商品文本", "卖家信息": ["旧版卖家文本"], "ai_analysis": 5,
                                         "price_insight": {"avg_price": float("nan")}})
        self.assertIn("数据格式异常", result["reason"])
        self.assertIn("旧版商品文本", result["reason"])
        self.assertIn("旧版卖家文本", result["seller_details"])
        self.assertIn("数据格式异常", result["analysis_details"])
        self.assertIn("无效数值", result["reason"])
        self.assertIn("无条目", details.render({"列表": []}))
        self.assertIn("无字段", details.render({"对象": {}}))

    def test_long_and_deep_records_are_bounded_with_a_complete_record_hint(self):
        long = details.record_details({"商品信息": {"商品描述": "长" * 100_000 + "末尾标记"}})["reason"]
        self.assertLessEqual(len(long), details.DISPLAY_LIMIT + 100)
        self.assertIn("原始", long)
        nested = {"comment": "深层证据"}
        for _ in range(20):
            nested = {"analysis_details": nested}
        text = details.record_details({"ai_analysis": {"criteria_analysis": nested}})["analysis_details"]
        self.assertIn("内容嵌套较深", text)

    def test_rating_timestamps_show_local_date_and_keep_original_seconds_or_milliseconds(self):
        seconds = details.render({"评价": {"评价时间": 1717392000}})
        milliseconds = details.render({"评价": {"评价时间": "1717392000000"}})
        self.assertEqual(seconds.split("（原始值")[0], milliseconds.split("（原始值")[0])
        self.assertRegex(seconds, r"评价时间：\d{4}-\d{2}-\d{2} ")
        self.assertIn("原始值：1717392000000", milliseconds)
        self.assertIn("评价时间：原始日期文本", details.render({"评价": {"评价时间": "原始日期文本"}}))


if __name__ == "__main__":
    unittest.main()
