"""Conservative game discovery from fixture metadata, never system writes."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gamefixkit import core, game_discovery as discovery


GAME_MANIFEST = b'''<Package xmlns="http://schemas.microsoft.com/appx/2010/manifest">
<Identity Name="Test.Game"/>
<Properties><DisplayName>Test Game</DisplayName></Properties>
<Extensions><Extension Category="windows.gameExplorer"><GameExplorer GameDefinitionContainer="game.dll"/></Extension></Extensions>
</Package>'''


class DiscoveryTests(unittest.TestCase):
    def test_automatic_discovery_rejects_unc_before_access(self):
        with mock.patch.object(Path, "is_dir", side_effect=AssertionError("implicit SMB access")):
            self.assertIsNone(discovery._game("Example", "Rail", r"\\server\share\game"))

    def test_platform_paths_require_game_child(self):
        cases = {
            r"D:\Steam\steamapps\common\Example": "Steam",
            r"D:\WeGameApps\rail_apps\Example": "Rail",
            r"D:\WeGameApps\Example": "WeGame/TGP",
            r"C:\Program Files\Epic Games\Example": "Epic",
            r"D:\Ubisoft Game Launcher\games\Example": "Ubisoft",
            r"D:\Origin Games\Example": "EA/Origin",
            r"D:\EA Games\Example": "EA/Origin",
            r"D:\Steam\steamapps\common": None,
            r"C:\Program Files\Epic Games\Launcher": None,
            r"C:\Program Files\Example App": None,
            r"C:\Games\Some App": None,
        }
        for path, expected in cases.items():
            with self.subTest(path=path):
                self.assertEqual(discovery._platform_path(path), expected)

    def test_uninstall_fallback_ignores_arbitrary_apps(self):
        entries = [
            {"key": r"HKLM\Uninstall\Steam App 123", "display_name": "Steam Fixture", "install_location": r"D:\Library\Example"},
            {"key": r"HKLM\Uninstall\{MSI-ID}", "display_name": "Epic Fixture", "install_location": r"D:\Epic Games\Example"},
            {"key": r"HKLM\Uninstall\{APP-ID}", "display_name": "Normal App", "install_location": r"D:\Apps\Example"},
            {"key": r"HKLM\Uninstall\EpicGamesLauncher", "display_name": "Epic Games Launcher", "install_location": r"D:\Epic Games\Launcher"},
        ]
        with mock.patch.object(core, "enumerate_uninstall_entries", return_value=entries):
            result = discovery.scan_uninstall_games()
        self.assertEqual([game["name"] for game in result], ["Steam Fixture", "Epic Fixture"])

    def test_relative_root_and_traversal_paths_are_rejected(self):
        for location in ("relative/path", "", "C:\\", r"D:\WeGameApps\..\App", None):
            with self.subTest(location=location):
                self.assertIsNone(discovery._game("Example", "Steam", location))

    def test_registry_rail_and_tencent_are_read_only_and_conservative(self):
        def enum(root, view):
            return ["Example"] if root.endswith("Rail") else ["WeGame", "QQ", "Game"] if root.endswith("Tencent") else []
        def read(full, name, view):
            values = {
                "Example": {"InstallPath": r"D:\RailGames\Example", "DisplayName": "Rail Example"},
                "WeGame": {"InstallPath": r"C:\Program Files\WeGame"},
                "QQ": {"InstallPath": r"C:\Program Files\QQ"},
                "Game": {"InstallPath": r"D:\WeGameApps\Example", "GameName": "Tencent Example"},
            }
            return values[full.rsplit("\\", 1)[-1]].get(name)
        with mock.patch.object(core, "reg_enum_subkeys", side_effect=enum), \
             mock.patch.object(core, "reg_read", side_effect=read), \
             mock.patch.object(core, "reg_write", side_effect=AssertionError("wrote registry")):
            games = discovery.scan_registry_games()
        self.assertEqual({game["name"] for game in games}, {"Rail Example", "Tencent Example"})

    def test_only_formal_game_explorer_manifest_classifies_game(self):
        self.assertEqual(discovery.parse_game_manifest(GAME_MANIFEST), "Test Game")
        self.assertIsNone(discovery.parse_game_manifest(GAME_MANIFEST.replace(b"windows.gameExplorer", b"windows.appExtension")))
        self.assertIsNone(discovery.parse_game_manifest(b'<Package><Application Category="Games"/></Package>'))
        self.assertIsNone(discovery.parse_game_manifest(GAME_MANIFEST.replace(b"http://schemas.microsoft.com/appx/2010/manifest", b"urn:arbitrary")))
        self.assertIsNone(discovery.parse_game_manifest(b"not XML"))

    def test_resource_names_fall_back_to_identity(self):
        data = GAME_MANIFEST.replace(b">Test Game<", b">ms-resource:AppName<")
        self.assertEqual(discovery.parse_game_manifest(data), "Test.Game")

    def test_entity_expansion_and_oversized_manifest_rejected(self):
        data = '<!DOCTYPE Package [<!ENTITY a "Test Game">]>' + GAME_MANIFEST.decode()
        for encoding in ("utf-8", "utf-16"):
            self.assertIsNone(discovery.parse_game_manifest(data.encode(encoding)))
        self.assertIsNone(discovery.parse_game_manifest(b" " * (2 * 1024 * 1024 + 1)))

    def test_uwp_scans_registered_manifest_only_and_no_write(self):
        with tempfile.TemporaryDirectory(prefix="gamefixkit-discovery-") as directory:
            root = Path(directory)
            manifest = root / "AppxManifest.xml"
            manifest.write_bytes(GAME_MANIFEST)
            with mock.patch.object(core, "reg_enum_subkeys", return_value=["Package"]), \
                 mock.patch.object(core, "reg_read", side_effect=lambda path, value, view: str(root) if value == "PackageRootFolder" else None), \
                 mock.patch.object(core, "reg_write", side_effect=AssertionError("wrote registry")):
                games = discovery.scan_uwp_games()
            self.assertEqual(len(games), 1)
            self.assertEqual(games[0]["name"], "Test Game")
            self.assertTrue(games[0]["exists"])
            self.assertEqual(manifest.read_bytes(), GAME_MANIFEST)
            self.assertEqual([path.name for path in root.iterdir()], ["AppxManifest.xml"])

    def test_additional_scan_deduplicates_and_isolates_source_failure(self):
        game = {"name": "Example", "store": "Rail", "path": r"D:\Games\Example", "exists": False}
        with mock.patch.object(discovery, "scan_registry_games", return_value=[game]), \
             mock.patch.object(discovery, "scan_uninstall_games", side_effect=OSError("unavailable")), \
             mock.patch.object(discovery, "scan_uwp_games", return_value=[dict(game, store="UWP/GameExplorer")]):
            self.assertEqual(discovery.scan_additional_games(), [game])


if __name__ == "__main__":
    unittest.main()
