"""Network configuration checks and repairs use fixtures, never the live network."""

import contextlib
import io
import logging
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gamefixkit import catalog, core, detect, repair


def connection_blob(flags=15, header=0x46):
    result = struct.pack("<III", header, 123, flags)
    for value in (b"proxy.example:8080", b"<local>", b"https://example.invalid/config.pac"):
        result += struct.pack("<I", len(value)) + value
    return result + bytes(range(32))


class NetworkDetectionTests(unittest.TestCase):
    def scan(self, *, proxy=None, interfaces=None, hosts_error=None):
        interfaces = interfaces or {}
        hosts = mock.Mock()
        hosts.read_text.side_effect = hosts_error
        hosts.read_text.return_value = "127.0.0.1 localhost\n"

        def read(path, name, *args):
            return interfaces.get(path.rsplit("\\", 1)[-1], {}).get(name)

        with mock.patch.object(core, "get_system_proxy", return_value=proxy or {
            "enabled": False, "server": "", "auto_config": ""}), \
             mock.patch.object(detect, "_hosts_path", return_value=hosts), \
             mock.patch.object(core, "reg_enum_subkeys", return_value=list(interfaces)), \
             mock.patch.object(core, "reg_read", side_effect=read), \
             mock.patch.object(core, "run", side_effect=AssertionError("unexpected network command")):
            return detect.detect_network()

    def test_pac_is_reported_without_manual_proxy(self):
        findings = self.scan(proxy={"enabled": False, "server": "", "auto_config": "https://example.invalid/proxy.pac"})
        proxy = next(f for f in findings if f.code == "net-proxy")
        self.assertEqual(proxy.repair_id, "proxy-reset")
        self.assertIn("PAC=已配置", proxy.detail)

    def test_no_manual_or_pac_does_not_claim_all_proxy_modes_disabled(self):
        proxy = next(f for f in self.scan() if f.code == "net-proxy")
        self.assertIn("未检查 WinHTTP", proxy.detail)
        self.assertIsNone(proxy.repair_id)

    def test_hosts_read_failure_does_not_also_report_ok(self):
        hosts = [f for f in self.scan(hosts_error=PermissionError("denied")) if f.code == "net-hosts"]
        self.assertEqual(len(hosts), 1)
        self.assertEqual(hosts[0].status, "warn")
        self.assertIn("读取失败", hosts[0].detail)

    def test_dhcp_and_dns_are_reported_independently(self):
        findings = self.scan(interfaces={
            "static-ip": {"EnableDHCP": 0, "DhcpNameServer": "192.0.2.1"},
            "dhcp-custom-dns": {"EnableDHCP": 1, "NameServer": "192.0.2.2"},
            "unknown": {},
        })
        dns = next(f for f in findings if f.code == "net-dns")
        rows = {row["id"]: row for row in dns.evidence["interfaces"]}
        self.assertIs(rows["static-ip"]["dhcp_enabled"], False)
        self.assertEqual(rows["static-ip"]["dhcp_dns"], "192.0.2.1")
        self.assertIs(rows["dhcp-custom-dns"]["dhcp_enabled"], True)
        self.assertEqual(dns.evidence["nameservers"], ["192.0.2.2"])
        self.assertIsNone(rows["unknown"]["dhcp_enabled"])
        self.assertIn("历史/未连接接口", dns.detail)

    def test_empty_static_dns_does_not_imply_dhcp(self):
        dns = next(f for f in self.scan(interfaces={"static": {"EnableDHCP": 0}}) if f.code == "net-dns")
        self.assertIn("不能据此断言 DHCP", dns.detail)
        self.assertNotIn("全部为自动获取", dns.detail)

    def test_connection_only_pac_or_auto_detect_is_reported(self):
        for flags in (4, 8):
            with self.subTest(flags=flags):
                findings = self.scan(proxy={"enabled": False, "auto_config": "", "connections": {
                    "DefaultConnectionSettings": {"status": "valid", "flags": flags}}})
                proxy = next(f for f in findings if f.code == "net-proxy")
                self.assertEqual(proxy.repair_id, "proxy-reset")

    def test_unknown_connection_disables_repair_hint(self):
        findings = self.scan(proxy={"enabled": True, "auto_config": "", "connections": {
            "DefaultConnectionSettings": {"status": "unknown", "reason": "bad length"}}})
        proxy = next(f for f in findings if f.code == "net-proxy")
        self.assertIsNone(proxy.repair_id)
        self.assertIn("状态未知", proxy.title)


class ConnectionSettingsTests(unittest.TestCase):
    def test_supported_headers_and_embedded_pac(self):
        for header in (0x3C, 0x46):
            parsed = core.parse_connection_settings(connection_blob(15, header))
            self.assertEqual(parsed["flags"], 15)
            self.assertEqual(parsed["auto_config_url"], "https://example.invalid/config.pac")

    def test_invalid_headers_lengths_and_utf8_are_rejected(self):
        values = [b"", connection_blob(header=0x99), connection_blob()[:15],
                  struct.pack("<IIII", 0x46, 1, 15, 0xFFFFFFFF) + b"\0" * 20,
                  struct.pack("<IIII", 0x46, 1, 15, 1) + b"\xff" + b"\0" * 8]
        for value in values:
            with self.subTest(value=value), self.assertRaises(ValueError):
                core.parse_connection_settings(value)

    def test_proxy_read_reports_valid_unknown_and_absent_without_urls(self):
        rows = {"DefaultConnectionSettings": (connection_blob(), core.winreg.REG_BINARY),
                "SavedLegacySettings": (b"broken", core.winreg.REG_BINARY)}
        with mock.patch.object(core, "reg_read", return_value=None), \
             mock.patch.object(core, "reg_read_raw", side_effect=lambda path, name: rows.get(name)):
            result = core.get_system_proxy()["connections"]
            self.assertEqual(result["DefaultConnectionSettings"]["status"], "valid")
            self.assertTrue(result["DefaultConnectionSettings"]["pac_enabled"])
            self.assertTrue(result["DefaultConnectionSettings"]["auto_detect"])
            self.assertNotIn("example.invalid", repr(result))
            self.assertEqual(result["SavedLegacySettings"]["status"], "unknown")
            rows.clear()
            self.assertTrue(all(row["status"] == "absent" for row in core.get_system_proxy()["connections"].values()))


class NetworkRepairTests(unittest.TestCase):
    def test_connection_flags_only_change_and_both_paths_rollback(self):
        connections = catalog.INTERNET_SETTINGS + r"\Connections"
        for flags in (2, 4, 8, 15, 0x1F, 0x1E):
            with self.subTest(flags=flags), tempfile.TemporaryDirectory(prefix="gamefixkit-connections-") as directory, \
                 mock.patch.dict(os.environ, {"GAMEFIX_HOME": directory}), \
                 mock.patch.object(core, "get_system_proxy", return_value={}):
                values = {(catalog.INTERNET_SETTINGS, "ProxyEnable"): (1, core.winreg.REG_DWORD),
                          (catalog.INTERNET_SETTINGS, "AutoConfigURL"): ("https://explicit.invalid/pac", core.winreg.REG_SZ),
                          (connections, "DefaultConnectionSettings"): (connection_blob(flags), core.winreg.REG_BINARY),
                          (connections, "SavedLegacySettings"): (connection_blob(flags), core.winreg.REG_BINARY)}
                before = dict(values)
                executor = repair.Executor(assume_yes=True, logger=logging.getLogger("network-fixture"))

                def write(path, name, value, typ, *args, **kwargs):
                    self.assertEqual(len(executor.store.list()), 2, "both paths must be backed up before any registry write")
                    values[path, name] = (value, typ)

                try:
                    with mock.patch.object(core, "reg_read_raw", side_effect=lambda path, name, *args: values.get((path, name))), \
                         mock.patch.object(core, "reg_write", side_effect=write), \
                         mock.patch.object(core, "reg_delete_value", side_effect=lambda path, name, *args, **kwargs: values.pop((path, name), None)), \
                         contextlib.redirect_stdout(io.StringIO()):
                        result = executor.repair("proxy-reset", {"findings": []})
                        self.assertEqual(len(result.operation_ids), 2)
                        for name in ("DefaultConnectionSettings", "SavedLegacySettings"):
                            original = before[connections, name][0]
                            updated = values[connections, name][0]
                            self.assertEqual(updated[:8], original[:8])
                            self.assertEqual(updated[12:], original[12:])
                            self.assertEqual(int.from_bytes(updated[8:12], "little"), (flags & ~14) | 1)
                        for op_id in reversed(result.operation_ids):
                            self.assertEqual(repair.rollback(op_id=op_id, logger=logging.getLogger("network-fixture")), 0)
                        self.assertEqual(values, before)
                finally:
                    executor.store.close()

    def test_malformed_connection_aborts_before_records_or_writes(self):
        for malformed in ((b"bad", core.winreg.REG_BINARY), ("not-binary", core.winreg.REG_SZ)):
            for dry_run in (False, True):
                with self.subTest(malformed=malformed, dry_run=dry_run), \
                     tempfile.TemporaryDirectory(prefix="gamefixkit-malformed-") as directory, \
                     mock.patch.dict(os.environ, {"GAMEFIX_HOME": directory}), \
                     mock.patch.object(core, "get_system_proxy", return_value={}), \
                     mock.patch.object(core, "reg_read_raw", side_effect=lambda path, name, *args: malformed if name == "SavedLegacySettings" else None), \
                     mock.patch.object(core, "reg_write", side_effect=AssertionError("malformed settings modified")):
                    executor = repair.Executor(dry_run=dry_run, assume_yes=True, logger=logging.getLogger("network-fixture"))
                    try:
                        with mock.patch.object(executor, "_record", side_effect=AssertionError("malformed settings recorded")), \
                             self.assertRaises(repair.RepairAborted):
                            executor.repair("proxy-reset", {"findings": []})
                        if executor.store is not None:
                            self.assertEqual(executor.store.list(), [])
                    finally:
                        if executor.store is not None:
                            executor.store.close()

    def test_connection_dry_run_creates_nothing(self):
        with tempfile.TemporaryDirectory(prefix="gamefixkit-connections-") as directory:
            home = Path(directory) / "home"
            with mock.patch.dict(os.environ, {"GAMEFIX_HOME": str(home)}), \
                 mock.patch.object(core, "get_system_proxy", return_value={}), \
                 mock.patch.object(core, "reg_read_raw", side_effect=lambda path, name, *args: (connection_blob(), core.winreg.REG_BINARY) if name == "DefaultConnectionSettings" else None), \
                 mock.patch.object(core.winreg, "CreateKeyEx", side_effect=AssertionError("dry-run wrote registry")):
                result = repair.Executor(dry_run=True).repair("proxy-reset", {"findings": []})
                self.assertTrue(result.ok)
                self.assertFalse(home.exists())

    def test_offline_missing_or_directory_never_falls_back(self):
        with tempfile.TemporaryDirectory(prefix="gamefixkit-offline-") as directory:
            root = Path(directory)
            offline = root / "offline"
            offline.mkdir()
            (offline / "directory.exe").mkdir()
            home = root / "home"
            (home / "cache").mkdir(parents=True)
            (home / "cache/missing.exe").write_bytes(b"cached-but-not-offline")
            for dry_run in (False, True):
                with self.subTest(dry_run=dry_run), \
                     mock.patch.dict(os.environ, {"GAMEFIX_HOME": str(home)}), \
                     mock.patch.object(core, "get_system_proxy", return_value={}), \
                     mock.patch.object(core, "download", side_effect=AssertionError("offline download")), \
                     mock.patch.object(core, "app_paths", side_effect=AssertionError("offline cache fallback")):
                    executor = repair.Executor(dry_run=dry_run, offline_dir=str(offline),
                                               logger=logging.getLogger("network-fixture"))
                    try:
                        for name in ("missing.exe", "directory.exe"):
                            with self.assertRaisesRegex(core.DownloadError, "不联网、不使用缓存"):
                                executor._resolve_installer(catalog.VC_REDIST_URLS["x64"], name)
                    finally:
                        if executor.store is not None:
                            executor.store.close()

    def test_disabled_manual_proxy_is_not_reused_for_installer_download(self):
        with mock.patch.object(core, "get_system_proxy", return_value={"enabled": False, "server": "stale:8080"}):
            self.assertIsNone(repair.Executor(dry_run=True).proxy)
            self.assertEqual(repair.Executor(dry_run=True, proxy="http://explicit:8080").proxy, "http://explicit:8080")

    def test_proxy_and_pac_reset_are_recorded_before_writes_and_rollback(self):
        for pac in (None, "https://example.invalid/proxy.pac"):
            with self.subTest(pac=pac), tempfile.TemporaryDirectory(prefix="gamefixkit-proxy-") as directory, \
                 mock.patch.dict(os.environ, {"GAMEFIX_HOME": directory}), \
                 mock.patch.object(core, "get_system_proxy", return_value={}):
                values = {"ProxyEnable": (1, core.winreg.REG_DWORD),
                          "ProxyServer": ("localhost:8080", core.winreg.REG_SZ)}
                if pac is not None:
                    values["AutoConfigURL"] = (pac, core.winreg.REG_SZ)
                before = dict(values)
                executor = repair.Executor(assume_yes=True, logger=logging.getLogger("network-fixture"))

                def write(path, name, value, typ, *args, **kwargs):
                    self.assertEqual(path, catalog.INTERNET_SETTINGS)
                    self.assertTrue(executor.store.list(), "mutation must follow backup")
                    values[name] = (value, typ)

                def delete(path, name, *args, **kwargs):
                    values.pop(name, None)

                try:
                    with mock.patch.object(core, "reg_read_raw", side_effect=lambda path, name, *args: values.get(name)), \
                         mock.patch.object(core, "reg_write", side_effect=write), \
                         mock.patch.object(core, "reg_delete_value", side_effect=delete), \
                         contextlib.redirect_stdout(io.StringIO()):
                        result = executor.repair("proxy-reset", {"findings": []})
                        self.assertTrue(result.ok)
                        self.assertEqual(values["ProxyEnable"][0], 0)
                        self.assertEqual(values["AutoConfigURL"][0], "")
                        op_id = result.operation_ids[0]
                        saved = executor.store.get(op_id)
                        self.assertEqual(saved["after"], {"ProxyEnable": 0, "AutoConfigURL": ""})
                        self.assertEqual(repair.rollback(op_id=op_id, logger=logging.getLogger("network-fixture")), 0)
                        self.assertEqual(values, before)
                        self.assertEqual(executor.store.get(op_id)["status"], "rolled_back")
                finally:
                    executor.store.close()


if __name__ == "__main__":
    unittest.main()
