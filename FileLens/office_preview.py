"""Offline Office-to-PDF conversion using the unmodified ONLYOFFICE community CLI."""
import hashlib
import os
import json
import xml.etree.ElementTree as ET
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
    executable = Path(__file__).resolve().parent / "runtime/office/converter/x2t.exe"
    if not executable.is_file() or not executable.with_name("allfontsgen.exe").is_file():
        raise OfficeUnavailable("缺少 Office 排版预览引擎，请运行 tools/setup_office.py。")
    return executable


def run_converter(command, cwd, deadline):
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    process = subprocess.Popen(command, cwd=cwd, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, creationflags=flags)
    try:
        process.communicate(timeout=max(0.01, deadline - time.monotonic()))
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            subprocess.run(["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
        else:
            process.kill()
        process.communicate()
        raise TimeoutError("Office 排版转换超过 60 秒")
    if process.returncode != 0:
        raise ValueError("Office 转换失败：文件可能损坏、加密或格式不受支持。")


def write_task(path, source, pdf, fonts, engine):
    task = ET.Element("TaskQueueDataConvert")
    fields = {"m_sFileFrom": source, "m_sFileTo": pdf, "m_nFormatTo": "513",
              "m_sFontDir": fonts, "m_sAllFontsPath": fonts / "AllFonts.js",
              "m_sThemeDir": engine / "editors/sdkjs/slide/themes",
              "m_bDontSaveAdditional": "true",
              "m_sJsonParams": json.dumps({"printOptions": {"printType": 1}})}
    for key, value in fields.items():
        ET.SubElement(task, key).text = str(value)
    ET.ElementTree(task).write(path, encoding="utf-8", xml_declaration=True)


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
        engine = executable.parent.parent
        deadline = time.monotonic() + CONVERSION_TIMEOUT
        fonts = job / "fonts"
        fonts.mkdir()
        # Generate on this machine; never distribute a developer's absolute font paths.
        run_converter([str(executable.with_name("allfontsgen.exe")),
                       "--input=" + str(engine / "fonts") + ";" + str(engine / "compat-fonts"),
                       "--use-system=true", "--allfonts=" + str(fonts / "AllFonts.js"),
                       "--selection=" + str(fonts / "font_selection.bin")], executable.parent, deadline)
        if not (fonts / "AllFonts.js").is_file() or not (fonts / "font_selection.bin").is_file():
            raise ValueError("Office 字体索引生成失败")
        pdf = job / "document.pdf"
        task = job / "convert.xml"
        write_task(task, source, pdf, fonts, engine)
        run_converter([str(executable), str(task)], executable.parent, deadline)
        if not pdf.is_file():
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
