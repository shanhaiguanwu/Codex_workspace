"""Download a verified LibreOffice MSI and administratively extract it locally."""
import hashlib
import sys
import concurrent.futures
from pathlib import Path
import subprocess
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
if (ROOT / "runtime/libreoffice/program/soffice.com").is_file():
    print("Office runtime already ready")
    sys.exit(0)
URL = "https://mirrors.bfsu.edu.cn/libreoffice/libreoffice/stable/26.8.1/win/x86_64/LibreOffice_26.8.1_Win_x86-64.msi"
SHA256 = "c6298b10cfa1748bcbedad94c62ce771e240e5021bfd6d7a967cd571b04b5312"
SIZE = 374870016
package = ROOT / "tools" / "LibreOffice_26.8.1_Win_x86-64.msi"
if not package.exists() or package.stat().st_size != SIZE:
    partial = package.with_suffix(".download")
    with partial.open("wb") as output: output.truncate(SIZE)
    chunk_size = 8 * 1024 * 1024
    def fetch(start):
        end = min(SIZE, start + chunk_size) - 1
        for attempt in range(3):
            try:
                request = urllib.request.Request(URL, headers={"Range": f"bytes={start}-{end}"})
                with urllib.request.urlopen(request, timeout=45) as response:
                    if response.status != 206 or response.headers.get("Content-Range") != f"bytes {start}-{end}/{SIZE}":
                        raise ValueError("Unexpected range response")
                    data = response.read(end-start+2)
                if len(data) != end-start+1: raise ValueError("Incomplete range")
                with partial.open("r+b") as output:
                    output.seek(start)
                    output.write(data)
                return len(data)
            except Exception:
                if attempt == 2: raise
        return 0
    total = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for amount in pool.map(fetch, range(0, SIZE, chunk_size)):
            total += amount
            if total % (32*1024*1024) < amount: print("Downloaded", total//1024//1024, "MiB", flush=True)
    if total != SIZE: raise ValueError("Incomplete download")
    partial.replace(package)
with package.open("rb") as stream:
    digest = hashlib.file_digest(stream, "sha256").hexdigest()
if digest != SHA256: raise ValueError("Official SHA-256 verification failed")
print("Official SHA-256 verified", flush=True)
target = ROOT / "runtime" / "libreoffice"
target.mkdir(parents=True, exist_ok=True)
log = ROOT / "tools" / "office-extract.log"
command = f'msiexec.exe /a "{package}" /qn TARGETDIR="{target}" /l*v "{log}"'
result = subprocess.run(command, timeout=300, creationflags=subprocess.CREATE_NO_WINDOW)
print("Local extraction exit:", result.returncode, flush=True)
if result.returncode not in (0, 3010): raise RuntimeError("MSI extraction failed; see office-extract.log")
program = target / "program" / "soffice.com"
if not program.is_file(): raise FileNotFoundError("Extracted soffice.com not found")
print("Office runtime ready:", program, flush=True)
