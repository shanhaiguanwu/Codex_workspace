"""Compose one Markdown source from recognised layout.

The generator is deliberately conservative: it never invents content, keeps the
original reading order, and reports anything it could not verify so the caller
can hold back copying and export instead of shipping a broken document.
"""
import io
import json
import re
import sys

MAX_SOURCE = 2_000_000
UNCLEAR = "[辨认不清]"
FIGURE_LINK = "![图示](figure-{0:02d}.png)"
COLUMN_GAP = 1.8
COLUMN_ALIGN = 1.2
JOIN_GAP = 1.4
CJK_GAP_RATIO = .8
FORMULA_JOIN = .8
CJK_FIRST, CJK_LAST = chr(0x3400), chr(0x9fff)
GREEK_FIRST, GREEK_LAST = chr(0x391), chr(0x3c9)
MATH_MARKS = "=≈≠≤≥±×÷∑∫√∂∞°′″→←↔"
BT = chr(96)
MARKDOWN_MARKS = ("\\", "*", "_", BT, "$")
TABLE_HEADER_LABELS = frozenset({
    "序号", "编号", "样品", "样本", "样品编号", "名称", "离子", "化学式",
    "数值", "单位", "备注", "温度", "压力", "浓度", "质量", "体积", "时间",
    "no.", "index", "id", "sample", "sample id", "name", "ion", "formula",
    "value", "unit", "note", "notes", "temperature", "pressure", "concentration",
    "mass", "volume", "time",
})
NUMBER_TAG = re.compile("^[（(]\\s*(\\d+(?:\\s*[-–—.]\\s*\\d+)*)\\s*[)）]$")
SUBSCRIPTS = "₀₁₂₃₄₅₆₇₈₉"
SUPERSCRIPTS = "⁰¹²³⁴⁵⁶⁷⁸⁹"
ION_TRANSLATION = str.maketrans(SUBSCRIPTS + SUPERSCRIPTS + "⁺⁻−", "0123456789" * 2 + "+--")
ATOM = r"[A-Z][a-z]?"
ION = (
    r"(?<![A-Za-z0-9_])(?:(?P<flat_species>[A-Z][a-z])(?P<flat_charge>[0-9]+[⁺⁻+−-])"
    rf"|(?P<species>(?:{ATOM}[0-9{SUBSCRIPTS}]*)+)"
    rf"(?P<charge>[{SUPERSCRIPTS}]+[⁺⁻+−-]|[⁺⁻]))"
    rf"(?![A-Za-z0-9_{SUPERSCRIPTS}{SUBSCRIPTS}⁺⁻+−-])")
INLINE_FORMULA = re.compile(
    ION + "|"
    "(?<![A-Za-z0-9_])"
    "(?P<equation>[A-Za-z" + GREEK_FIRST + "-" + GREEK_LAST + "][A-Za-z0-9_^{}]*\\s*[=<>±×÷≤≥≈]\\s*"
    "[A-Za-z0-9_^{}.+\\-]*[A-Za-z0-9_}])"
    f"(?![A-Za-z0-9_{SUPERSCRIPTS}{SUBSCRIPTS}⁺⁻])")
FORMULA_TOKENS = re.compile(r"\\[\\${}]|\$\$|[${}]")
HTML_TAG = re.compile("<(?=[A-Za-z/!])")


CJK_PUNCT = "，。；、！？：（）《》【】「」『』—…·“”‘’％＆"

def is_cjk(char):
    """Treat CJK punctuation as CJK, so a line break never inserts a space there."""
    return bool(char) and (CJK_FIRST <= char <= CJK_LAST or char in CJK_PUNCT)


def period_tracking(row):
    """Measure period spacing within each PDF text object on the line."""
    tracking = {}
    for left, right in zip(row, row[1:]):
        run = right.get("period_run")
        if run is None or run != left.get("period_run") or right.get("after_cover") or right.get("before"):
            continue
        gap = right["font_x_bounds"][0] - left["font_x_bounds"][1]
        tracking[run] = min(tracking.get(run, gap), gap)
    return tracking


def line_units(spans, width, height):
    """Group spans into visual lines, keeping left-to-right order."""
    units = []
    for span in spans:
        box = span.get("box") or []
        if len(box) != 4:
            continue
        try:
            x, y, w, h = [float(value) for value in box]
        except (TypeError, ValueError):
            continue
        if w <= 0 or h <= 0:
            continue
        center = y + h / 2.0
        for unit in units:
            if abs(center - unit["center"]) <= min(h, unit["height"]) * .55:
                unit["spans"].append(span)
                unit["x0"], unit["x1"] = min(unit["x0"], x), max(unit["x1"], x + w)
                unit["y0"], unit["y1"] = min(unit["y0"], y), max(unit["y1"], y + h)
                break
        else:
            units.append({"center": center, "height": h, "spans": [span],
                          "x0": x, "x1": x + w, "y0": y, "y1": y + h})
    for unit in units:
        row = unit["spans"]
        row.sort(key=lambda item: float(item["box"][0]))
        tracking = period_tracking(row)
        # Native punctuation can join this line even when it fell outside the PDF glyph row.
        for index, span in enumerate(row[1:], start=1):
            previous = row[index - 1]
            if span.get("after_cover") and previous.get("native"):
                if previous["text"] == span["text"] == ".":
                    gap = (span["font_x_bounds"][0] - previous["font_x_bounds"][1]) * width
                    run = span["period_run"]
                    run_gap = tracking.get(run, 0) if run == previous["period_run"] else 0
                    min_gap = max(0, run_gap) * width + 2  # Allow for rounding in the PDF projection.
                else:
                    left, _, glyph_width, _ = previous["box"]
                    gap = (span["box"][0] - left - glyph_width) * width
                    min_gap = max(previous["ink_height"], span["ink_height"]) * height * .3
                if gap > min_gap:
                    row[index] = {**span, "before": " "}
    units.sort(key=lambda item: (round(item["y0"], 4), item["x0"]))
    return units


def em_size(units, height):
    """Approximate one em in normalised page units from the recognised glyph boxes."""
    heights = sorted(unit["height"] for unit in units
                     if any(str(span.get("text", "")).strip() for span in unit["spans"]))
    if not heights:
        return 1.0 / max(1, height)
    return max(1e-4, heights[len(heights) // 2])


def cell_groups(unit, em):
    """Split one visual line at wide horizontal gaps; a gap means separate cells."""
    groups, current, previous = [], [], None
    for span in unit["spans"]:
        x, w = float(span["box"][0]), float(span["box"][2])
        if previous is not None and x - previous > em * COLUMN_GAP:
            groups.append(current)
            current = []
        current.append(span)
        previous = x + w
    if current:
        groups.append(current)
    return groups


def group_text(spans, em):
    parts, previous = [], None
    previous_native = False
    for span in spans:
        piece = str(span.get("text", ""))
        if not piece:
            continue
        if previous is not None:
            gap = float(span["box"][0]) - previous
            tail = parts[-1][-1:] if parts else ""
            # A wide gap between CJK spans is a real word gap; a narrow one is letter spacing.
            if previous_native and span.get("native"):
                if span.get("before"):
                    parts.append(" ")
            elif is_cjk(tail) and is_cjk(piece[:1]):
                if gap > em * CJK_GAP_RATIO:
                    parts.append(" ")
            elif gap > em * .3:
                parts.append(" ")
        parts.append(piece)
        previous = float(span["box"][0]) + float(span["box"][2])
        previous_native = span.get("native", False)
    return "".join(parts).strip()


def share_anchors(groups, anchors, em):
    """A table row must line up with at least two of the columns already found."""
    matched = 0
    for anchor in anchors:
        if any(abs(float(group[0]["box"][0]) - anchor) <= em * COLUMN_ALIGN for group in groups):
            matched += 1
    return matched >= 2


def build_tables(units, em):
    """Collect tables: aligned runs of at least two lines that each hold two or more cells.

    A wide gap alone is not enough. Prose with spaced-out columns and a centred
    formula both look like two cells, so rows must also share column positions.
    """
    tables, index = [], 0
    while index < len(units):
        first = cell_groups(units[index], em)
        if len(first) < 2 or formula_like(group_text(units[index]["spans"], em)):
            index += 1
            continue
        anchors = [float(group[0]["box"][0]) for group in first]
        lines, members = [first], [units[index]]
        while index + len(lines) < len(units):
            unit = units[index + len(lines)]
            groups = cell_groups(unit, em)
            if (len(groups) < 2 or formula_like(group_text(unit["spans"], em))
                    or not share_anchors(groups, anchors, em)):
                break
            lines.append(groups)
            members.append(unit)
            for group in groups:
                left = float(group[0]["box"][0])
                if not any(abs(left - anchor) <= em * COLUMN_ALIGN for anchor in anchors):
                    anchors.append(left)
            anchors.sort()
        if len(lines) >= 2:
            tables.append({"lines": lines, "units": members, "anchors": anchors})
        index += len(lines)
    return tables


def table_html(table, anchors, em):
    """Render a table, keeping empty cells, column order and original merges."""
    output = ["<table>"]
    lines = table["lines"]
    # shortcut: require recognisable column labels until OCR supplies header semantics.
    first_row = [re.sub(r"\s*[（(][^()（）]+[)）]$", "", group_text(group, em).casefold())
                 for group in lines[0]]
    has_header = len(first_row) == len(anchors) and all(label in TABLE_HEADER_LABELS for label in first_row)
    for row_index, line in enumerate(lines):
        cells = [""] * len(anchors)
        spans = [1] * len(anchors)
        for group in line:
            left = float(group[0]["box"][0])
            right = float(group[-1]["box"][0]) + float(group[-1]["box"][2])
            slot = min(range(len(anchors)), key=lambda index: abs(anchors[index] - left))
            text = group_text(group, em)
            if cells[slot]:
                cells[slot] += " " + text
                continue
            cells[slot] = text
            # The box the recogniser reports is the merge evidence, not the last glyph.
            box = group[0].get("bbox")
            if isinstance(box, (list, tuple)) and len(box) == 4:
                right = max(right, float(box[0]) + float(box[2]))
            span = 1
            while slot + span < len(anchors) and right > anchors[slot + span] + em * COLUMN_ALIGN:
                span += 1
            spans[slot] = span
        parts = []
        covered_until = 0
        tag = "th" if row_index == 0 and has_header else "td"
        for slot, text in enumerate(cells):
            if not text and spans[slot] == 1 and slot < covered_until:
                continue
            merge = "" if spans[slot] == 1 else ' colspan="' + str(spans[slot]) + '"'
            parts.append(f"<{tag}{merge}>" + inline_formulas(text, html=True) + f"</{tag}>")
            covered_until = max(covered_until, slot + spans[slot])
        output.append("  <tr>" + "".join(parts) + "</tr>")
    output.append("</table>")
    return "\n".join(output)


def escape_html(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def escape_text(text, html=False):
    """Escape the Markdown characters that would otherwise change the meaning."""
    if html:
        return escape_html(text).replace("$", "&#36;")
    text = HTML_TAG.sub("&lt;", text)
    output = []
    for char in text:
        if char in MARKDOWN_MARKS:
            output.append("\\" + char)
        else:
            output.append(char)
    return "".join(output)


def inline_formulas(text, html=False):
    """Wrap verifiable inline formulas; sample ids such as A_01 stay literal."""
    pieces, position = [], 0
    for match in INLINE_FORMULA.finditer(text):
        pieces.append(escape_text(text[position:match.start()], html))
        equation = match["equation"]
        if equation is None:
            species = match["species"] or match["flat_species"]
            charge = (match["charge"] or match["flat_charge"]).translate(ION_TRANSLATION)
            # Keep atom counts separate from charge; OCR can return a plain subscript digit.
            equation = re.sub(r"[0-9]+", lambda count: "_{" + count[0] + "}" if len(count[0]) > 1 else "_" + count[0],
                              species.translate(ION_TRANSLATION))
            equation = re.sub(r"[A-Za-z]+", lambda atoms: r"\mathrm{" + atoms[0] + "}", equation)
            equation += "^{" + charge + "}"
        equation = equation.strip().replace("$", "\\$")
        pieces.append("$" + (escape_html(equation) if html else equation) + "$")
        position = match.end()
    pieces.append(escape_text(text[position:], html))
    return "".join(pieces)


def formula_like(text):
    """A display formula: operator marks, almost no prose, no Chinese wording."""
    if not any(mark in text for mark in MATH_MARKS):
        return False
    if sum(1 for char in text if CJK_FIRST <= char <= CJK_LAST) > 2:
        return False
    letters = sum(1 for char in text if char.isascii() and char.isalpha())
    return letters <= max(4, len(text) * .6)


def split_tag(cells):
    """Detach a trailing (1-42) equation number from the rightmost cell."""
    if len(cells) < 2:
        return cells, None
    match = NUMBER_TAG.match(cells[-1].strip())
    if not match:
        return cells, None
    return cells[:-1], re.sub("\\s+", "", match.group(1))


def formula_block(lines, tag):
    """One display formula; several recognised lines stay in one block."""
    body = []
    for text in lines:
        escaped = text
        for mark in "\\{}&%#$":
            escaped = escaped.replace(mark, "\\" + mark)
        body.append(escaped)
    joined = " \\\\\n".join(body)
    if tag:
        joined = joined + " \\tag{" + tag + "}"
    return "$$\n" + joined + "\n$$"


def component_text_heights(stats, units, width, height, em):
    """Use the height of the nearby text line when judging a component."""
    import numpy as np

    x, y, w, h, _ = stats.T
    sizes = np.zeros(len(stats))
    margin = max(em * 2, .02)
    for unit in units:
        near = ((x < (unit["x1"] + margin) * width) & (x + w > (unit["x0"] - margin) * width)
                & (y < unit["y1"] * height) & (y + h > unit["y0"] * height))
        sizes[near] = np.maximum(sizes[near], unit["height"] * height)
    return np.maximum(8, np.where(sizes > 0, sizes, em * height))


def without_graphics(ink, units, em, figures):
    import cv2
    import numpy as np

    height, width = ink.shape
    pixels = ink.astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(pixels, connectivity=8)
    x, y, w, h, area = stats.T
    size = component_text_heights(stats, units, width, height, em)
    thin = np.maximum(2, size * .22)
    # A short dash can be a missing character, for example in an equation number.
    horizontal = (w >= size * 1.5) & (w >= h * 3.5) & (area <= w * thin)
    vertical = (h >= size * 1.25) & (h >= w * 3.5) & (area <= h * thin)
    box_area = w.astype(float) * h
    large = (w > size * 1.4) & (h > size * 2.4)
    run = max(12, round(em * height * 2))
    rules = (cv2.morphologyEx(pixels, cv2.MORPH_OPEN, np.ones((1, run), dtype=np.uint8))
             | cv2.morphologyEx(pixels, cv2.MORPH_OPEN, np.ones((run, 1), dtype=np.uint8))).astype(bool)
    has_rule = np.zeros(len(stats), dtype=bool)
    has_rule[labels[rules]] = True
    graphic = horizontal | vertical | (large & (has_rule | (area <= box_area * .3) | (area >= box_area * .7)))
    # A dark figure panel is background for reversed text, even if it is only one line tall.
    panels = (w >= size * 2) & (h >= size * .8) & (area > box_area * .6)
    for left, top, figure_width, figure_height in figures:
        inside = ((x >= left * width) & (y >= top * height)
                  & (x + w <= (left + figure_width) * width) & (y + h <= (top + figure_height) * height))
        graphic |= inside & panels
    graphic[0] = False
    graphics = graphic[labels] & ink

    # Cut long straight strokes so glyphs that touch an axis can be considered separately.
    residual = graphics & ~rules & has_rule[labels]
    _, fragments, boxes, _ = cv2.connectedComponentsWithStats(residual.astype(np.uint8), connectivity=8)
    _, _, w, h, area = boxes.T
    size = component_text_heights(boxes, units, width, height, em)
    box_area = w.astype(float) * h
    glyph = ((h >= size * .5) & (h <= size * 1.35) & (w >= np.maximum(3, size * .2)) & (w <= size * 1.4)
             & (area >= box_area * .22) & (area <= box_area * .78))
    glyph[0] = False
    return (ink & ~graphics) | glyph[fragments]


def unrecognized_ink(image, units, em, figures):
    """Mask recognized glyphs and page graphics before looking for missing text."""
    try:
        import numpy as np
    except ImportError:
        return None
    with image.convert("L") as gray:
        ink = np.asarray(gray) < 200
    width, height = image.size
    try:
        ink = without_graphics(ink, units, em, figures)
    except ImportError:
        pass

    for unit in units:
        for span in unit["spans"]:
            x, y, w, h = map(float, span["box"])
            y = span.get("ink_top", y)
            h = span.get("ink_height", h)
            left, top = max(0, int(x * width) - 2), max(0, int(y * height) - 1)
            right, bottom = min(width, int((x + w) * width) + 3), min(height, int((y + h) * height) + 2)
            if right > left and bottom > top:
                ink[top:bottom, left:right] = False
    return ink


def unclear_marks(ink, unit, em, width, height):
    """Mark groups of remaining ink near a text line."""
    if ink is None:
        return []
    import numpy as np

    # Unread ink usually sits just past the recognised words, so widen the band.
    margin = max(em * 2, .02)
    left = max(0, int((unit["x0"] - margin) * width))
    right = min(width, int((unit["x1"] + margin) * width) + 1)
    top = max(0, int(unit["y0"] * height))
    bottom = min(height, int(unit["y1"] * height) + 1)
    if right - left < 8 or bottom - top < 4:
        return []
    columns = np.flatnonzero(ink[top:bottom, left:right].any(axis=0))
    needed = max(4, int(em * width * .6))
    splits = np.flatnonzero(np.diff(columns) > max(2, needed // 3)) + 1
    gaps = sum(len(run) >= needed for run in np.split(columns, splits))
    return [UNCLEAR] * min(4, gaps)


def block_text(unit, em, ink, width, height):
    """Render one non-table line: inline formulas, plus marks for unread areas."""
    text = inline_formulas(group_text(unit["spans"], em))
    for mark in unclear_marks(ink, unit, em, width, height):
        text += " " + mark
    return text


def build(image, spans, figures=None, ocr=False, truncated=False):
    """Compose the Markdown source for one page or image."""
    width, height = image.size
    spans = spans or []
    units = line_units(spans, width, height)
    if figures is None:
        try:
            from reflow_preview import detected_figures
            figures = detected_figures(image, spans)
        except Exception:
            figures = []
    figures = list(figures or ())
    em = em_size(units, height)
    ink = unrecognized_ink(image, units, em, figures) if units else None
    tables = build_tables(units, em)
    in_table = set()
    for table in tables:
        for unit in table["units"]:
            in_table.add(id(unit))
    places = [{"y": float(table["units"][0]["y0"]), "kind": "table", "table": table}
              for table in tables]
    for unit in units:
        if id(unit) not in in_table:
            places.append({"y": float(unit["y0"]), "kind": "line", "unit": unit})
    for box in figures:
        places.append({"y": float(box[1]), "kind": "figure"})
    places.sort(key=lambda place: place["y"])

    blocks, figure_number = [], 0
    paragraph = None
    for place in places:
        if place["kind"] == "figure":
            if paragraph is not None:
                blocks.append(paragraph)
                paragraph = None
            figure_number += 1
            blocks.append({"kind": "figure", "text": FIGURE_LINK.format(figure_number)})
            continue
        if place["kind"] == "table":
            if paragraph is not None:
                blocks.append(paragraph)
                paragraph = None
            blocks.append({"kind": "table",
                           "text": table_html(place["table"], place["table"]["anchors"], em)})
            continue
        unit = place["unit"]
        cells, tag = split_tag([group_text(group, em) for group in cell_groups(unit, em)])
        joined = " ".join(cell for cell in cells if cell).strip()
        if not joined:
            continue
        if formula_like(joined):
            if paragraph is not None:
                blocks.append(paragraph)
                paragraph = None
            # Lines of one display formula must stay in a single $$ block.
            previous = blocks[-1] if blocks else None
            if (previous is not None and previous["kind"] == "formula"
                    and not tag and float(unit["y0"]) - previous["bottom"] < em * FORMULA_JOIN):
                previous["lines"].append(joined)
                previous["text"] = formula_block(previous["lines"], previous["tag"])
                previous["bottom"] = float(unit["y1"])
                continue
            blocks.append({"kind": "formula", "text": formula_block([joined], tag),
                           "lines": [joined], "tag": tag, "bottom": float(unit["y1"]),
                           "tagged": bool(tag)})
            continue
        text = block_text(unit, em, ink, width, height)
        if paragraph is not None and float(unit["y0"]) - paragraph["bottom"] < em * JOIN_GAP:
            separator = "" if (is_cjk(paragraph["text"][-1:]) and is_cjk(text[:1])) else " "
            paragraph["text"] += separator + text
            paragraph["bottom"] = float(unit["y1"])
            continue
        if paragraph is not None:
            blocks.append(paragraph)
        paragraph = {"kind": "paragraph", "text": text,
                     "y0": float(unit["y0"]), "bottom": float(unit["y1"])}
    if paragraph is not None:
        blocks.append(paragraph)

    body = "\n\n".join(block["text"] for block in blocks).strip()
    blocking = []
    if truncated:
        blocking.append("OCR 结果已截断，请缩小选区后重试。")
    if len(body) > MAX_SOURCE:
        body = body[:MAX_SOURCE]
        blocking.append("转换结果超过 " + str(MAX_SOURCE) + " 字符，已截断，请缩小选区后重试。")
    source = (body + "\n") if body else ""
    for problem in validate(source):
        if problem not in blocking:
            blocking.append(problem)
    notes = []
    if UNCLEAR in source:
        notes.append(u"源文中有辨认不清的位置，已用 " + UNCLEAR + " 保留，请对照原图校正。")
    if any(block["kind"] == "formula" for block in blocks):
        notes.append(u"公式按识别文字原样输出，请对照原图核对结构与编号。")
    return {"markdown": source, "problems": notes, "blocking": blocking,
            "complete": not blocking, "figures": source.count("![图示]"),
            "tables": len(tables), "unclear": source.count(UNCLEAR)}


def formula_problem(source):
    delimiter, depth = "", 0
    for match in FORMULA_TOKENS.finditer(source):
        token = match[0]
        if token.startswith("\\"):
            continue
        if token.startswith("$"):
            if not delimiter:
                delimiter = token
            elif delimiter != token:
                break
            elif depth:
                return "公式中的花括号不匹配。"
            else:
                delimiter = ""
        elif delimiter:
            depth += 1 if token == "{" else -1
            if depth < 0:
                return "公式中的花括号不匹配。"
    if delimiter:
        return "公式块 $$ 未闭合。" if delimiter == "$$" else "行内公式 $ 未闭合。"
    return None


def validate(source):
    """Check that the source is well formed enough to copy and export."""
    if not source.strip():
        return [u"没有可输出的内容。"]
    problems = []
    problem = formula_problem(source)
    if problem:
        problems.append(problem)
    if source.count("<table>") != source.count("</table>"):
        problems.append(u"表格标签 <table> 与 </table> 数量不一致。")
    for match in re.finditer("<table>(.*?)</table>", source, flags=re.S):
        widths = set()
        for row in re.findall("<tr>(.*?)</tr>", match.group(1), flags=re.S):
            merged, count = 0, 0
            for attributes in re.findall("<t[dh]([^>]*)>", row):
                span = re.search('colspan="(\\d+)"', attributes)
                merged += int(span.group(1)) if span else 1
                count += 1
            widths.add(merged if count else -1)
        if -1 in widths:
            problems.append(u"表格存在空行。")
        elif len(widths) > 1:
            problems.append(u"表格各行的列数不一致。")
    numbers = [int(value) for value in re.findall("figure-(\\d+)\\.png", source)]
    if numbers != list(range(1, len(numbers) + 1)):
        problems.append(u"插图编号不连续。")
    return problems


def from_blocks(payload):
    """Build from an already recognised layout; used by tests and by preview tasks."""
    from PIL import Image
    width = int(payload.get("width") or 1000)
    height = int(payload.get("height") or 1000)
    with Image.new("L", (width, height), 255) as blank:
        return build(blank, payload.get("spans") or [], payload.get("figures") or [],
                     bool(payload.get("ocr")))


def screenshot_markdown(data):
    """Recognise a screenshot and compose its Markdown source."""
    from PIL import Image
    import ocr_preview
    with Image.open(io.BytesIO(data), formats=("PNG",)) as image:
        with image.convert("RGB") as sample:
            layout = ocr_preview.recognize_screenshot(sample)
            try:
                from reflow_preview import detected_figures
                figures = detected_figures(sample, layout["spans"])
            except Exception:
                figures = []
            return build(sample, layout["spans"], figures, truncated=layout.get("truncated", False))


def page_markdown(image, spans, figures=None, truncated=False):
    """Entry point used by worker.py for a rendered PDF page or an image file."""
    return build(image, spans, figures, truncated=truncated)


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--screenshot"]:
            limit = 192 * 1024 * 1024
            raw = sys.stdin.buffer.read(limit + 1)
            if len(raw) > limit:
                raise ValueError("screenshot too large")
            print(json.dumps(screenshot_markdown(raw), ensure_ascii=True))
        else:
            print(json.dumps(from_blocks(json.loads(sys.stdin.read().decode("utf-8"))),
                             ensure_ascii=True))
    except Exception:
        sys.exit(1)
