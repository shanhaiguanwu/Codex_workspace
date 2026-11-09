"""No real network writes: exercise source, ordered servers and exact storage rollback."""

import copy
import json
import unittest
from unittest import mock

from gamefixkit import core, dns


GUID = "bb56fa94-3887-4320-a60c-c8732c09ef24"


def state():
    return {"version": 1, "guid": GUID, "index": 12, "mac": "02-11-22-33-44-55", "alias": "本地接口",
            "dhcp": True, "nrpt": 0, "ipv4": ["9.9.9.9", "1.1.1.1"], "ipv6": ["fe80::1"],
            "registration": {"register": True, "suffixRegister": False, "suffix": ""},
            "ip": [{"IPAddress": "192.0.2.4", "PrefixLength": 24}],
            "nameserver": {"value": "9.9.9.9 1.1.1.1", "type": core.winreg.REG_SZ},
            "dhcp_dns": {"value": "192.0.2.1", "type": core.winreg.REG_SZ}}


class DnsTests(unittest.TestCase):
    def test_snapshot_is_json_serializable_and_preserves_exact_order_and_storage(self):
        before = state()
        with mock.patch.object(dns, "_query", return_value=before) as query:
            saved = dns.snapshot(interface="{" + GUID.upper() + "}")
        self.assertEqual(query.call_count, 2)
        self.assertEqual(json.loads(json.dumps(saved))["nameserver"], before["nameserver"])
        self.assertIn("IPv4", saved["summary"])

    def test_snapshot_rejects_changed_or_inconsistent_state(self):
        for changed in (True, False):
            before, after = state(), state()
            after["ipv4"].reverse()
            with self.subTest(changed=changed), mock.patch.object(dns, "_query", side_effect=[before if changed else after, after]):
                with self.assertRaises((RuntimeError, ValueError)):
                    dns.snapshot(interface=GUID)

    def test_apply_and_restore_static_source_order_and_exact_representation(self):
        before = state()
        current = copy.deepcopy(before)
        calls = []

        def query(guid):
            self.assertEqual(guid, GUID)
            return copy.deepcopy(current)

        def change(saved, servers, logger=None):
            calls.append(list(servers))
            current["nameserver"] = {"value": ",".join(servers), "type": core.winreg.REG_SZ}
            current["ipv4"] = list(servers) or ["192.0.2.1"]

        def exact(saved):
            current["nameserver"] = copy.deepcopy(saved["nameserver"])

        with mock.patch.object(dns, "_query", side_effect=query), mock.patch.object(dns, "_set", side_effect=change), \
             mock.patch.object(dns, "_restore_value", side_effect=exact):
            dns.apply(before)
            self.assertEqual(current["ipv4"], ["192.0.2.1"])
            dns.restore(before)
        self.assertEqual(current, before)
        self.assertEqual(calls, [[], ["9.9.9.9", "1.1.1.1"]])

    def test_automatic_source_is_not_saved_as_static_dhcp_lease(self):
        for raw in (None, {"value": "", "type": core.winreg.REG_SZ}):
            before = state()
            before["nameserver"] = raw
            before["ipv4"] = ["192.0.2.1"]
            with self.subTest(raw=raw), mock.patch.object(dns, "_query", return_value=before), \
                 mock.patch.object(dns, "_set", side_effect=AssertionError("automatic source was changed")):
                dns.apply(before)
                dns.restore(before)

    def test_identity_changes_and_external_static_changes_cannot_be_overwritten(self):
        for key, value in [("index", 14), ("mac", "02-99-22-33-44-55"), ("ipv6", ["fe80::2"]),
                           ("nameserver", {"value": "8.8.8.8", "type": core.winreg.REG_SZ})]:
            before, current = state(), state()
            current[key] = value
            with self.subTest(key=key), mock.patch.object(dns, "_query", return_value=current), \
                 mock.patch.object(dns, "_set", side_effect=AssertionError("external config overwritten")):
                with self.assertRaises(RuntimeError):
                    dns.apply(before)
                with self.assertRaises(RuntimeError):
                    dns.restore(before)

    def test_partial_apply_or_restore_failure_can_restore_original_again(self):
        before, current = state(), state()
        current["nameserver"] = {"value": "", "type": core.winreg.REG_SZ}
        current["ipv4"] = ["192.0.2.1"]

        def change(saved, servers, logger=None):
            current["ipv4"] = list(servers)
            current["nameserver"] = {"value": ",".join(servers), "type": core.winreg.REG_SZ}

        with mock.patch.object(dns, "_query", side_effect=lambda guid: copy.deepcopy(current)), \
             mock.patch.object(dns, "_set", side_effect=change), \
             mock.patch.object(dns, "_restore_value", side_effect=PermissionError("temporary denial")):
            with self.assertRaises(PermissionError):
                dns.restore(before)
        self.assertNotEqual(current["nameserver"], before["nameserver"])
        with mock.patch.object(dns, "_query", side_effect=lambda guid: copy.deepcopy(current)), \
             mock.patch.object(dns, "_set", side_effect=change), \
             mock.patch.object(dns, "_restore_value", side_effect=lambda saved: current.update(nameserver=copy.deepcopy(saved["nameserver"]))):
            dns.restore(before)
        self.assertEqual(current, before)

    def test_apply_failure_or_side_effect_is_not_success(self):
        for mode in ("nochange", "v6change", "providererror"):
            before, after = state(), state()
            if mode == "v6change":
                after["nameserver"] = None
                after["ipv4"] = ["192.0.2.1"]
                after["ipv6"] = ["fe80::2"]
            with self.subTest(mode=mode), mock.patch.object(dns, "_query", side_effect=[before, after]), \
                 mock.patch.object(dns, "_set", side_effect=RuntimeError("provider failed") if mode == "providererror" else None):
                with self.assertRaises(RuntimeError):
                    dns.apply(before)

    def test_dry_run_never_reads_or_executes_system_requests(self):
        with mock.patch.object(core, "run", side_effect=AssertionError("dry-run executed")), \
             mock.patch.object(dns, "_query", side_effect=AssertionError("dry-run queried")), \
             mock.patch.object(core.winreg, "OpenKey", side_effect=AssertionError("dry-run registry")):
            dns.apply({}, dry_run=True)
            dns.restore({}, dry_run=True)

    def test_invalid_backup_cannot_inject_powershell(self):
        for key, value in [("guid", "';Write-Host injected; '"), ("index", "12;Write-Host injected"),
                           ("mac", "';Write-Host injected; '"), ("nameserver", {"value": "8.8.8.8; Write-Host injected", "type": 1})]:
            saved = state()
            saved[key] = value
            with self.subTest(key=key), mock.patch.object(dns, "_query", side_effect=AssertionError("unvalidated request")):
                with self.assertRaises((ValueError, TypeError)):
                    dns.restore(saved)

    def test_system_command_is_explicitly_one_ipv4_cim_instance(self):
        before = state()
        with mock.patch.object(dns, "_run", return_value="") as run:
            dns._set(before, [])
            script = run.call_args.args[0]
        self.assertIn("-AddressFamily IPv4", script)
        self.assertIn("Set-DnsClientServerAddress -InputObject $d[0] -ResetServerAddresses", script)
        self.assertNotIn("-Validate", script)

    def test_strict_registry_reader_does_not_hide_permission_failures(self):
        with mock.patch.object(core.winreg, "OpenKey", side_effect=PermissionError("denied")):
            with self.assertRaises(PermissionError):
                dns._value("key", "NameServer", missing_key=True)
        with mock.patch.object(core.winreg, "OpenKey", side_effect=FileNotFoundError):
            self.assertIsNone(dns._value("policy", "NameServer", missing_key=True))
            with self.assertRaises(FileNotFoundError):
                dns._value("interface", "NameServer")

    def test_query_rejects_static_ip_and_policy_or_unknown_source(self):
        baseline = state()
        raw = {key: value for key, value in baseline.items() if key not in ("version", "nameserver", "dhcp_dns")}
        for key, value in [("dhcp", False), ("nrpt", 1)]:
            current = {**raw, key: value}
            with self.subTest(key=key), mock.patch.object(dns, "_run", return_value=json.dumps(current)), \
                 mock.patch.object(dns, "_value", side_effect=AssertionError("unsupported source continued")):
                with self.assertRaises(ValueError):
                    dns._query(GUID)
