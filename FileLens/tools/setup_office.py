"""Prepare the unmodified AGPL community converter; downloads are build-time only."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent.parent
PACKAGES = {
    "DesktopEditors-10.0.0-x64.exe": ("https://github.com/ONLYOFFICE/DesktopEditors/releases/download/v10.0.0/DesktopEditors_x64.exe", "e9f6df29bb09770cfc14c9ebb9bce881ff7ad9705d76b3faf038831fe248e46b"),
    "DocumentServer-Community-10.0.0.exe": ("https://github.com/ONLYOFFICE/DocumentServer/releases/download/v10.0.0/onlyoffice-documentserver.exe", "5106656fe128828f17d636bd784c2a24ae1be5d95563635df7fcce1e531d1cc5"),
    "innounp-current.zip": ("https://raw.githubusercontent.com/jrathlev/InnoUnpacker-Windows-GUI/refs/heads/master/innounp-2/bin/innounp-2.zip", "10fce27b6344b7674d5625cc34afca1c88c12183d957c6d93e401097fa2556cd")}


def verified(cache, name):
    url, expected = PACKAGES[name]
    path = cache / name
    if not path.is_file():
        pending = path.with_suffix(".download")
        urllib.request.urlretrieve(url, pending)
        pending.replace(path)
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError("SHA-256 mismatch: " + name)
    return path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, default=ROOT/".deps/office")
    parser.add_argument("--vc-redist", type=Path, help="Visual Studio 2022 VC/Redist/MSVC/<version>/x64/Microsoft.VC143.CRT")
    parser.add_argument("--font-source", type=Path, default=ROOT/"runtime/libreoffice/Fonts")
    args = parser.parse_args()
    target = ROOT/"runtime/office"
    if (target/"SOURCES.txt").is_file() and (target/"converter/allfontsgen.exe").is_file():
        print("Community Office runtime already ready")
        return
    if not args.vc_redist or not (args.vc_redist/"msvcp140.dll").is_file():
        parser.error("--vc-redist must identify a licensed VC143 CRT redistributable directory")
    if not args.font_source.is_dir():
        parser.error("--font-source must identify the compatibility Fonts folder; tools/setup_legacy_office.py can prepare it for builds and fixture generation only")
    cache = args.cache.resolve()
    cache.mkdir(parents=True, exist_ok=True)
    unpack_archive = verified(cache, "innounp-current.zip")
    unpacker = cache/"innounp-current/innounp.exe"
    if not unpacker.is_file():
        with zipfile.ZipFile(unpack_archive) as archive:
            archive.extractall(unpacker.parent)
    desktop = verified(cache, "DesktopEditors-10.0.0-x64.exe")
    server = verified(cache, "DocumentServer-Community-10.0.0.exe")
    expanded = cache/"desktop-extracted"
    fonttool = cache/"fonttool-extracted"
    for archive, out, mask in [(desktop, expanded, []), (server, fonttool, ["{app}\\server\\tools\\allfontsgen.exe"])]:
        subprocess.run([str(unpacker), "-x", "-b", "-y", "-d"+str(out), str(archive)] + mask, check=True)
    source = expanded/"{app}"
    for name in ["converter", "editors/sdkjs", "editors/web-apps/vendor/xregexp", "fonts", "dictionaries"]:
        shutil.copytree(source/name, target/name, dirs_exist_ok=True)
    shutil.copy2(fonttool/"{app}/server/tools/allfontsgen.exe", target/"converter/allfontsgen.exe")
    for name in ["LICENSE.txt", "3DPARTYLICENSE.txt"]:
        shutil.copy2(source/name, target/name)
    shutil.copytree(args.font_source, target/"compat-fonts", dirs_exist_ok=True)
    for name in ["LICENSE.html", "license.txt", "NOTICE"]:
        shutil.copy2(args.font_source.parent/name, target/"compat-fonts"/name)
    for library in args.vc_redist.glob("*.dll"):
        shutil.copy2(library, target/"converter"/library.name)
    shutil.copy2(ROOT/"release/office-SOURCES.txt", target/"SOURCES.txt")
    print("Community Office runtime ready:", target)

if __name__ == "__main__":
    main()
