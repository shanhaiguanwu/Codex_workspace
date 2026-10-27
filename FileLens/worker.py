"""Local worker: content detection and bounded first-frame/page rendering."""
import base64
import io
import json
import math
import os
import sys
import warnings

MAX_IMAGE = 50 * 1024 * 1024
MAX_PDF = 100 * 1024 * 1024
MAX_PIXELS = 40_000_000

def run(request):
    path = request["path"]
    page_number = int(request.get("page", 0))
    result = {"engine": "不可用", "preview": "", "page": 0, "pages": 0}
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
        try:
            from magika import Magika
            prediction = Magika().identify_stream(stream)
            output = prediction.output
            result.update(engine="Magika", label=str(output.label),
                          description=str(output.description), mime=str(output.mime_type),
                          extensions=list(output.extensions or []))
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
            from PIL import Image
            Image.MAX_IMAGE_PIXELS = MAX_PIXELS
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(stream) as image:
                    if image.format not in ("PNG", "JPEG", "GIF", "WEBP") or image.width * image.height > MAX_PIXELS:
                        raise ValueError("图片类型或尺寸不受支持")
                    image.seek(0)
                    image.thumbnail((1600, 1600))
                    out = io.BytesIO()
                    image.save(out, format="PNG")
                    result["preview"] = base64.b64encode(out.getvalue()).decode("ascii")
        elif kind == "pdf":
            if size > MAX_PDF:
                result["message"] = "PDF 超过 100 MiB，无法预览。"
                return result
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
                    scale = min(2.0, 1600.0 / max(width, height))
                    bitmap = page.render(scale=scale, draw_annots=False)
                    try:
                        out = io.BytesIO()
                        bitmap.to_pil().save(out, format="PNG")
                        result["preview"] = base64.b64encode(out.getvalue()).decode("ascii")
                    finally:
                        bitmap.close()
                finally:
                    page.close()
                result["page"], result["pages"] = page_number, count
            finally:
                doc.close()
        if os.fstat(stream.fileno()).st_size != size:
            raise ValueError("文件读取期间发生变化")
    return result

if __name__ == "__main__":
    try:
        print(json.dumps(run(json.load(sys.stdin)), ensure_ascii=True))
    except Exception as exc:
        print(json.dumps({"error": "无法预览：文件损坏、加密、不受支持或缺少渲染依赖。", "detail": type(exc).__name__}, ensure_ascii=True))
