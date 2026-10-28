import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from release.cleanup_legacy import cleanup

class UpgradeTests(unittest.TestCase):
    def test_preserves_modified_unknown_and_linked_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            app = Path(temporary)/"app"
            legacy = app/"runtime/libreoffice"
            (legacy/"program").mkdir(parents=True)
            data = b"old component"
            manifest = {name: hashlib.sha256(data).hexdigest() for name in ("program/soffice.com", "same.dll", "modified.dll", "linked/keep.txt")}
            for name in ("program/soffice.com", "same.dll"):
                (legacy/name).write_bytes(data)
            (legacy/"modified.dll").write_text("user modification")
            (legacy/"unknown.txt").write_text("user file")
            outside = Path(temporary)/"outside"
            outside.mkdir()
            (outside/"keep.txt").write_bytes(data)
            result = subprocess.run(["cmd.exe", "/c", "mklink", "/J", str(legacy/"linked"), str(outside)], capture_output=True)
            self.assertEqual(result.returncode, 0)
            (app/"legacy-office-manifest.json.gz").write_bytes(gzip.compress(json.dumps(manifest).encode()))
            result = cleanup(app)
            self.assertEqual(result["deleted"], 2)
            self.assertFalse((legacy/"same.dll").exists())
            self.assertEqual((legacy/"modified.dll").read_text(), "user modification")
            self.assertTrue((legacy/"unknown.txt").exists())
            self.assertEqual((outside/"keep.txt").read_bytes(), data)
            (legacy/"linked").rmdir()

if __name__ == "__main__": unittest.main()
