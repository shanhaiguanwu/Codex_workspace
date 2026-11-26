"""Offline Chinese/English OCR, isolated so failures never remove the visual preview."""
import hashlib
import io
import json
import os
import re
from functools import lru_cache
from pathlib import Path
import subprocess
import sys
import tempfile
import time

MAX_TEXT = 500_000
MAX_SPANS = 20_000
OCR_TIMEOUT = 25
CACHE = Path(tempfile.gettempdir()) / "FileLensOCRPreview"
CACHE_TAG = b"rapidocr-onnxruntime-1.4.4-max2400-det1600-charboxes-v3"

class OCRUnavailable(RuntimeError):
    pass


def prepare_image(image, max_side=2400):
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
    rgb.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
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
        spans = result.get("spans", [])
        result = {"text": text, "spans": spans[:MAX_SPANS],
                  "truncated": (result.get("truncated", False) or len(spans) > MAX_SPANS
                                or len(result["text"]) > MAX_TEXT)}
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


def create_engine(screenshot_side=None):
    from rapidocr_onnxruntime import RapidOCR
    # RapidOCR's max mode still scales the detector input to at most 2000 pixels.
    # For screenshots, bound the input ourselves and keep the detector at that resolution.
    return RapidOCR(text_score=0.5, intra_op_num_threads=2, inter_op_num_threads=1,
                    det_limit_side_len=32 if screenshot_side else 1600,
                    det_limit_type="min" if screenshot_side else "max",
                    max_side_len=screenshot_side or 2400)


PUNCTUATION_FAMILIES = (
    "，,", "。．.", "！!", "？?", "；;", "：:", "（({｛", "）)}｝", "［[【", "］]】",
    "〈《<＜", "〉》>＞", '“”＂"', "‘’＇'", "％%", "＆&", "—–－-_＿", "｜|／/＼\\",
)
SIMILAR_CHARACTERS = {char: family for family in ("O0", "Il1") for char in family}
GLYPH_CHOICES = {mark: family for family in PUNCTUATION_FAMILIES for mark in family}
GLYPH_CHOICES.update(SIMILAR_CHARACTERS)
CELSIUS_FORMS = ("°℃", "°C", "℃")
GLYPH_RUN = re.compile(
    r"\.{2,}|…+|[—–]{2,}|-{2,}|一|°℃|°C|℃|(?<=[0-9])C(?![A-Za-z0-9_])|["
    + re.escape("".join(GLYPH_CHOICES)) + "]"
)
SCREEN_FONTS = ("msyh.ttc", "msyhbd.ttc", "simsun.ttc", "simhei.ttf", "segoeui.ttf", "arial.ttf", "consola.ttf")


@lru_cache(maxsize=256)
def screen_font(name, size):
    from PIL import ImageFont
    try:
        return ImageFont.truetype(str(Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / name), size)
    except OSError:
        return None


@lru_cache(maxsize=4096)
def font_has_glyph(name, character):
    font = screen_font(name, 24)
    return font is not None and bytes(font.getmask(character)) != bytes(font.getmask("\uffff"))


@lru_cache(maxsize=4096)
def ink_template(name, size, text):
    import numpy as np
    from PIL import Image, ImageDraw

    font = screen_font(name, size)
    if font is None or any(not font_has_glyph(name, char) for char in text
                           if char in GLYPH_CHOICES or ord(char) > 0x2fff):
        return None
    left, top, right, bottom = font.getbbox(text, anchor="ls")
    if right <= left or bottom <= top:
        return None
    with Image.new("L", (right - left, bottom - top)) as image:
        ImageDraw.Draw(image).text((-left, -top), text, font=font, fill=255, anchor="ls")
        bounds = image.getbbox()
        if bounds is not None:
            return np.array(image.crop(bounds)), left + bounds[0], top + bounds[1]


def locate_word_boxes(row, text):
    offset = 0
    quads = row[3] if len(row) > 3 else [row[0]]
    tokens = row[4] if len(row) > 4 else [text]
    for quad, token in zip(quads, tokens):
        token = str(token)
        start = text.find(token, offset)
        if start >= offset:
            offset = start + len(token)
        yield quad, token, start


def glyph_edits(pixels, line_box, text, words):
    import cv2
    import numpy as np

    groups = list(GLYPH_RUN.finditer(text))
    if not groups:
        return []
    positions = [None] * len(text)
    for quad, token, start in words:
        if start >= 0 and token:
            left, right = min(point[0] for point in quad), max(point[0] for point in quad)
            step = (right - left) / len(token)
            for index in range(len(token)):
                positions[start + index] = left + step * index, left + step * (index + 1)
    anchors = [i for i in range(len(text) - 1) if text[i:i+2].isalnum() and all(positions[i:i+2])]
    left = max(0, int(min(point[0] for point in line_box)) - 8)
    right = min(pixels.shape[1], int(max(point[0] for point in line_box)) + 9)
    # shortcut: leave strongly tilted rows to OCR, deskew the line before matching if tilted screenshots need refinement.
    if not anchors or abs(line_box[1][1] - line_box[0][1]) > (right - left) * .05:
        return []
    top = max(0, int(min(point[1] for point in line_box)) - 2)
    bottom = min(pixels.shape[0], int(max(point[1] for point in line_box)) + 3)
    source = pixels[top:bottom, left:right]
    if not source.size:
        return []
    ink = np.abs(source.astype(np.int16) - int(np.median(source))).astype(np.uint8)
    rows = np.where(np.any(ink > max(25, int(np.percentile(ink, 97)) * .4), axis=1))[0]
    if len(rows) < 5:
        return []
    ink_height = int(rows[-1] - rows[0] + 1)

    def score(font, label, first, last, padding, lead="", mark=None):
        block = ink_template(*font, label)
        if block is None or not positions[first] or not positions[last-1]:
            return -1.0
        mask, mask_left, mask_top = block
        x0 = max(0, int(positions[first][0]) - left - padding)
        x1 = min(ink.shape[1], int(positions[last-1][1]) - left + padding + 1)
        region = ink[:, x0:x1]
        if min(mask.shape) < 2 or any(a < b for a, b in zip(region.shape, mask.shape)):
            return -1.0
        _, context_fit, _, (matched_x, matched_y) = cv2.minMaxLoc(cv2.matchTemplate(region, mask, cv2.TM_CCOEFF_NORMED))
        if mark is None or context_fit < .72:
            return context_fit
        symbol = ink_template(*font, mark)
        if symbol is None:
            return -1.0
        symbol_mask, symbol_left, symbol_top = symbol
        symbol_mask = np.pad(symbol_mask, 1)
        metrics = screen_font(*font)
        advance = metrics.getlength(lead + mark[0]) - metrics.getlength(mark[0])
        x = x0 + matched_x + round(advance) + symbol_left - mask_left - 1
        y = matched_y + symbol_top - mask_top - 1
        if x < -1 or y < -1:
            return context_fit * .75
        around = ink[max(0, y-1):y+symbol_mask.shape[0]+1, max(0, x-1):x+symbol_mask.shape[1]+1]
        if any(a < b for a, b in zip(around.shape, symbol_mask.shape)):
            return context_fit * .75
        symbol_fit = cv2.minMaxLoc(cv2.matchTemplate(around, symbol_mask, cv2.TM_CCOEFF_NORMED))[1]
        return .72 * context_fit + .28 * symbol_fit

    samples = [anchors[i] for i in sorted({0, len(anchors)//2, len(anchors)-1})]
    best_fit, font = -1.0, None
    # Infer the font and scale from recognized letters or Han characters, without guessing the row's language.
    for name in SCREEN_FONTS:
        for size in range(max(8, round(ink_height * .9)), min(76, round(ink_height * 1.42)) + 1):
            candidate = name, size
            scores = sorted(score(candidate, text[i:i+2], i, i+2, size//2) for i in samples)[-2:]
            fit = sum(scores) / len(scores)
            if fit > best_fit:
                best_fit, font = fit, candidate
    if best_fit < .84:
        return []

    query_letter_positions = set()
    for url in re.finditer(r'https?://[^\s，。；<>"“”#]+', text, re.I):
        question = text.find("?", url.start(), url.end())
        if question >= 0:
            for key in re.finditer(r"[?&]l[\w.%~-]+=", text[question:url.end()], re.ASCII):
                query_letter_positions.add(question + key.start() + 1)

    output, edits = list(text), []
    # Fix the quote shapes first so they can anchor punctuation immediately next to them.
    for match in sorted(groups, key=lambda item: text[item.start()] not in "\"＂“”'＇‘’"):
        start, end = match.span()
        if not all(positions[start:end]):
            continue
        current = match.group()
        if start in query_letter_positions and start >= 2 and end + 2 <= len(text):
            # Require both neighboring characters on each side to agree that the extra stroke is absent.
            first, last = start - 2, end + 2
            lead, tail = "".join(output[first:start]), "".join(output[end:last])
            padding = font[1] // 2
            without_letter = score(font, lead + tail, first, last, padding)
            with_letter = max(score(font, lead + variant + tail, first, last, padding)
                              for variant in SIMILAR_CHARACTERS["l"])
            if without_letter >= .96 and without_letter - with_letter >= .08:
                output[start] = ""
                edits.append((start, end, "", positions[start][1]))
                continue
        minimum_fit, minimum_margin = .88, .022
        if current in SIMILAR_CHARACTERS:
            # Some fonts draw these alike. Keep OCR's result unless one glyph clearly fits better.
            minimum_fit, minimum_margin = .90, .030
        if current.startswith("…") or current.startswith(".") and len(current) > 1:
            choices = (current, "...", "…", "……")
        elif current in CELSIUS_FORMS or current == "C":
            if not font_has_glyph(font[0], "℃"):
                continue
            choices = ("C", "℃", "°C") if current == "C" else CELSIUS_FORMS
            minimum_fit, minimum_margin = .92, .04
        elif current == "一":
            # Two connected em dashes can look like one character. Require a stronger fit to change a Han character.
            choices = (current, "——")
            minimum_fit, minimum_margin = .94, .04
        elif current.startswith("—") or len(current) > 1 and current[0] in "-–":
            choices = (current, "--", "—", "——", "–")
        else:
            choices = GLYPH_CHOICES[current]
        lo, hi = start-1, end
        while lo >= 0 and text[lo].isspace():
            lo -= 1
        while hi < len(text) and text[hi].isspace():
            hi += 1
        nearest = lo, hi
        while lo > 0 and start - lo < 4 and not text[lo].isalnum():
            lo -= 1
        while hi + 1 < len(text) and hi - end < 3 and not text[hi].isalnum():
            hi += 1
        contexts = []
        for a, b in dict.fromkeys(((lo, hi), nearest)):
            if a >= 0 and b < len(text):
                contexts.append((a, b+1))
            if a >= 0:
                contexts.append((a, end))
            if b < len(text):
                contexts.append((start, b+1))
        rankings = []
        for first, last in dict.fromkeys(contexts):
            lead, tail = "".join(output[first:start]), "".join(output[end:last])
            leads = {lead, lead.rstrip(), lead.rstrip() + " "} if lead else {""}
            tails = {tail, tail.lstrip(), " " + tail.lstrip()} if tail else {""}
            rankings.append({mark: max(score(font, l + mark + r, first, last, font[1]*3//4, l, mark)
                                       for l in leads for r in tails) for mark in set(choices)})
        if not rankings:
            continue
        # Use both neighbors when they fit; shorter contexts help when OCR omitted spaces or misread a neighbor.
        ranking = rankings[0] if max(rankings[0].values()) >= .88 else max(rankings, key=lambda item: max(item.values()))
        candidate, runner_up = sorted(ranking, key=ranking.get, reverse=True)[:2]
        if candidate != current and ranking[candidate] >= minimum_fit and ranking[candidate] - ranking[runner_up] >= minimum_margin:
            if current == "°℃" and candidate == "°C":
                # Keep the existing degree sign's independent selection box.
                start += 1
                candidate = "C"
            output[start:end] = [candidate] + [""] * (end - start - 1)
            edits.append((start, end, candidate, positions[end-1][1] if positions[end-1] else 0))
    return edits


def format_rows(rows, width, height, screenshot_pixels=None):
    lines, spans = [], []
    truncated = False
    for row in rows or []:
        if not str(row[1]).strip() or float(row[2]) < .5: continue
        text = str(row[1])
        words = list(locate_word_boxes(row, text))
        parts = list(text)
        extended = {}
        if screenshot_pixels is not None:
            for start, end, mark, right in glyph_edits(screenshot_pixels, row[0], text, words):
                parts[start:end] = [mark] + [""] * (end - start - 1)
                if end - start > 1:
                    extended[start] = right / width
        line = len(lines)
        lines.append("".join(parts))
        offset = 0
        for quad, token, position in words:
            if len(spans) >= MAX_SPANS:
                truncated = True
                break
            before = ""
            expanded_right = 0
            if position >= 0:
                before = "".join(parts[offset:position])
                offset = position + len(token)
                token = "".join(parts[position:offset])
                if extended:
                    expanded_right = max((extended.get(i, 0) for i in range(position, offset)), default=0)
            xs, ys = [float(p[0])/width for p in quad], [float(p[1])/height for p in quad]
            left, top = max(0, min(xs)), max(0, min(ys))
            right, bottom = min(1, max(max(xs), expanded_right)), min(1, max(ys))
            if token and right > left and bottom > top:
                spans.append({"text": token, "before": before, "line": line,
                              "box": [round(left,7), round(top,7), round(right-left,7), round(bottom-top,7)]})
    text = "\n".join(lines)
    return {"text": text[:MAX_TEXT], "spans": spans,
            "truncated": truncated or len(text) > MAX_TEXT}


def run_engine(source):
    from PIL import Image
    rows, _ = create_engine()(str(source), return_word_box=True)
    with Image.open(source) as image:
        return format_rows(rows, *image.size)


def is_uniform_dark(pixels):
    import numpy as np

    sampled = pixels[::4, ::4].astype(np.int16)
    background = np.median(sampled)
    return background < 128 and np.mean(np.abs(sampled - background) <= 20) >= .8


def recognize_screenshot(image):
    import numpy as np
    from PIL import ImageOps

    width, height = image.size
    if width * height > 40_000_000:
        raise OCRUnavailable("截图尺寸超出识别上限。")
    # Wide desktop captures can contain small text and several columns in one section.
    screenshot_side = 4096
    engine = create_engine(screenshot_side)
    texts, spans = [], []
    truncated = False
    line_offset = 0
    # Give lines crossing a boundary extra context, then assign each detected line to one section.
    section, margin = 1400, 100
    for start in range(0, height, section):
        end = min(height, start + section)
        top, bottom = max(0, start - margin), min(height, end + margin)
        with image.crop((0, top, width, bottom)) as crop, prepare_image(crop, screenshot_side) as sample, sample.convert("L") as gray:
            pixels = np.asarray(gray)
            # Light text on a uniform dark background can fragment the OCR line boxes.
            # shortcut: decide polarity per OCR section, refine per region if mixed-polarity sections need normalization.
            if is_uniform_dark(pixels):
                with ImageOps.invert(sample) as normalized:
                    rows, _ = engine(normalized, return_word_box=True)
            else:
                rows, _ = engine(sample, return_word_box=True)
            def line_center(row):
                return top + (bottom - top) * sum(point[1] for point in row[0]) / (len(row[0]) * sample.height)
            result = format_rows((row for row in rows or [] if start <= line_center(row) < end),
                                 *sample.size, screenshot_pixels=pixels)
        if not result["text"]:
            continue
        texts.append(result["text"])
        available = MAX_SPANS - len(spans)
        truncated |= result["truncated"] or len(result["spans"]) > available
        for span in result["spans"][:available]:
            x, y, w, h = span["box"]
            span["box"] = [x, round((top + y * (bottom - top)) / height, 7), w,
                           round(h * (bottom - top) / height, 7)]
            span["line"] += line_offset
            spans.append(span)
        line_offset += result["text"].count("\n") + 1
    text = "\n".join(texts)
    return {"text": text[:MAX_TEXT], "spans": spans,
            "truncated": truncated or len(text) > MAX_TEXT}


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--screenshot"]:
            from PIL import Image
            limit = 192 * 1024 * 1024
            png = sys.stdin.buffer.read(limit + 1)
            if len(png) > limit:
                raise OCRUnavailable("截图数据超出识别上限。")
            with Image.open(io.BytesIO(png), formats=("PNG",)) as image:
                print(json.dumps(recognize_screenshot(image), ensure_ascii=True))
        else:
            result = run_engine(Path(sys.argv[1]))
            Path(sys.argv[2]).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    except Exception:
        sys.exit(1)
