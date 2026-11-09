import math
import tkinter as tk
import unittest

from gamefixkit.shopping import PriceTrend, parse_price_trend, price_summary_text


class PriceTrendDataTests(unittest.TestCase):
    def test_days_are_sorted_and_zero_and_missing_prices_stay_distinct(self):
        self.assertEqual(parse_price_trend([
            {"day": "2026-11-09", "avg_price": None, "median_price": 20},
            {"day": "2026-11-07", "avg_price": 0, "median_price": None},
        ]), [("2026-11-07", 0.0, None), ("2026-11-09", None, 20.0)])

    def test_invalid_dates_prices_and_oversized_payload_are_rejected(self):
        invalid = [None, {}, [None], [{"day": "bad"}], [{"day": "2026-02-30"}],
                   [{"day": "20261109"}], [{"day": "2026-11-09"}] * 2, [{}] * 367]
        for value in (True, "100", -1, float("nan"), float("inf"), 10 ** 400):
            invalid.append([{"day": "2026-11-09", "avg_price": value}])
            invalid.append([{"day": "2026-11-09", "median_price": value}])
        for data in invalid:
            with self.subTest(data=str(data)[:120]), self.assertRaises(ValueError):
                parse_price_trend(data)

    def test_statistics_use_chinese_labels_and_do_not_invent_missing_prices(self):
        text = price_summary_text({"sample_count": 0, "unique_items": 0, "avg_price": 0, "median_price": None})
        self.assertIn("样本数：0", text)
        self.assertIn("不同商品数：0", text)
        self.assertIn("均价：¥0", text)
        self.assertIn("中位价：暂无", text)
        self.assertNotIn("avg_price", text)
        for data in ([], {"sample_count": True}, {"unique_items": -1}, {"min_price": "100"}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                price_summary_text(data)


class PriceTrendWidgetTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.graph = PriceTrend(self.root)
        self.graph.pack(fill="both", expand=True)
        self.root.geometry("320x260")
        self.root.deiconify()
        self.root.update()

    def test_missing_values_break_lines_and_dates_use_real_spacing(self):
        self.graph.set_points(parse_price_trend([
            {"day": "2026-11-01", "avg_price": 100, "median_price": 90},
            {"day": "2026-11-02", "avg_price": None, "median_price": 110},
            {"day": "2026-11-05", "avg_price": 200, "median_price": 180},
        ]))
        self.assertEqual([self.graph.type(item) for item in self.graph.find_withtag("均价")], ["oval", "oval"])
        self.assertIn("line", [self.graph.type(item) for item in self.graph.find_withtag("中位价")])
        x = self.graph.x_positions
        self.assertAlmostEqual((x[1] - x[0]) / (x[2] - x[0]), .25)
        self.graph.event_generate("<Button-1>", x=int(x[0]), y=100)
        self.root.update()
        self.assertEqual(self.graph.selected, 0)
        self.assertIn("2026-11-01", self.graph.itemcget(self.graph.find_withtag("readout")[0], "text"))
        self.graph.focus_force()
        self.graph.event_generate("<Right>")
        self.root.update()
        self.assertEqual(self.graph.selected, 1)
        self.graph.event_generate("<End>")
        self.root.update()
        self.assertEqual(self.graph.selected, 2)

    def test_single_zero_price_and_resize_do_not_produce_invalid_coordinates(self):
        self.graph.set_points(parse_price_trend([{"day": "2026-11-09", "avg_price": 0, "median_price": 0}]))
        for size in ("320x260", "680x440", "480x320"):
            self.root.geometry(size)
            self.root.update()
            self.assertTrue(self.graph.find_withtag("均价"))
            self.assertIn("¥0", self.graph.itemcget(self.graph.find_withtag("readout")[0], "text"))
            for item in self.graph.find_withtag("均价") + self.graph.find_withtag("中位价"):
                coordinates = self.graph.coords(item)
                self.assertTrue(all(math.isfinite(value) for value in coordinates))
                self.assertTrue(all(0 <= value <= self.graph.winfo_width() for value in coordinates[::2]))
                self.assertTrue(all(0 <= value <= self.graph.winfo_height() for value in coordinates[1::2]))
        self.graph.set_points(parse_price_trend([{"day": "2026-11-09"}]))
        self.assertTrue(self.graph.find_withtag("empty"))
        self.assertFalse(self.graph.find_withtag("均价"))
