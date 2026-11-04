"""Synthetic PE files exercise read-only game checks without executing them."""

import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gamefixkit import game_checks


def pe_fixture(*, x64=False, dll=b"VCRUNTIME140.dll"):
    data = bytearray(0x600)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x80)
    data[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<HH", data, 0x84, 0x8664 if x64 else 0x14C, 1)
    opt_size = 240 if x64 else 224
    struct.pack_into("<H", data, 0x94, opt_size)
    opt = 0x98
    struct.pack_into("<H", data, opt, 0x20B if x64 else 0x10B)
    struct.pack_into("<I", data, opt + 60, 0x200)
    directories = 112 if x64 else 96
    struct.pack_into("<I", data, opt + directories - 4, 16)
    struct.pack_into("<II", data, opt + directories + 8, 0x1000, 40)
    struct.pack_into("<IIII", data, opt + opt_size + 8, 0x400, 0x1000, 0x400, 0x200)
    struct.pack_into("<IIIII", data, 0x200, 0x1100, 0, 0, 0x1080, 0x1120)
    data[0x280:0x280 + len(dll) + 1] = dll + b"\0"
    return data


class PeChecksTests(unittest.TestCase):
    def test_x86_x64_imports(self):
        for x64 in (False, True):
            with self.subTest(x64=x64):
                result = game_checks.parse_pe(pe_fixture(x64=x64))
                self.assertEqual(result["architecture"], "x64" if x64 else "x86")
                self.assertEqual(result["imports"], ["VCRUNTIME140.dll"])
                self.assertFalse(result["delay_imports_present"])

    def test_bad_signatures_and_truncated_headers(self):
        for data in (b"", b"MZ", b"MZ" + b"\0" * 100, pe_fixture()[:250]):
            with self.subTest(length=len(data)), self.assertRaises(ValueError):
                game_checks.parse_pe(data)

    def test_virtual_tail_not_backed_by_file_is_rejected(self):
        data = pe_fixture()
        struct.pack_into("<I", data, 0x98 + 224 + 8, 0x1000)
        struct.pack_into("<I", data, 0x20C, 0x1700)
        with self.assertRaisesRegex(ValueError, "RVA"):
            game_checks.parse_pe(data)

    def test_directory_bounds_and_descriptor_termination(self):
        for offset, value in ((0x98 + 92, 200), (0x98 + 108, 20), (0x98 + 108, 100000)):
            data = pe_fixture()
            struct.pack_into("<I", data, offset, value)
            with self.subTest(offset=offset, value=value), self.assertRaises(ValueError):
                game_checks.parse_pe(data)

    def test_import_name_cannot_escape_game_directory(self):
        for dll in (b"..\\evil.dll", b"C:evil.dll", b"../evil.dll", b"\xff.dll", b""):
            with self.subTest(dll=dll), self.assertRaises(ValueError):
                game_checks.parse_pe(pe_fixture(dll=dll))

    def test_unterminated_import_name(self):
        data = pe_fixture(dll=b"A" * 260)
        with self.assertRaisesRegex(ValueError, "未终止"):
            game_checks.parse_pe(data)

    def test_delay_imports_remain_explicitly_unparsed(self):
        data = pe_fixture()
        struct.pack_into("<II", data, 0x98 + 96 + 13 * 8, 0x1200, 32)
        result = game_checks.parse_pe(data)
        self.assertTrue(result["delay_imports_present"])
        self.assertIn("未解析延迟导入", result["coverage"])

    def test_runtime_hints_are_not_installation_claims(self):
        self.assertEqual(game_checks.runtime_hints(["kernel32.dll"]), [])
        result = game_checks.runtime_hints(["msvcr120.dll", "VCRUNTIME140.dll", "d3dx9_43.dll", "mscoree.dll", "OpenAL32.dll"])
        self.assertEqual(len(result), 5)
        self.assertTrue(any("v14 不能替代" in item for item in result))


class GameChecksTests(unittest.TestCase):
    def test_local_native_dll_architecture_mismatch_is_only_a_clue(self):
        with tempfile.TemporaryDirectory(prefix="gamefixkit-game-") as directory:
            root = Path(directory)
            (root / "game.exe").write_bytes(pe_fixture())
            (root / "VCRUNTIME140.dll").write_bytes(pe_fixture(x64=True))
            with mock.patch("subprocess.run", side_effect=AssertionError("executed game or DLL")):
                result = game_checks.inspect_game(root)
            check = result["executables"][0]["local_dll_checks"][0]
            self.assertEqual(check["status"], "potential-mismatch")
            self.assertEqual(check["architecture"], "x64")
            self.assertIn("未观察实际加载", check["detail"])
            self.assertEqual(result["status"], "warn")
            self.assertEqual(result["coverage"]["local_dlls_examined"], 1)

    def test_malformed_local_dll_is_evidence_and_cached(self):
        with tempfile.TemporaryDirectory(prefix="gamefixkit-game-") as directory:
            root = Path(directory)
            for name in ("first.exe", "second.exe"):
                (root / name).write_bytes(pe_fixture())
            dll = root / "VCRUNTIME140.dll"
            dll.write_bytes(b"not a PE")
            with mock.patch.object(game_checks, "inspect_pe_file", wraps=game_checks.inspect_pe_file) as inspect:
                result = game_checks.inspect_game(root)
            self.assertEqual(sum(call.args[0] == dll for call in inspect.call_args_list), 1)
            self.assertEqual(result["coverage"]["local_dlls_examined"], 1)
            for item in result["executables"]:
                self.assertEqual(item["local_dll_checks"][0]["status"], "unreadable-pe")
                self.assertIn("error", item["local_dll_checks"][0])

    def test_managed_pe_architecture_remains_uncertain(self):
        for managed_exe in (False, True):
            with self.subTest(managed_exe=managed_exe), tempfile.TemporaryDirectory(prefix="gamefixkit-game-") as directory:
                root = Path(directory)
                exe = pe_fixture()
                dll = pe_fixture(x64=True)
                if managed_exe:
                    struct.pack_into("<II", exe, 0x98 + 96 + 14 * 8, 0x1200, 72)
                else:
                    struct.pack_into("<II", dll, 0x98 + 112 + 14 * 8, 0x1200, 72)
                (root / "game.exe").write_bytes(exe)
                (root / "VCRUNTIME140.dll").write_bytes(dll)
                result = game_checks.inspect_game(root)
                self.assertEqual(result["executables"][0]["local_dll_checks"][0]["status"], "uncertain")
                self.assertEqual(result["status"], "info")

    def test_local_dll_links_are_not_opened(self):
        with tempfile.TemporaryDirectory(prefix="gamefixkit-game-") as directory:
            root = Path(directory)
            (root / "game.exe").write_bytes(pe_fixture())
            (root / "VCRUNTIME140.dll").write_bytes(pe_fixture(x64=True))
            with mock.patch.object(Path, "is_symlink", lambda path: path.name == "VCRUNTIME140.dll"), \
                 mock.patch.object(game_checks, "inspect_pe_file", wraps=game_checks.inspect_pe_file) as inspect:
                result = game_checks.inspect_game(root)
            self.assertEqual(inspect.call_count, 1)
            self.assertEqual(result["executables"][0]["local_dll_checks"][0]["status"], "skipped-link")
            self.assertEqual(result["coverage"]["local_dlls_examined"], 0)
            self.assertFalse(result["coverage"]["complete"])

    def test_local_dll_inspection_budget_is_global(self):
        with tempfile.TemporaryDirectory(prefix="gamefixkit-game-") as directory:
            root = Path(directory)
            (root / "game.exe").write_bytes(b"fixture")
            names = [f"library{index:02}.dll" for index in range(65)]
            for name in names:
                (root / name).write_bytes(b"fixture")
            def inspect(path):
                return {"architecture": "x86", "machine": "0x014c", "managed_header_present": False,
                        "imports": names if path.suffix == ".exe" else []}
            with mock.patch.object(game_checks, "inspect_pe_file", side_effect=inspect) as inspect_mock:
                result = game_checks.inspect_game(root)
            self.assertEqual(inspect_mock.call_count, 65)
            self.assertEqual(result["coverage"]["local_dlls_examined"], 64)
            self.assertTrue(result["coverage"]["local_dll_limit_reached"])
            self.assertFalse(result["coverage"]["complete"])
            self.assertEqual(result["executables"][0]["local_dll_checks"][-1]["status"], "skipped-budget")

    def test_missing_directory_has_platform_guidance_and_no_writes(self):
        with tempfile.TemporaryDirectory(prefix="gamefixkit-game-") as directory:
            root = Path(directory)
            result = game_checks.inspect_game(root / "missing", store="Steam", name="Example")
            self.assertEqual(result["status"], "warn")
            self.assertIn("验证游戏文件", result["guidance"])
            self.assertEqual(list(root.iterdir()), [])

    def test_game_directory_is_read_only_and_missing_local_dll_not_fault(self):
        with tempfile.TemporaryDirectory(prefix="gamefixkit-game-") as directory:
            root = Path(directory)
            with mock.patch.dict(os.environ, {"GAMEFIX_HOME": str(root)}):
                exe = root / "game.exe"
                exe.write_bytes(pe_fixture(x64=True))
                before = exe.read_bytes()
                with mock.patch("subprocess.run", side_effect=AssertionError("executed game")):
                    result = game_checks.inspect_game(root, store="Epic")
                self.assertEqual(result["status"], "info")
                self.assertIn("Epic", result["guidance"])
                self.assertEqual(result["executables"][0]["architecture"], "x64")
                self.assertEqual(result["executables"][0]["imports_in_exe_directory"], [])
                self.assertIn("不代表缺失", result["limitations"][1])
                self.assertEqual(exe.read_bytes(), before)
                self.assertEqual([p.name for p in root.iterdir()], ["game.exe"])

    def test_invalid_executable_does_not_abort_other_files(self):
        with tempfile.TemporaryDirectory(prefix="gamefixkit-game-") as directory:
            root = Path(directory)
            (root / "bad.exe").write_bytes(b"not a PE")
            (root / "good.exe").write_bytes(pe_fixture())
            result = game_checks.inspect_game(root)
            self.assertIn("error", result["executables"][0])
            self.assertEqual(result["executables"][1]["architecture"], "x86")

    def test_deep_scan_reports_partial_coverage(self):
        with tempfile.TemporaryDirectory(prefix="gamefixkit-game-") as directory:
            root = Path(directory)
            deep = root / "a/b/c/d"
            deep.mkdir(parents=True)
            (deep / "game.exe").write_bytes(pe_fixture())
            result = game_checks.inspect_game(root)
            self.assertFalse(result["coverage"]["complete"])
            self.assertEqual(result["executables"], [])
            self.assertIn("不能据此断言损坏", result["detail"])

    def test_huge_directory_iterator_stops_at_global_entry_budget(self):
        class HugeDirectory:
            yielded = 0

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def __next__(self):
                if self.yielded >= 4096:
                    raise AssertionError("read beyond global entry budget")
                self.yielded += 1
                entry = mock.Mock()
                entry.name = f"entry-{self.yielded:05}.txt"
                entry.path = str(root / entry.name)
                entry.is_symlink.return_value = False
                entry.is_dir.return_value = False
                return entry

        with tempfile.TemporaryDirectory(prefix="gamefixkit-game-") as directory:
            root = Path(directory)
            entries = HugeDirectory()
            with mock.patch.object(game_checks.os, "scandir", return_value=entries), \
                 mock.patch.object(Path, "is_junction", return_value=False):
                result = game_checks.inspect_game(root)
            self.assertEqual(entries.yielded, 4096)
            self.assertEqual(result["coverage"]["entries_examined"], 4096)
            self.assertFalse(result["coverage"]["complete"])


if __name__ == "__main__":
    unittest.main()
