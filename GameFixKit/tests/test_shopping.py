import http.client
import json
import unittest
from unittest.mock import patch

from gamefixkit import shopping


class ShoppingTests(unittest.TestCase):
    @patch("gamefixkit.shopping.http.client.HTTPConnection")
    def test_paginated_results_use_local_get(self, connect):
        response = connect.return_value.getresponse.return_value
        response.status = 200
        item = {"商品信息": {"商品标题": "RTX 4070 SUPER"}, "ai_analysis": {"reason": "型号符合"}}
        response.read.side_effect = [
            json.dumps({"files": [shopping.EXAMPLE]}).encode(),
            json.dumps({"total_items": 21, "items": [item]}).encode(),
        ]
        self.assertEqual(shopping.result_files(), [shopping.EXAMPLE])
        self.assertEqual(shopping.result_page(shopping.EXAMPLE, 2), ([item], 2))
        connect.assert_called_with("127.0.0.1", 8000, timeout=5)
        connect.return_value.request.assert_called_with(
            "GET", f"/api/results/{shopping.EXAMPLE}?page=2&limit=20"
        )

    @patch("gamefixkit.shopping.http.client.HTTPConnection")
    def test_redirect_is_rejected(self, connect):
        connect.return_value.getresponse.return_value.status = http.client.FOUND
        with self.assertRaisesRegex(ValueError, "302"):
            shopping.result_files()
        connect.return_value.request.assert_called_once_with("GET", "/api/results/files")

    def test_only_goofish_https_links_are_accepted(self):
        link = "https://www.goofish.com/item?id=123"
        self.assertEqual(shopping.product_link(link), link)
        for value in ("javascript:alert(1)", "https://www.goofish.com@elsewhere.test/item",
                      "https://www.goofish.com.evil.test/item", "https://["):
            self.assertEqual(shopping.product_link(value), "")
