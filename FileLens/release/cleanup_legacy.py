"""Remove only unchanged, manifest-listed legacy engine files after a successful upgrade."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import stat


def plain_path(path):
    try:
        info = path.lstat()
        return not stat.S_ISLNK(info.st_mode) and not (getattr(info, "st_file_attributes", 0) & 0x400)
    except OSError:
        return False


def cleanup(app):
    app = Path(os.path.abspath(app))
    legacy = app / "runtime/libreoffice"
    if not all(plain_path(p) for p in (app, app / "runtime", legacy)):
        return {"deleted": 0, "preserved": 0}
    manifest = json.loads(gzip.decompress((app / "legacy-office-manifest.json.gz").read_bytes()))
    marker = "program/soffice.com"
    records = [(n, h) for n, h in manifest.items() if n != marker] + [(marker, manifest[marker])]
    deleted = preserved = 0
    directories = set()
    for name, expected in records:
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts or ":" in name:
            raise ValueError("Invalid legacy manifest path")
        path = legacy / relative
        if not path.exists():
            continue
        parents = list(path.parents)
        parents = parents[:parents.index(legacy) + 1]
        if not all(plain_path(p) for p in [path] + parents) or not path.is_file():
            preserved += 1
            continue
        try:
            with path.open("rb") as stream:
                unchanged = hashlib.file_digest(stream, "sha256").hexdigest() == expected
            if unchanged:
                path.unlink()
                deleted += 1
                directories.update(parents)
            else:
                preserved += 1
        except OSError:
            preserved += 1
    for directory in sorted(directories, key=lambda p: len(p.parts), reverse=True):
        try:
            if plain_path(directory):
                directory.rmdir()
        except OSError:
            pass
    return {"deleted": deleted, "preserved": preserved}


if __name__ == "__main__":
    print(json.dumps(cleanup(Path(__file__).resolve().parent)))
