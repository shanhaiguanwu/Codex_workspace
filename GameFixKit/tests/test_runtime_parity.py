"""Runtime inventory regressions: architecture, optional dependencies and service semantics."""

import os
import unittest
from pathlib import Path
from unittest import mock

from gamefixkit import catalog, core, detect, repair


class RuntimeParityTests(unittest.TestCase):
    def test_system_directories_bypass_wow64_only_for_32_bit_process(self):
        environment = {"SystemRoot": r"C:\Windows", "PROCESSOR_ARCHITECTURE": "x86",
                       "PROCESSOR_ARCHITEW6432": "AMD64"}
        with mock.patch.dict(os.environ, environment, clear=True):
            with mock.patch.object(detect.struct, "calcsize", return_value=4):
                directories = detect._system_dll_dirs()
                self.assertEqual(directories["x64"], Path(r"C:\Windows\Sysnative"))
                self.assertEqual(directories["x86"], Path(r"C:\Windows\SysWOW64"))
            with mock.patch.object(detect.struct, "calcsize", return_value=8):
                self.assertEqual(detect._system_dll_dirs()["x64"], Path(r"C:\Windows\System32"))

    def test_32_bit_windows_does_not_require_x64_files(self):
        with mock.patch.dict(os.environ, {"SystemRoot": r"C:\Windows", "PROCESSOR_ARCHITECTURE": "x86"}, clear=True):
            self.assertEqual(detect._system_dll_dirs(), {"x86": Path(r"C:\Windows\System32")})

    def test_arm64_system_directory_is_not_called_x64(self):
        with mock.patch.dict(os.environ, {"PROCESSOR_ARCHITECTURE": "ARM64"}, clear=True), \
             mock.patch.object(detect.struct, "calcsize", return_value=8):
            self.assertEqual(set(detect._system_dll_dirs()), {"arm64", "x86"})

    def test_one_architecture_cannot_hide_other_architecture_missing_dll(self):
        directories = {"x64": Path("native"), "x86": Path("wow")}
        with mock.patch.object(detect, "_system_dll_dirs", return_value=directories), \
             mock.patch.object(Path, "is_file", autospec=True, side_effect=lambda p: p.parts[0] == "native"):
            self.assertTrue(detect._dll_present("d3dx9_43.dll", "x64"))
            self.assertFalse(detect._dll_present("d3dx9_43.dll", "x86"))
            self.assertFalse(detect._dll_present("d3dx9_43.dll"))

    def test_directx_missing_architecture_remains_repairable(self):
        with mock.patch.object(detect, "_system_dll_dirs", return_value={"x64": Path("native"), "x86": Path("wow")}), \
             mock.patch.object(detect, "_dll_present", side_effect=lambda name, arch: (name, arch) != ("d3dx9_43.dll", "x86")):
            findings = detect.detect_directx()
        native = next(f for f in findings if f.code == "directx-legacy-x64")
        missing = next(f for f in findings if f.code == "directx-legacy-x86")
        self.assertEqual(native.status, "ok")
        self.assertEqual(missing.repair_id, "directx")
        self.assertEqual(missing.evidence["missing"], ["d3dx9_43.dll"])
        self.assertEqual(repair._directx_repairable_missing({"findings": [f.to_dict() for f in findings]}), ["d3dx9_43.dll"])

    def test_windows_directx_components_never_offer_jun2010(self):
        excluded = {"d3dcompiler_44.dll", "d3dcompiler_47.dll", "xinput1_4.dll",
                    "xaudio2_8.dll", "xaudio2_9.dll", "d3d12.dll", "dxgi.dll"}
        self.assertTrue(excluded <= catalog.DIRECTX_NOT_COVERED)
        with mock.patch.object(detect, "_system_dll_dirs", return_value={"x64": Path("native")}), \
             mock.patch.object(detect, "_dll_present", side_effect=lambda name, arch: name not in excluded):
            findings = detect.detect_directx()
        self.assertFalse(any(f.repair_id == "directx" for f in findings))
        self.assertEqual(set(next(f for f in findings if "uncovered" in f.code).evidence["missing"]), excluded)

    def test_general_dotnet_and_aspnet_do_not_satisfy_desktop(self):
        entries = [{"display_name": name, "display_version": "8.0.20"} for name in
                   ["Microsoft .NET Runtime - 8.0.20 (x64)", "Microsoft ASP.NET Core Shared Framework 8.0.20 (x86)"]]
        with mock.patch.object(core, "enumerate_uninstall_entries", return_value=entries), \
             mock.patch.object(core, "reg_read", return_value=None):
            finding = detect.detect_dotnet()[0]
        self.assertEqual(finding.code, "dotnet")
        self.assertNotEqual(finding.status, "ok")
        self.assertEqual(finding.evidence["items"], [])
        self.assertEqual({r["kind"] for r in finding.evidence["runtimes"]}, {"runtime", "aspnet"})

    def test_desktop_runtime_retains_version_and_architecture(self):
        entries = [{"display_name": "Microsoft Windows Desktop Runtime - 8.0.20 (x86)", "display_version": "80.12.12345"}]
        with mock.patch.object(core, "enumerate_uninstall_entries", return_value=entries), \
             mock.patch.object(core, "reg_read", side_effect=lambda key, name: 1 if name == "Install" else 533320):
            findings = detect.detect_dotnet()
        self.assertEqual(findings[0].status, "ok")
        runtime = findings[0].evidence["runtimes"][0]
        self.assertEqual((runtime["version"], runtime["arch"]), ("8.0.20", "x86"))
        self.assertTrue(all(f.evidence["installed"] for f in findings[1:]))

    def test_legacy_vcredist_inventory_is_per_architecture_and_not_a_fault(self):
        entries = [{"display_name": "Microsoft Visual C++ 2013 Redistributable (x86)"}]
        with mock.patch.object(core, "enumerate_uninstall_entries", return_value=entries), \
             mock.patch.object(detect, "_system_dll_dirs", return_value={"x64": Path("native"), "x86": Path("wow")}):
            findings = {f.code: f for f in detect.detect_vcredist()}
        self.assertTrue(findings["vcredist-2013-x86"].evidence["installed"])
        self.assertFalse(findings["vcredist-2013-x64"].evidence["installed"])
        self.assertEqual(findings["vcredist-2013-x64"].status, "info")
        self.assertIsNone(findings["vcredist-2013-x64"].repair_id)
        for name in ("Microsoft Visual C++ 2015 Redistributable (x64)", "Microsoft Visual C++ 2019 Redistributable (x64)"):
            self.assertEqual(detect.classify_vc_entry(name), ("2015-2022", "x64"))

    def test_optional_runtime_absence_is_info_and_does_not_offer_installer(self):
        entries = [{"display_name": "Microsoft XNA Framework Redistributable 4.0 Refresh", "display_version": "4.0", "view": "32"},
                   {"display_name": "NVIDIA PhysX System Software 9.23", "display_version": "9.23", "view": "64"}]
        with mock.patch.object(core, "enumerate_uninstall_entries", return_value=entries), \
             mock.patch.object(detect, "_system_dll_dirs", return_value={"x86": Path("wow")}), \
             mock.patch.object(detect, "_dll_present", return_value=False):
            findings = {f.code: f for f in detect.detect_optional_runtimes()}
        self.assertTrue(findings["runtime-xna40"].evidence["installed"])
        self.assertTrue(findings["runtime-physx"].evidence["installed"])
        self.assertFalse(findings["runtime-gfwl"].evidence["installed"])
        self.assertTrue(all(f.status == "info" and f.repair_id is None for f in findings.values()))

    def test_manual_stopped_service_is_not_repair_candidate(self):
        with mock.patch.object(core, "service_info", return_value={"start_name": "manual", "state": "STOPPED"}):
            findings = detect.detect_services()
        self.assertTrue(all(f.status == "info" and f.repair_id is None for f in findings))
        names = {service["name"] for service in catalog.CORE_SERVICES}
        self.assertNotIn("Spooler", names)
        self.assertTrue({"Netman", "iphlpsvc", "RasMan", "netprofm"} <= names)

    def test_disabled_or_stopped_auto_service_can_be_repaired(self):
        for start in ("disabled", "auto"):
            with self.subTest(start=start), mock.patch.object(core, "service_info", return_value={"start_name": start, "state": "STOPPED"}):
                self.assertTrue(all(f.repair_id == "services" for f in detect.detect_services()))


if __name__ == "__main__":
    unittest.main()
