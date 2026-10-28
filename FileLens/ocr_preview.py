"""Offline Chinese/English OCR, isolated so failures never remove the visual preview."""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

MAX_TEXT = 500_000
OCR_TIMEOUT = 25
CACHE = Path(tempfile.gettempdir()) / "FileLensOCRPreview"
CACHE_TAG = b"rapidocr-onnxruntime-1.4.4-max2400-det1600-charboxes-v2"

class OCRUnavailable(RuntimeError):
    pass


def prepare_image(image):
    from PIL import Image, ImageOps
    normalized = ImageOps.exif_transpose(image)
    try:
        rgba = normalized.convert("RGBA")
        try:
            white = Image.new("RGBA", rgba.size, "white")
            try:
                white.alpha_composite(rgba)
                rgb = white.convert("RGB")
            finally:
                white.close()
        finally:
            rgba.close()
    finally:
        normalized.close()
    rgb.thumbnail((2400, 2400), Image.Resampling.LANCZOS)
    return rgb


def clean_cache():
    files = []
    for path in CACHE.glob("*.json"):
        try: files.append((path, path.stat()))
        except OSError: pass
    files.sort(key=lambda item: item[1].st_mtime, reverse=True)
    total = 0
    for index, (path, info) in enumerate(files):
        total += info.st_size
        if index >= 64 or total > 64 * 1024 * 1024 or time.time()-info.st_mtime > 86400:
            try: path.unlink()
            except OSError: pass


def recognize(image, with_layout=False):
    with prepare_image(image) as normalized:
        output = io.BytesIO()
        normalized.save(output, format="PNG")
    data = output.getvalue()
    CACHE.mkdir(parents=True, exist_ok=True)
    clean_cache()
    cached = CACHE / (hashlib.sha256(CACHE_TAG + data).hexdigest() + ".json")
    try:
        if cached.stat().st_size <= 4 * 1024 * 1024:
            result = json.loads(cached.read_text(encoding="utf-8"))
            if isinstance(result.get("text"), str) and isinstance(result.get("spans"), list):
                os.utime(cached, None)
                return result if with_layout else result["text"][:MAX_TEXT]
    except (OSError, ValueError, AttributeError):
        pass
    with tempfile.TemporaryDirectory(prefix="FileLens-ocr-") as temporary:
        folder = Path(temporary)
        source, target = folder / "image.png", folder / "result.json"
        source.write_bytes(data)
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            process = subprocess.run([sys.executable, str(Path(__file__).resolve()), str(source), str(target)],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     timeout=OCR_TIMEOUT, creationflags=flags)
        except subprocess.TimeoutExpired as exc:
            raise OCRUnavailable("OCR 超过 25 秒，已停止识别；仍可复制图片。") from exc
        if process.returncode or not target.is_file() or target.stat().st_size > 4*1024*1024:
            raise OCRUnavailable("OCR 暂不可用，请检查本地 OCR 依赖；仍可复制图片。")
        result = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(result.get("text"), str):
            raise OCRUnavailable("OCR 结果无效；仍可复制图片。")
        text = result["text"].replace("\x00", "")[:MAX_TEXT]
        result = {"text": text, "spans": result.get("spans", [])[:20000]}
    pending = None
    try:
        with tempfile.NamedTemporaryFile(dir=CACHE, suffix=".pending", mode="w", encoding="utf-8", delete=False) as stream:
            pending = Path(stream.name)
            json.dump(result, stream, ensure_ascii=False)
        os.replace(pending, cached)
    except OSError:
        pass
    finally:
        if pending is not None: pending.unlink(missing_ok=True)
    return result if with_layout else text


def run_engine(source):
    from rapidocr_onnxruntime import RapidOCR
    engine = RapidOCR(text_score=0.5, intra_op_num_threads=2, inter_op_num_threads=1,
                      det_limit_side_len=1600, det_limit_type="max", max_side_len=2400)
    rows, _ = engine(str(source), return_word_box=True)
    from PIL import Image
    with Image.open(source) as image: width, height = image.size
    lines, spans = [], []
    for row in rows or []:
        if not str(row[1]).strip() or float(row[2]) < .5: continue
        text = str(row[1])
        line = len(lines)
        lines.append(text)
        offset = 0
        for quad, token in zip(row[3] if len(row) > 3 else [row[0]], row[4] if len(row) > 4 else [text]):
            if len(spans) >= 20000: break
            token = str(token)
            position = text.find(token, offset)
            before = text[offset:position] if position >= offset else ""
            if position >= 0: offset = position + len(token)
            xs, ys = [float(p[0])/width for p in quad], [float(p[1])/height for p in quad]
            left, top = max(0, min(xs)), max(0, min(ys))
            right, bottom = min(1, max(xs)), min(1, max(ys))
            if token and right > left and bottom > top:
                spans.append({"text": token, "before": before, "line": line,
                              "box": [round(left,7), round(top,7), round(right-left,7), round(bottom-top,7)]})
    return {"text": "\n".join(lines)[:MAX_TEXT], "spans": spans}


if __name__ == "__main__":
    try:
        result = run_engine(Path(sys.argv[1]))
        Path(sys.argv[2]).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    except Exception:
        sys.exit(1)
