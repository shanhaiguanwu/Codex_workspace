"""Local Office-to-PDF conversion with a private profile and bounded cache."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

MAX_OFFICE = 50 * 1024 * 1024
MAX_OUTPUT = 100 * 1024 * 1024
CONVERSION_TIMEOUT = 60
CACHE = Path(tempfile.gettempdir()) / "FileLensOfficePreview"

class OfficeUnavailable(RuntimeError):
    pass


def find_office():
    root = Path(__file__).resolve().parent.parent
    configured = os.environ.get("FILELENS_SOFFICE")
    candidates = [Path(configured)] if configured else []
    candidates += [root / "runtime/libreoffice/program/soffice.com"]
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if base: candidates.append(Path(base) / "LibreOffice/program/soffice.com")
    executable = next((p for p in candidates if p.is_file()), None)
    if executable is None:
        raise OfficeUnavailable("缺少 Office 排版预览引擎，请运行 tools/setup_office.py。")
    return executable


def write_profile(profile):
    user = profile / "user"
    user.mkdir(parents=True)
    (user / "registrymodifications.xcu").write_text('''<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry">
<item oor:path="/org.openoffice.Office.Common/Security/Scripting">
<prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop>
<prop oor:name="DisableMacrosExecution" oor:op="fuse"><value>true</value></prop>
<prop oor:name="SecureURL" oor:op="fuse"><value/></prop>
</item>
<item oor:path="/org.openoffice.Office.Writer/Update"><prop oor:name="Link" oor:op="fuse"><value>2</value></prop></item>
<item oor:path="/org.openoffice.Office.Calc/Content/Update"><prop oor:name="Link" oor:op="fuse"><value>1</value></prop></item>
</oor:items>''', encoding="utf-8")


def clean_cache():
    files = []
    for path in CACHE.glob("*.pdf"):
        try: files.append((path, path.stat()))
        except FileNotFoundError: pass
    files.sort(key=lambda item: item[1].st_mtime, reverse=True)
    total = 0
    for index, (path, info) in enumerate(files):
        try:
            total += info.st_size
            if index >= 16 or total > 512 * 1024 * 1024 or time.time() - info.st_mtime > 86400:
                path.unlink()
        except OSError:
            pass


def convert_office(stream, kind):
    if kind not in ("doc", "docx", "xls", "xlsx", "ppt", "pptx"):
        raise ValueError("不支持的 Office 类型")
    executable = find_office()
    CACHE.mkdir(parents=True, exist_ok=True)
    clean_cache()
    with tempfile.TemporaryDirectory(prefix="FileLens-convert-") as temporary:
        job = Path(temporary)
        source = job / ("document." + kind)
        digest = hashlib.sha256((kind + str(executable.stat().st_mtime_ns)).encode())
        stream.seek(0)
        size = 0
        with source.open("wb") as output:
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk: break
                size += len(chunk)
                if size > MAX_OFFICE: raise ValueError("Office 文件超过 50 MiB")
                digest.update(chunk)
                output.write(chunk)
        cached = CACHE / (digest.hexdigest() + ".pdf")
        if cached.is_file() and 0 < cached.stat().st_size <= MAX_OUTPUT:
            os.utime(cached, None)
            return cached
        profile = job / "profile"
        write_profile(profile)
        command = [str(executable), "-env:UserInstallation=" + profile.as_uri(),
                   "--headless", "--nologo", "--nodefault", "--norestore",
                   "--convert-to", "pdf", "--outdir", str(job), str(source)]
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags)
        try:
            process.communicate(timeout=CONVERSION_TIMEOUT)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                subprocess.run(["taskkill.exe", "/PID", str(process.pid), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
            else:
                process.kill()
            process.communicate()
            raise TimeoutError("Office 排版转换超过 60 秒")
        pdf = job / "document.pdf"
        if process.returncode != 0 or not pdf.is_file():
            raise ValueError("Office 转换失败：文件可能损坏、加密或格式不受支持。")
        if not 0 < pdf.stat().st_size <= MAX_OUTPUT:
            raise ValueError("Office 预览 PDF 超过 100 MiB 或为空")
        with pdf.open("rb") as output:
            if output.read(5) != b"%PDF-": raise ValueError("转换器未生成有效 PDF")
        # Stage in the cache directory so publishing is atomic even across drives.
        with tempfile.NamedTemporaryFile(dir=CACHE, suffix=".pending", delete=False) as staging:
            pending = Path(staging.name)
            with pdf.open("rb") as output: shutil.copyfileobj(output, staging)
        try:
            os.replace(pending, cached)
        finally:
            pending.unlink(missing_ok=True)
        return cached
