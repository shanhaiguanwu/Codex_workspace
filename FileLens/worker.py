"""Local worker: content detection and bounded first-frame/page rendering."""
import base64
from contextlib import contextmanager
import ctypes
import io
import json
import math
import os
import sys
import warnings
import zipfile
import xml.etree.ElementTree as ET

MAX_IMAGE = 50 * 1024 * 1024
MAX_PDF = 100 * 1024 * 1024
MAX_PIXELS = 40_000_000
MAX_DOCX = 50 * 1024 * 1024
MAX_DOCX_XML = 8 * 1024 * 1024
MAX_DOCX_TEXT = 500_000
MAX_PDF_TEXT_SPANS = 20_000
WORD_NAMESPACES = {
    "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "http://purl.oclc.org/ooxml/wordprocessingml/main",
}

def mark_table_cells(image, spans):
    import cv2
    import numpy as np

    # shortcut: only closed, axis-aligned borders are detected; borderless tables need source layout metadata.
    sample = image.convert("L")
    sample.thumbnail((1600, 1600))
    width, height = sample.size
    ink = (np.asarray(sample) < 230).astype(np.uint8)
    length = max(15, min(width, height)//50)
    horizontal = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, length), np.uint8))
    vertical = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((length, 1), np.uint8))
    if not horizontal.any() or not vertical.any():
        return
    _, labels, stats, _ = cv2.connectedComponentsWithStats(1 - (horizontal | vertical), connectivity=4)
    candidates = {}
    for label, (x, y, w, h, area) in enumerate(stats[1:], 1):
        if x > 0 and y > 0 and x+w < width and y+h < height and w >= 12 and h >= 8 and area >= .9*w*h:
            candidates[label] = (int(x), int(y), int(w), int(h))
    cells = {}
    for label, (x, y, w, h) in candidates.items():
        # A nearby enclosed neighbor across a border distinguishes a grid from a glyph or frame.
        neighbors = set(labels[y+h//2, max(0,x-6):x])
        neighbors.update(labels[y+h//2, x+w:x+w+6])
        neighbors.update(labels[max(0,y-6):y, x+w//2])
        neighbors.update(labels[y+h:y+h+6, x+w//2])
        if any(other != label and other in candidates for other in neighbors):
            cells[label] = [round(x/width, 7), round(y/height, 7), round(w/width, 7), round(h/height, 7)]
    if not cells:
        return
    for span in spans:
        x, y, w, h = span["box"]
        label = labels[min(height-1, int((y+h/2)*height)), min(width-1, int((x+w/2)*width))]
        if label in cells:
            cx, cy, cw, ch = cells[label]
            if cx <= x+w*.15 and cy <= y+h*.15 and cx+cw >= x+w*.85 and cy+ch >= y+h*.85:
                span["cell"] = cells[label]


def add_reflow(image, result, page=None, bitmap=None):
    try:
        mark_table_cells(image, result["text_spans"])
    except Exception:
        # Selection still works with the text boxes if border detection fails.
        pass
    try:
        from reflow_preview import build_blocks, pdf_figures
        figures = pdf_figures(page, bitmap) if page is not None else None
        result["reflow_blocks"] = build_blocks(image, result["text_spans"], figures, result.get("text_source") == "ocr")
    except Exception:
        # Preserve the original page and its selectable text if reconstruction fails.
        result["reflow_message"] = "本页无法自动重排，已保留原始版式。"


def read_docx(archive):
    infos = archive.infolist()
    names = [info.filename for info in infos]
    if len(infos) > 4096 or sum(i.file_size for i in infos) > 100 * 1024 * 1024:
        raise ValueError("DOCX 解压大小或条目数超过预览上限")
    if len(names) != len(set(names)):
        raise ValueError("DOCX 包含重复条目")
    info = archive.getinfo("word/document.xml")
    if info.file_size > MAX_DOCX_XML or info.flag_bits & 1:
        raise ValueError("DOCX 正文过大或已加密")
    with archive.open(info) as entry:
        xml = entry.read(MAX_DOCX_XML + 1)
    if len(xml) > MAX_DOCX_XML:
        raise ValueError("DOCX 正文超过预览上限")
    # Do not expand document-defined entities, or access relationships/remote resources.
    declarations = xml.replace(b"\x00", b"").upper()
    if b"<!DOCTYPE" in declarations or b"<!ENTITY" in declarations:
        raise ValueError("DOCX 正文包含不支持的 XML 声明")
    document = ET.fromstring(xml)
    namespace = document.tag.split("}")[0].lstrip("{")
    if namespace not in WORD_NAMESPACES or document.tag != "{" + namespace + "}document":
        raise ValueError("不是有效的 Word 正文")
    prefix = "{" + namespace + "}"
    body = document.find(prefix + "body")
    if body is None:
        raise ValueError("DOCX 缺少正文")
    parts, length = [], 0
    truncated = False
    cell_depth = 0
    for event, element in ET.iterparse(io.BytesIO(xml), events=("start", "end")):
        if not element.tag.startswith(prefix):
            continue
        tag = element.tag[len(prefix):]
        if event == "start":
            if tag == "tc": cell_depth += 1
            continue
        value = (element.text or "") if tag == "t" else {"tab": "\t", "br": "\n", "cr": "\n", "p": " " if cell_depth else "\n", "tc": "\t", "tr": "\n"}.get(tag, "")
        if tag == "tc": cell_depth -= 1
        if value:
            remaining = MAX_DOCX_TEXT - length
            parts.append(value[:remaining])
            length += len(value[:remaining])
            if len(value) > remaining:
                truncated = True
                break
    text = "".join(parts).strip()
    if truncated:
        text += "\n[正文已截断：最多 500,000 字符]"
    return text or "[文档没有可提取的正文文字，可能仅包含图片。]"


def correct_cjk_order(textpage, text, limit):
    """Repair horizontal CJK runs emitted out of visual order by some PDF exporters."""
    if not any("\u3400" <= char <= "\u9fff" for char in text):
        return text
    from pypdfium2 import raw
    lines, line = [], []
    for index in range(min(textpage.count_chars(), limit)):
        code = raw.FPDFText_GetUnicode(textpage, index)
        if not code or code > 0x10ffff or 0xd800 <= code <= 0xdfff:
            continue
        char = chr(code)
        if char in "\r\n":
            if line: lines.append(line); line = []
        else:
            line.append((index, char))
    if line: lines.append(line)
    for line in lines:
        if not any("\u3400" <= char <= "\u9fff" for _, char in line):
            continue
        original = "".join(char for _, char in line)
        glyphs = [(textpage.get_charbox(index), char) for index, char in line if not char.isspace()]
        if len(glyphs) < 2 or not any(b[0][0] < a[0][0] - 1 for a, b in zip(glyphs, glyphs[1:])):
            continue
        heights = [box[3]-box[1] for box, _ in glyphs]
        height = max(1, sum(heights)/len(heights))
        centers = [(box[1]+box[3])/2 for box, _ in glyphs]
        # Leave rotated text, multiple lines and complex vertical layouts to PDFium.
        if max(centers)-min(centers) > height * .6:
            continue
        glyphs.sort(key=lambda item: item[0][0])
        parts = []
        previous = None
        for box, char in glyphs:
            if previous is not None:
                gap = box[0]-previous[2]
                if gap > height * 2: parts.append("\t")
                elif gap > height * .3: parts.append(" ")
            parts.append(char)
            previous = box
        text = text.replace(original, "".join(parts), 1)
    return text


def apply_ocr(image, result):
    try:
        from ocr_preview import recognize
        layout = recognize(image, with_layout=True)
        text = layout["text"]
        result["page_text"] = text[:MAX_DOCX_TEXT]
        result["text_spans"] = layout["spans"]
        result["ocr_truncated"] = layout.get("truncated", False)
        result["text_source"] = "ocr"
        result["text_message"] = "OCR 文字已就绪，可在原图拖选复制；识别结果可能有误，请核对。" if text.strip() else "OCR 未识别到文字，可复制图片。"
    except Exception as exc:
        result["page_text"] = ""
        result["text_source"] = "ocr_failed"
        result["text_message"] = str(exc) if isinstance(exc, RuntimeError) else "OCR 暂不可用，仍可查看和复制图片。"


def pdf_text_is_visible(raw, obj):
    if not obj:
        return False
    mode = raw.FPDFTextObj_GetTextRenderMode(obj)
    if mode in (raw.FPDF_TEXTRENDERMODE_INVISIBLE, raw.FPDF_TEXTRENDERMODE_CLIP,
                raw.FPDF_TEXTRENDERMODE_UNKNOWN):
        return False
    # Fill/stroke clipping modes still paint text. Check the alpha of the channels that paint.
    channels = []
    if mode not in (raw.FPDF_TEXTRENDERMODE_STROKE, raw.FPDF_TEXTRENDERMODE_STROKE_CLIP):
        channels.append(raw.FPDFPageObj_GetFillColor)
    if mode not in (raw.FPDF_TEXTRENDERMODE_FILL, raw.FPDF_TEXTRENDERMODE_FILL_CLIP):
        channels.append(raw.FPDFPageObj_GetStrokeColor)
    red, green, blue, alpha = (ctypes.c_uint() for _ in range(4))
    for read_color in channels:
        if read_color(obj, ctypes.byref(red), ctypes.byref(green), ctypes.byref(blue), ctypes.byref(alpha)) and alpha.value:
            return True
    return False


def pdf_paint_objects(page, raw):
    """Yield painting objects in page order, with bounds in page coordinates."""
    transforms = {}
    for obj in page.get_objects():
        parent = transforms.get(ctypes.cast(obj.container.raw, ctypes.c_void_p).value) if obj.container else None
        if obj.type == raw.FPDF_PAGEOBJ_FORM:
            matrix = obj.get_matrix()
            transforms[ctypes.cast(obj.raw, ctypes.c_void_p).value] = matrix.multiply(parent) if parent else matrix
        elif obj.type in (raw.FPDF_PAGEOBJ_TEXT, raw.FPDF_PAGEOBJ_PATH, raw.FPDF_PAGEOBJ_IMAGE):
            bounds = obj.get_bounds()
            yield obj, parent.on_rect(*bounds) if parent else bounds
        else:
            yield obj, None


def pdf_object_active(raw, obj):
    read_active = getattr(raw, "FPDFPageObj_GetIsActive", None)
    if read_active is None:
        return True
    active = ctypes.c_int()
    return read_active(obj.raw, ctypes.byref(active)) and active.value


@contextmanager
def pdf_object_state(set_active, objects, active):
    changed = []
    try:
        for obj in objects:
            if not set_active(obj.raw, active):
                raise RuntimeError("无法切换 PDF 页面对象的绘制状态。")
            changed.append(obj)
        yield
    finally:
        restored = [set_active(obj.raw, not active) for obj in reversed(changed)]
        if not all(restored):
            raise RuntimeError("无法恢复 PDF 页面对象。")


def covered_pdf_glyphs(page, bitmap, raw, raster, text, bounds, covers, leaves, glyphs):
    """Find the glyphs whose contribution to the composited page is covered."""
    import numpy as np
    from pypdfium2 import PdfBitmap

    converter = bitmap.get_posconv(page)
    left, bottom, right, top = bounds
    points = [converter.to_bitmap(x, y) for x, y in ((left, bottom), (left, top), (right, bottom), (right, top))]
    columns, rows = zip(*points)
    x0, y0 = max(0, min(columns)), max(0, min(rows))
    x1, y1 = min(bitmap.width, max(columns) + 1), min(bitmap.height, max(rows) + 1)
    if x1 <= x0 or y1 <= y0:
        return set()

    regions = {}
    for index, (left, top, right, bottom) in glyphs:
        left, top = max(left, x0), max(top, y0)
        right, bottom = min(right, x1), min(bottom, y1)
        if left < right and top < bottom:
            regions[index] = (slice(top - y0, bottom - y0), slice(left - x0, right - x0))

    set_active = raw.FPDFPageObj_SetIsActive

    def render_region(area, background):
        raw.FPDFBitmap_FillRect(area.raw, 0, 0, area.width, area.height, background)
        flags = raw.FPDF_REVERSE_BYTE_ORDER if area.rev_byteorder else 0
        raw.FPDF_RenderPageBitmap(area.raw, page.raw, -x0, -y0, bitmap.width, bitmap.height, 0, flags)
        with area.to_pil() as rendered:
            return np.array(rendered)

    def text_contribution(composite):
        with pdf_object_state(set_active, [text], False):
            changed = composite != render_region(area, 0xFFFFFFFF)
        return changed.any(axis=2) if changed.ndim == 3 else changed

    obscured = set()
    unverified = regions
    area = PdfBitmap.new_native(x1 - x0, y1 - y0, bitmap.format, rev_byteorder=bitmap.rev_byteorder)
    try:
        # Test the text itself in both paint stacks. Comparing only a cover's color or alpha
        # misses same-color redaction and treats visually neutral blend modes as opaque.
        with pdf_object_state(set_active, covers, False):
            exposed_ink = text_contribution(render_region(area, 0xFFFFFFFF))
        if exposed_ink.any():
            with raster.crop((x0, y0, x1, y1)) as original:
                visible_ink = text_contribution(np.asarray(original))
            lost_ink = exposed_ink & ~visible_ink
            obscured = {index for index, region in regions.items() if lost_ink[region].any()}
            unverified = {index: region for index, region in regions.items() if not exposed_ink[region].any()}
    finally:
        area.close()

    if not unverified:
        return obscured
    # A glyph can have no visible contribution even after removing the cover, for example
    # when its color matches the background or a replacement glyph already hides it.
    # Keep Form containers active so their transforms and clipping apply to both masks.
    area = PdfBitmap.new_native(x1 - x0, y1 - y0, raw.FPDFBitmap_BGRA)
    try:
        with pdf_object_state(set_active, leaves, False):
            with pdf_object_state(set_active, covers, True):
                covered = render_region(area, 0)[:, :, 3] != 0
            if covered.any():
                with pdf_object_state(set_active, [text], True):
                    covered_ink = covered & (render_region(area, 0)[:, :, 3] != 0)
                obscured.update(index for index, region in unverified.items() if covered_ink[region].any())
    finally:
        area.close()
    return obscured


def overlaid_pdf_glyphs(page, bitmap, raw, raster, glyphs_by_object):
    """Raster-check native text that precedes potentially overlapping paint."""
    leaves = [(obj, bounds) for obj, bounds in pdf_paint_objects(page, raw) if pdf_object_active(raw, obj)]
    covers = []
    candidates = []
    for obj, bounds in reversed(leaves):
        if obj.type == raw.FPDF_PAGEOBJ_TEXT and covers:
            glyphs = glyphs_by_object.get(ctypes.cast(obj.raw, ctypes.c_void_p).value)
            if not glyphs:
                continue
            left, bottom, right, top = bounds
            overlapping = [cover for cover, (l, b, r, t) in covers
                           if left < r and right > l and bottom < t and top > b]
            if overlapping:
                candidates.append((obj, bounds, overlapping, glyphs))
        elif obj.type == raw.FPDF_PAGEOBJ_PATH:
            fill, stroke = ctypes.c_int(), ctypes.c_int()
            if raw.FPDFPath_GetDrawMode(obj.raw, ctypes.byref(fill), ctypes.byref(stroke)) and fill.value != raw.FPDF_FILLMODE_NONE:
                red, green, blue, alpha = (ctypes.c_uint() for _ in range(4))
                if raw.FPDFPageObj_GetFillColor(obj.raw, ctypes.byref(red), ctypes.byref(green),
                                                ctypes.byref(blue), ctypes.byref(alpha)) and alpha.value == 255:
                    covers.append((obj, bounds))
        elif obj.type == raw.FPDF_PAGEOBJ_IMAGE and not raw.FPDFPageObj_HasTransparency(obj.raw):
            covers.append((obj, bounds))
    if not candidates:
        return set()
    set_active = getattr(raw, "FPDFPageObj_SetIsActive", None)
    if set_active is None:
        return {index for _, _, _, glyphs in candidates for index, _ in glyphs}
    active_objects = [obj for obj, _ in leaves]
    obscured = set()
    for obj, bounds, overlapping, glyphs in candidates:
        obscured.update(covered_pdf_glyphs(page, bitmap, raw, raster, obj, bounds, overlapping,
                                           active_objects, glyphs))
    return obscured


def pdf_text_spans(textpage, page, bitmap, visible=None, raster=None):
    from pypdfium2 import raw
    converter = bitmap.get_posconv(page)
    positioned = []
    visibility = {}
    painted_objects = {}
    glyphs_by_object = {}
    get_object = getattr(raw, "FPDFText_GetTextObject", None)
    # shortcut: cap the original-page layer at 20,000 glyphs; the text view retains the larger text limit.
    for index in range(min(textpage.count_chars(), MAX_PDF_TEXT_SPANS)):
        code = raw.FPDFText_GetUnicode(textpage, index)
        if not code or code > 0x10ffff or 0xd800 <= code <= 0xdfff: continue
        char = chr(code)
        if char.isspace(): continue
        left, bottom, right, top = textpage.get_charbox(index)
        points = [converter.to_bitmap(x,y) for x,y in ((left,bottom),(left,top),(right,bottom),(right,top))]
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        x0,y0,x1,y1 = max(0,min(xs)),max(0,min(ys)),min(bitmap.width,max(xs)),min(bitmap.height,max(ys))
        if x1 <= x0 or y1 <= y0: continue
        positioned.append((x0, y0, x1, y1, char, index))
        if visible is not None and get_object is not None:
            obj = get_object(textpage, index)
            address = ctypes.cast(obj, ctypes.c_void_p).value
            if address not in visibility:
                visibility[address] = pdf_text_is_visible(raw, obj)
            if visibility[address]:
                painted_objects[index] = address
                glyphs_by_object.setdefault(address, []).append((index, (x0, y0, x1, y1)))

    obscured = overlaid_pdf_glyphs(page, bitmap, raw, raster, glyphs_by_object) if raster is not None and glyphs_by_object else set()
    glyphs = []
    for x0, y0, x1, y1, char, index in positioned:
        painted = index in painted_objects and index not in obscured
        if painted and raster is not None:
            # A painted glyph may still match the background on the final rendered page.
            with raster.crop((max(0, x0 - 1), max(0, y0 - 1),
                              min(bitmap.width, x1 + 1), min(bitmap.height, y1 + 1))) as crop:
                extrema = crop.getextrema()
                if len(crop.getbands()) == 1:
                    extrema = (extrema,)
                painted = any(low != high for low, high in extrema)
        native = None
        if painted:
            # Use the font bounds vertically so small punctuation stays in its native line.
            font_left, font_bottom, font_right, font_top = textpage.get_charbox(index, loose=True)
            points = [converter.to_bitmap(x, y) for x, y in
                      ((font_left, font_bottom), (font_right, font_top), (font_left, font_top), (font_right, font_bottom))]
            columns, rows = zip(*points)
            top = max(0, min(rows)) / bitmap.height
            bottom = min(bitmap.height, max(rows)) / bitmap.height
            space = index > 0 and raw.FPDFText_GetUnicode(textpage, index - 1) in (9, 32, 160)
            native = {"native": True, "before": " " if space else "",
                      "ink_top": y0 / bitmap.height,
                      "ink_height": (y1 - y0) / bitmap.height,
                      "box": [x0 / bitmap.width, top, (x1 - x0) / bitmap.width, bottom - top]}
            if char == ".":
                native["font_x_bounds"] = (min(columns) / bitmap.width, max(columns) / bitmap.width)
                native["period_run"] = painted_objects[index]
        glyphs.append((x0, y0, x1, y1, char, native, index in obscured))
    glyphs.sort(key=lambda g: ((g[1]+g[3])/2,g[0]))
    lines = []
    for glyph in glyphs:
        center, height = (glyph[1]+glyph[3])/2, glyph[3]-glyph[1]
        if not lines or abs(center-lines[-1][0]) > min(height,lines[-1][1])*.5:
            lines.append([center,height,[glyph]])
        else:
            lines[-1][2].append(glyph)
    spans = []
    for line, (_,height,items) in enumerate(lines):
        items.sort(key=lambda g:g[0])
        previous = None
        skipped_covered = False
        for x0,y0,x1,y1,char,native,covered in items:
            gap = x0-previous if previous is not None else 0
            before = "\t" if gap>height*2 else " " if gap>height*.3 else ""
            spans.append({"text":char,"before":before,"line":line,
                          "box":[round(x0/bitmap.width,7),round(y0/bitmap.height,7),round((x1-x0)/bitmap.width,7),round((y1-y0)/bitmap.height,7)]})
            if native is not None:
                if skipped_covered:
                    native["after_cover"] = True
                visible.append({**spans[-1], **native})
                skipped_covered = False
            elif covered:
                skipped_covered = True
            previous=x1
    return spans


def merge_pdf_ocr(image, native_spans, ocr_spans):
    """Retain painted text and add OCR spans outside its glyph boxes."""
    from PIL import Image, ImageDraw

    if not native_spans or not ocr_spans:
        return native_spans + ocr_spans
    width, height = image.size
    with Image.new("1", image.size) as covered:
        draw = ImageDraw.Draw(covered)
        for span in native_spans:
            x, y, w, h = span["box"]
            draw.rectangle((int(x * width) - 2, int(y * height) - 2,
                            int((x + w) * width) + 2, int((y + h) * height) + 2), fill=1)
        unmatched = []
        for span in ocr_spans:
            x, y, w, h = span["box"]
            center = (min(width - 1, int((x + w / 2) * width)),
                      min(height - 1, int((y + h / 2) * height)))
            if not covered.getpixel(center):
                unmatched.append(span)
    return native_spans + unmatched


def add_markdown(image, result, layout=None):
    """Compose from the layout of the painted page."""
    if layout is None:
        layout = result
    try:
        from markdown_preview import page_markdown
        # Detector geometry is only valid on the preview-scale image.
        scale = min(1.0, 1600.0 / max(1, image.size[0], image.size[1]))
        with image.resize((max(1, int(image.size[0]*scale)), max(1, int(image.size[1]*scale)))) as sample:
            markdown = page_markdown(sample, layout.get("text_spans") or [],
                                     truncated=layout.get("ocr_truncated", False))
        if layout.get("text_source") == "ocr_failed":
            markdown["blocking"].append(layout["text_message"])
            markdown["complete"] = False
        result["markdown"] = markdown["markdown"]
        result["markdown_problems"] = markdown["problems"]
        result["markdown_blocking"] = markdown["blocking"]
        result["markdown_complete"] = markdown["complete"]
        result["markdown_figures"] = markdown["figures"]
        result["markdown_tables"] = markdown["tables"]
        result["markdown_unclear"] = markdown["unclear"]
    except Exception as exc:
        # The visual preview must still work when only the Markdown step fails.
        result["markdown"] = ""
        result["markdown_problems"] = [str(exc)[:300] if isinstance(exc, RuntimeError) else "Markdown 转换暂不可用，请检查本地组件后重试。"]
        result["markdown_blocking"] = ["Markdown 转换暂不可用，已保留原图和文字预览。"]
        result["markdown_complete"] = False
        result["markdown_figures"] = 0
        result["markdown_tables"] = 0
        result["markdown_unclear"] = 0


def render_pdf(stream, page_number, result):
    want_markdown = bool(result.get("want_markdown"))
    result.pop("want_markdown", None)
    import pypdfium2 as pdfium
    # Parsing/rendering only: no form environment, script, external links or attachments.
    doc = pdfium.PdfDocument(stream)
    try:
        count = len(doc)
        if count == 0 or page_number < 0 or page_number >= count:
            raise ValueError("PDF 页码无效")
        page = doc[page_number]
        try:
            width, height = page.get_size()
            if not (math.isfinite(width) and math.isfinite(height) and width > 0 and height > 0):
                raise ValueError("PDF 页面尺寸无效")
            textpage = page.get_textpage()
            try:
                char_count = textpage.count_chars()
                if char_count > MAX_DOCX_TEXT:
                    text = textpage.get_text_range(0, MAX_DOCX_TEXT)
                    result["text_message"] = "本页文字已截断：最多 500,000 字符。"
                else:
                    text = textpage.get_text_bounded()
                result["page_text"] = correct_cjk_order(textpage, text, MAX_DOCX_TEXT).replace("\x00", "")[:MAX_DOCX_TEXT]
            finally:
                textpage.close()
            scale = min(2.0, 1600.0 / max(width, height))
            bitmap = page.render(scale=scale, draw_annots=False)
            try:
                native_text = bool(result.get("page_text", "").strip())
                painted = [] if want_markdown else None
                out = io.BytesIO()
                with bitmap.to_pil() as image:
                    if native_text:
                        textpage = page.get_textpage()
                        try:
                            result["text_spans"] = pdf_text_spans(textpage, page, bitmap, painted, image)
                        finally:
                            textpage.close()
                    image.save(out, format="PNG")
                    result["preview"] = base64.b64encode(out.getvalue()).decode("ascii")
                    has_hidden_text = want_markdown and len(painted) != len(result.get("text_spans", []))
                    needs_visual_ocr = want_markdown and (not painted or has_hidden_text or any(
                        page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE])))
                    markdown_layout = {} if native_text else result
                    if needs_visual_ocr or not native_text:
                        ocr_bitmap = page.render(scale=min(3.0, 2400.0/max(width, height)), draw_annots=False)
                        try:
                            with ocr_bitmap.to_pil() as ocr_image:
                                apply_ocr(ocr_image, markdown_layout)
                        finally:
                            ocr_bitmap.close()
                    if want_markdown and native_text:
                        # Hidden text never becomes a fallback for a failed visual check.
                        ocr_spans = markdown_layout.get("text_spans", [])
                        markdown_layout["text_spans"] = merge_pdf_ocr(image, painted, ocr_spans)
                        if has_hidden_text and not ocr_spans and markdown_layout.get("text_source") != "ocr_failed":
                            markdown_layout["text_source"] = "ocr_failed"
                            markdown_layout["text_message"] = "无法核对 PDF 的隐藏文字层，请检查可见页面。"
                        if char_count > MAX_PDF_TEXT_SPANS:
                            markdown_layout["ocr_truncated"] = True
                    if result.get("text_spans"):
                        add_reflow(image, result, page, bitmap)
                    if want_markdown:
                        add_markdown(image, result, markdown_layout)
            finally:
                bitmap.close()
        finally:
            page.close()
        result["page"], result["pages"] = page_number, count
    finally:
        doc.close()


def run(request):
    path = request["path"]
    page_number = int(request.get("page", 0))
    result = {"engine": "不可用", "preview": "", "page": 0, "pages": 0}
    if request.get("markdown"):
        result["want_markdown"] = True
    with open(path, "rb") as stream:
        size = os.fstat(stream.fileno()).st_size
        head = stream.read(16)
        stream.seek(0)
        if head.startswith(b"%PDF-"):
            kind = "pdf"
        elif head.startswith(b"\x89PNG\r\n\x1a\n"):
            kind = "png"
        elif head.startswith(b"\xff\xd8\xff"):
            kind = "jpeg"
        elif head[:6] in (b"GIF87a", b"GIF89a"):
            kind = "gif"
        elif head[:4] == b"RIFF" and head[8:12] == b"WEBP":
            kind = "webp"
        else:
            kind = ""
        if head.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
            if size > MAX_DOCX:
                result["message"] = "ZIP / Office 容器超过 50 MiB，保留十六进制预览。"
                return result
            with zipfile.ZipFile(stream) as archive:
                if "word/document.xml" in archive.namelist() and "[Content_Types].xml" in archive.namelist():
                    kind = "docx"
                    result.update(engine="基础结构", label="docx", description="Word 文档", mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document", extensions=["docx"])
                elif "xl/workbook.xml" in archive.namelist() and "[Content_Types].xml" in archive.namelist():
                    kind = "xlsx"
                    result.update(engine="基础结构", label=kind, description="Excel 工作簿", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", extensions=[kind])
                elif "ppt/presentation.xml" in archive.namelist() and "[Content_Types].xml" in archive.namelist():
                    kind = "pptx"
                    result.update(engine="基础结构", label=kind, description="PowerPoint 演示文稿", mime="application/vnd.openxmlformats-officedocument.presentationml.presentation", extensions=[kind])
                if len(archive.infolist()) > 4096 or sum(i.file_size for i in archive.infolist()) > 100 * 1024 * 1024:
                    raise ValueError("Office / ZIP 解压大小或条目数超过预览上限")
            stream.seek(0)
        try:
            from magika import Magika
            prediction = Magika().identify_stream(stream)
            output = prediction.output
            result.update(engine="Magika", label=str(output.label),
                          description=str(output.description), mime=str(output.mime_type),
                          extensions=list(output.extensions or []))
            if head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1") and str(output.label).lower() in ("doc", "xls", "ppt"):
                kind = str(output.label).lower()
            # Use the engine's final label, not the raw prediction, for routing.
            if kind and str(output.label).lower() not in (kind, "jpg" if kind == "jpeg" else kind):
                result["message"] = "识别结果与文件签名不一致，已停止可视化预览。"
                return result
        except Exception:
            result["message"] = "Magika 不可用，显示基础签名识别结果。请安装依赖。"
        stream.seek(0)
        if kind in ("png", "jpeg", "gif", "webp"):
            if size > MAX_IMAGE:
                result["message"] = "图片超过 50 MiB，无法预览。"
                return result
            from PIL import Image, ImageOps
            Image.MAX_IMAGE_PIXELS = MAX_PIXELS
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(stream) as image:
                    if image.format not in ("PNG", "JPEG", "GIF", "WEBP") or image.width * image.height > MAX_PIXELS:
                        raise ValueError("图片类型或尺寸不受支持")
                    image.seek(0)
                    apply_ocr(image, result)
                    with ImageOps.exif_transpose(image) as displayed:
                        displayed.thumbnail((1600, 1600))
                        out = io.BytesIO()
                        displayed.save(out, format="PNG")
                        result["preview"] = base64.b64encode(out.getvalue()).decode("ascii")
                        if result.get("text_spans"):
                            add_reflow(displayed, result)
                        if request.get("markdown"):
                            add_markdown(displayed, result)
        elif kind in ("doc", "docx", "xls", "xlsx", "ppt", "pptx"):
            from office_preview import convert_office
            if kind == "docx":
                with zipfile.ZipFile(stream) as archive:
                    fallback_text = read_docx(archive)
                stream.seek(0)
            try:
                pdf = convert_office(stream, kind)
                with pdf.open("rb") as rendered:
                    render_pdf(rendered, page_number, result)
                result["message"] = "Office 内容预览 · 自动换行、对齐，图片与表格随页面排版。"
            except (RuntimeError, ValueError, OSError, TimeoutError) as exc:
                if kind == "docx":
                    result["text_preview"] = fallback_text
                    result["message"] = str(exc) + " 已回退 DOCX 文字预览。"
                else:
                    result["message"] = str(exc) + " 保留十六进制预览。"
        elif kind == "pdf":
            if size > MAX_PDF:
                result["message"] = "PDF 超过 100 MiB，无法预览。"
                return result
            render_pdf(stream, page_number, result)
        elif not kind:
            result["message"] = "此格式未提供图像预览：文本显示原文，其他格式显示十六进制。"
        if os.fstat(stream.fileno()).st_size != size:
            raise ValueError("文件读取期间发生变化")
    return result

def error_response(exc):
    detail = type(exc).__name__
    if isinstance(exc, FileNotFoundError):
        message = "文件不存在或已被移动，请重新选择文件。"
    elif isinstance(exc, PermissionError):
        message = "文件暂时无法读取，可能被其它应用占用或没有读取权限。"
    elif isinstance(exc, ImportError):
        message = "缺少预览组件，请重新运行 setup.ps1 或修复安装。"
    elif detail == "PdfiumError":
        message = "PDF 解析或页面渲染失败，请查看具体原因。"
    else:
        message = "预览处理失败，请查看具体原因。"
    reason = " ".join(str(exc).split())[:300]
    return {"error": message, "detail": detail, "reason": reason,
            "winerror": getattr(exc, "winerror", None) or 0}


def read_request():
    # A redirected pipe may carry a BOM; strip it before parsing.
    text = sys.stdin.buffer.read().decode("utf-8-sig")
    return json.loads(text)


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--markdown"]:
            # Convert an already rendered page, addressed by file and page number.
            request = read_request()
            request["markdown"] = True
            print(json.dumps(run(request), ensure_ascii=True))
        else:
            print(json.dumps(run(read_request()), ensure_ascii=True))
    except Exception as exc:
        print(json.dumps(error_response(exc), ensure_ascii=True))
