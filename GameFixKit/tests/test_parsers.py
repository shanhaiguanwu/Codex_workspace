"""纯函数/静态目录的单元测试（不写系统）。"""

import unittest

from gamefixkit import catalog, detect, repair


class CatalogTests(unittest.TestCase):
    def test_directx_catalog(self):
        self.assertGreater(len(catalog.DIRECTX_ALL_DLLS), 80)
        for dll in catalog.DIRECTX_CRITICAL:
            self.assertIn(dll, catalog.DIRECTX_ALL_DLLS)
        self.assertEqual(len(set(catalog.DIRECTX_ALL_DLLS)), len(catalog.DIRECTX_ALL_DLLS))

    def test_official_urls_https(self):
        for url in (*catalog.VC_REDIST_URLS.values(), catalog.DIRECTX_REDIST_URL):
            self.assertTrue(url.startswith("https://"), url)

    def test_core_services(self):
        names = [s["name"] for s in catalog.CORE_SERVICES]
        self.assertIn("Audiosrv", names)
        self.assertIn("PlugPlay", names)
        self.assertEqual(len(names), len(set(names)))


class ParserTests(unittest.TestCase):
    VDF = (
        '"libraryfolders"\n{\n'
        '  "contentstatsid" "123"\n'
        '  "0" { "path" "D:\\\\SteamLibrary" "label" "" }\n'
        '  "1" { "path" "E:\\\\Games\\\\Steam" }\n}\n'
    )

    def test_steam_vdf_paths(self):
        paths = detect.parse_steam_library_vdf(self.VDF)
        self.assertIn("D:\\SteamLibrary", paths)
        self.assertTrue(any(p.endswith("Games\\Steam") for p in paths))

    def test_acf(self):
        info = detect.parse_acf('"AppState"\n{\n "appid" "1"\n "name" "Test Game"\n "installdir" "TestGame"\n}\n')
        self.assertEqual(info["name"], "Test Game")
        self.assertEqual(info["installdir"], "TestGame")

    def test_vc_classification(self):
        cases = {
            "Microsoft Visual C++ 2015-2022 Redistributable (x64)": ("2015-2022", "x64"),
            "Microsoft Visual C++ 2015-2019 Redistributable (x86)": ("2015-2022", "x86"),
            "Microsoft Visual C++ 2010 Redistributable - x86 10.0.40219": ("2010", "x86"),
            "Microsoft Visual C++ 2013 Redistributable (x64) - 12.0.30501": ("2013", "x64"),
            "Microsoft Visual C++ 2008 Redistributable - x86 9.0.30729": ("2008", "x86"),
            # Win11 常见的新命名（2022 / v14 / Additional Runtime），必须识别为 2015-2022
            "Microsoft Visual C++ 2022 X64 Additional Runtime - 14.51.36247": ("2015-2022", "x64"),
            "Microsoft Visual C++ 2022 X86 Minimum Runtime - 14.51.36247": ("2015-2022", "x86"),
            "Microsoft Visual C++ v14 Redistributable (x64) - 14.51.36247": ("2015-2022", "x64"),
        }
        for name, expected in cases.items():
            self.assertEqual(detect.classify_vc_entry(name), expected, name)
        self.assertEqual(detect.classify_vc_entry("Some Unrelated App"), (None, None))

    def test_directx_covered_split(self):
        # d3dcompiler_44..47 不在 Jun2010 修复包内，必须被标记为"非覆盖"
        self.assertIn("d3dcompiler_44.dll", catalog.DIRECTX_NOT_COVERED)
        self.assertNotIn("d3dcompiler_43.dll", catalog.DIRECTX_NOT_COVERED)
        self.assertNotIn("d3dx9_43.dll", catalog.DIRECTX_NOT_COVERED)
        for d in catalog.DIRECTX_CRITICAL:
            self.assertNotIn(d, catalog.DIRECTX_NOT_COVERED)

    def test_hosts_suspicious(self):
        text = "127.0.0.1 localhost\n::1 localhost\n127.0.0.1 example.com\n# comment\n10.0.0.1 foo.bar\n"
        suspicious = detect.hosts_suspicious_lines(text)
        self.assertEqual(len(suspicious), 2, suspicious)
        self.assertTrue(all("localhost" not in s for s in suspicious))

    def test_hosts_safe_file(self):
        text = "# empty\n127.0.0.1 localhost\n::1 localhost\n"
        self.assertEqual(detect.hosts_suspicious_lines(text), [])


class RepairPlanTests(unittest.TestCase):
    def test_aliases(self):
        self.assertEqual(repair.normalize_repair_id("vc"), "vcredist")
        self.assertEqual(repair.normalize_repair_id("DX"), "directx")
        self.assertEqual(repair.normalize_repair_id("proxy"), "proxy-reset")

    def test_unknown_raises(self):
        with self.assertRaises(repair.RepairAborted):
            repair.normalize_repair_id("does-not-exist")

    def test_plans_have_risk_and_steps(self):
        for rid, plan in repair.PLANS.items():
            self.assertTrue(plan.title, rid)
            self.assertTrue(plan.risk, rid)
            self.assertTrue(plan.steps, rid)

    def test_concrete_steps_for_vcredist(self):
        report = {"findings": [
            {"repair_id": "vcredist", "title": "VC++ 2015-2022 (x64)"},
            {"repair_id": "vcredist", "title": "VC++ 2015-2022 (x86)"},
        ]}
        steps = repair.concrete_steps("vcredist", report)
        self.assertTrue(any("x64" in s for s in steps))
        self.assertTrue(any("x86" in s for s in steps))

    def test_net_reset_requires_flag(self):
        self.assertEqual(repair.PLANS["net-reset"].extra_flag, "--i-understand-network-reset")
        self.assertTrue(repair.PLANS["net-reset"].requires_reboot)


if __name__ == "__main__":
    unittest.main()
