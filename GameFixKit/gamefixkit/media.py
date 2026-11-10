"""受限商品图片读取与 Windows 原生内存缩略图；不写文件或执行子进程。"""

import ctypes
import http.client
import struct
import uuid
import zlib
from urllib.parse import quote, urlsplit

from . import catalog

IMAGE_LIMIT = 8 * 1024 * 1024
_LOAD_LIBRARY_SEARCH_SYSTEM32 = 0x00000800
_PIXEL_FORMAT_32_ARGB = 0x26200A


def image_dimensions(payload):
    if not isinstance(payload, bytes) or len(payload) < 10:
        raise ValueError("图片头无效")
    if payload.startswith(b"\x89PNG\r\n\x1a\n") and len(payload) >= 24 and payload[12:16] == b"IHDR":
        width, height = struct.unpack_from("!II", payload, 16)
    elif payload.startswith((b"GIF87a", b"GIF89a")):
        width, height = struct.unpack_from("<HH", payload, 6)
    elif payload.startswith(b"BM") and len(payload) >= 26:
        header = struct.unpack_from("<I", payload, 14)[0]
        if header == 12:
            width, height = struct.unpack_from("<HH", payload, 18)
        elif header >= 40:
            width, height = struct.unpack_from("<ii", payload, 18)
            height = abs(height)
        else:
            raise ValueError("BMP 图片头无效")
    elif payload.startswith(b"RIFF") and payload[8:12] == b"WEBP":
        if len(payload) < 26 or int.from_bytes(payload[4:8], "little") + 8 != len(payload):
            raise ValueError("WebP 图片长度无效")
        position = 12
        while position + 8 <= len(payload):
            length = int.from_bytes(payload[position + 4:position + 8], "little")
            position += 8 + length + (length & 1)
        if position != len(payload):
            raise ValueError("WebP 图片块不完整")
        kind, length = payload[12:16], int.from_bytes(payload[16:20], "little")
        if kind == b"VP8X" and length == 10:
            width = 1 + int.from_bytes(payload[24:27], "little")
            height = 1 + int.from_bytes(payload[27:30], "little")
        elif kind == b"VP8L" and length >= 5 and payload[20] == 0x2f:
            bits = int.from_bytes(payload[21:25], "little")
            width, height = (bits & 0x3fff) + 1, ((bits >> 14) & 0x3fff) + 1
        elif kind == b"VP8 " and length >= 10 and payload[23:26] == b"\x9d\x01\x2a":
            width, height = (value & 0x3fff for value in struct.unpack_from("<HH", payload, 26))
        else:
            raise ValueError("WebP 图片头无效")
    elif payload.startswith(b"\xff\xd8"):
        position = 2
        width = height = 0
        while position + 4 <= len(payload):
            if payload[position] != 255:
                break
            while position < len(payload) and payload[position] == 255:
                position += 1
            if position >= len(payload):
                break
            marker = payload[position]
            position += 1
            if marker in (0xD9, 0xDA):
                break
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                continue
            if position + 2 > len(payload):
                break
            length = struct.unpack_from("!H", payload, position)[0]
            if length < 2 or position + length > len(payload):
                break
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF) and length >= 8:
                height, width = struct.unpack_from("!HH", payload, position + 3)
                break
            position += length
    else:
        raise ValueError("图片格式不支持")
    if not width or not height or width < 0 or width * height > 20_000_000:
        raise ValueError("图片尺寸超过支持范围（最多 2000 万像素）")
    return width, height


def image_source(url):
    if not isinstance(url, str) or any(ord(char) <= 32 for char in url) or "\\" in url:
        raise ValueError("图片地址无效")
    try:
        parsed = urlsplit(url)
    except ValueError:
        raise ValueError("图片地址无效") from None
    origin = f"{parsed.scheme}://{parsed.netloc.lower()}/"
    if origin not in catalog.GOOFISH_IMAGE_BASE_URLS or not parsed.path or parsed.fragment:
        raise ValueError("图片来源不在允许的官方图片入口中")
    return parsed


def product_images(record):
    item = record.get("商品信息", {}) if isinstance(record, dict) else None
    if not isinstance(item, dict):
        return []
    values = item.get("商品图片列表", [])
    values = list(values[:32]) if isinstance(values, list) else []
    if isinstance(item.get("商品主图链接"), str):
        values.append(item["商品主图链接"])
    urls = []
    for url in values:
        try:
            image_source(url)
        except ValueError:
            continue
        if url not in urls:
            urls.append(url)
    return urls[:32]


def analysis_image(payload):
    """复用原生静态解码，预览与模型使用同一份像素；不携带源图元数据。"""
    ppm = thumbnail_ppm(payload)
    try:
        magic, size, maximum, pixels = ppm.split(b"\n", 3)
        width, height = map(int, size.split())
    except (ValueError, TypeError):
        raise ValueError("图片像素格式无效") from None
    if magic != b"P6" or maximum != b"255" or not 1 <= width <= 512 or not 1 <= height <= 512 or len(pixels) != width * height * 3:
        raise ValueError("图片像素尺寸无效")
    def chunk(kind, data):
        return struct.pack("!I", len(data)) + kind + data + struct.pack("!I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + pixels[row * width * 3:(row + 1) * width * 3] for row in range(height))
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
    return ppm, png


def fetch_image(url):
    parsed = image_source(url)
    path = quote(parsed.path, safe="/%:@-._~!$&'()*+,;=")
    if parsed.query:
        path += "?" + quote(parsed.query, safe="=&%:@-._~!$'()*+,;/")
    connection = http.client.HTTPSConnection(parsed.hostname, timeout=15)
    try:
        connection.request("GET", path, headers={"Accept": "image/jpeg,image/png,image/gif,image/bmp,image/webp", "User-Agent": "GameFixKit"})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("图片读取失败，不跟随重定向")
        if response.getheader("Content-Type", "").split(";", 1)[0].lower() not in {
                "image/jpeg", "image/png", "image/gif", "image/bmp", "image/x-ms-bmp", "image/webp"}:
            raise ValueError("图片格式暂不支持，请查看商品原页")
        length = response.getheader("Content-Length")
        if length is not None and (not length.isdigit() or int(length) > IMAGE_LIMIT):
            raise ValueError("图片超过 8 MB 或响应长度无效")
        payload = response.read(IMAGE_LIMIT + 1)
        if not payload or len(payload) > IMAGE_LIMIT:
            raise ValueError("图片为空或超过 8 MB")
        if length is not None and len(payload) != int(length):
            raise ValueError("图片响应不完整")
        return payload
    finally:
        connection.close()


class _Startup(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint), ("callback", ctypes.c_void_p),
                ("suppress_thread", ctypes.c_int), ("suppress_external_codecs", ctypes.c_int)]


class _Rect(ctypes.Structure):
    _fields_ = [("x", ctypes.c_int), ("y", ctypes.c_int), ("width", ctypes.c_int), ("height", ctypes.c_int)]


class _BitmapData(ctypes.Structure):
    _fields_ = [("width", ctypes.c_uint), ("height", ctypes.c_uint), ("stride", ctypes.c_int),
                ("format", ctypes.c_int), ("scan", ctypes.c_void_p), ("reserved", ctypes.c_size_t)]


def thumbnail_ppm(payload, *, max_size=512):
    if (not isinstance(payload, bytes) or not payload or len(payload) > IMAGE_LIMIT
            or type(max_size) is not int or not 1 <= max_size <= 512):
        raise ValueError("图片内容无效或格式不支持")
    dimensions = image_dimensions(payload)
    if payload.startswith(b"RIFF"):
        return _webp_thumbnail(payload, dimensions, max_size)
    dll = ctypes.WinDLL("gdiplus.dll", winmode=_LOAD_LIBRARY_SEARCH_SYSTEM32)
    stream_dll = ctypes.WinDLL("shlwapi.dll", winmode=_LOAD_LIBRARY_SEARCH_SYSTEM32)
    pointer = ctypes.c_void_p
    def bind(name, args, result=ctypes.c_int):
        function = getattr(dll, name)
        function.argtypes, function.restype = args, result
        return function
    startup = bind("GdiplusStartup", [ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(_Startup), pointer])
    shutdown = bind("GdiplusShutdown", [ctypes.c_size_t], None)
    load = bind("GdipLoadImageFromStream", [pointer, ctypes.POINTER(pointer)])
    size_x = bind("GdipGetImageWidth", [pointer, ctypes.POINTER(ctypes.c_uint)])
    size_y = bind("GdipGetImageHeight", [pointer, ctypes.POINTER(ctypes.c_uint)])
    thumbnail = bind("GdipGetImageThumbnail", [pointer, ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(pointer), pointer, pointer])
    lock = bind("GdipBitmapLockBits", [pointer, ctypes.POINTER(_Rect), ctypes.c_uint, ctypes.c_int, ctypes.POINTER(_BitmapData)])
    unlock = bind("GdipBitmapUnlockBits", [pointer, ctypes.POINTER(_BitmapData)])
    dispose = bind("GdipDisposeImage", [pointer])
    stream_dll.SHCreateMemStream.argtypes = [pointer, ctypes.c_uint]
    stream_dll.SHCreateMemStream.restype = pointer
    token = ctypes.c_size_t()
    image, small = pointer(), pointer()
    stream = None
    locked = False
    data = _BitmapData()
    def check(status):
        if status != 0:
            raise ValueError("Windows 无法解码该图片，请查看商品原页")
    check(startup(ctypes.byref(token), ctypes.byref(_Startup(1, None, 0, 1)), None))
    try:
        buffer = ctypes.create_string_buffer(payload)
        stream = stream_dll.SHCreateMemStream(buffer, len(payload))
        if not stream:
            raise ValueError("无法创建图片内存流")
        check(load(stream, ctypes.byref(image)))
        width, height = ctypes.c_uint(), ctypes.c_uint()
        check(size_x(image, ctypes.byref(width)))
        check(size_y(image, ctypes.byref(height)))
        if not width.value or not height.value or width.value * height.value > 20_000_000:
            raise ValueError("图片尺寸超过支持范围（最多 2000 万像素）")
        ratio = min(1, max_size / width.value, max_size / height.value)
        w, h = max(1, int(width.value * ratio)), max(1, int(height.value * ratio))
        check(thumbnail(image, w, h, ctypes.byref(small), None, None))
        check(lock(small, ctypes.byref(_Rect(0, 0, w, h)), 1, _PIXEL_FORMAT_32_ARGB, ctypes.byref(data)))
        locked = True
        if not data.scan or abs(data.stride) < w * 4:
            raise ValueError("图片像素数据无效")
        pixels = bytearray()
        for row in range(h):
            raw = ctypes.string_at(data.scan + row * data.stride, w * 4)
            for offset in range(0, len(raw), 4):
                blue, green, red, alpha = raw[offset:offset + 4]
                pixels.extend((channel * alpha // 255 + 255 - alpha for channel in (red, green, blue)))
        return f"P6\n{w} {h}\n255\n".encode("ascii") + pixels
    finally:
        if locked:
            unlock(small, ctypes.byref(data))
        for bitmap in (small, image):
            if bitmap:
                dispose(bitmap)
        if stream:
            table = ctypes.cast(stream, ctypes.POINTER(ctypes.POINTER(pointer))).contents
            ctypes.WINFUNCTYPE(ctypes.c_ulong, pointer)(table[2])(stream)
        shutdown(token)


def _webp_thumbnail(payload, dimensions, max_size):
    """固定系统 WebP 解码器；不枚举或加载用户注册的图片插件。"""
    pointer, uint = ctypes.c_void_p, ctypes.c_uint
    objects = []
    def guid(value):
        return ctypes.create_string_buffer(uuid.UUID(value).bytes_le)
    def call(obj, index, types, *args):
        table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(pointer))).contents
        return ctypes.WINFUNCTYPE(ctypes.c_long, pointer, *types)(table[index])(obj, *args)
    def check(status):
        if status < 0:
            raise ValueError("Windows WebP 解码器不可用或图片无效，请查看商品原页")
    def create(dll, clsid, iid):
        factory, result = pointer(), pointer()
        function = dll.DllGetClassObject
        function.argtypes, function.restype = [pointer, pointer, ctypes.POINTER(pointer)], ctypes.c_long
        check(function(guid(clsid), guid("00000001-0000-0000-c000-000000000046"), ctypes.byref(factory)))
        try:
            check(call(factory, 3, [pointer, pointer, ctypes.POINTER(pointer)], None, guid(iid), ctypes.byref(result)))
        finally:
            call(factory, 2, [])
        objects.append(result)
        return result
    ole = ctypes.WinDLL("combase.dll", winmode=_LOAD_LIBRARY_SEARCH_SYSTEM32)
    ole.RoInitialize.argtypes, ole.RoInitialize.restype = [uint], ctypes.c_long
    ole.RoUninitialize.argtypes, ole.RoUninitialize.restype = [], None
    initialized = ole.RoInitialize(1)
    if initialized < 0 and initialized != -2147417850:  # Existing COM apartment can also decode.
        check(initialized)
    try:
        codec = ctypes.WinDLL("mswebp.dll", winmode=_LOAD_LIBRARY_SEARCH_SYSTEM32)
        wic = ctypes.WinDLL("windowscodecs.dll", winmode=_LOAD_LIBRARY_SEARCH_SYSTEM32)
        streams = ctypes.WinDLL("shlwapi.dll", winmode=_LOAD_LIBRARY_SEARCH_SYSTEM32)
        decoder = create(codec, "7693e886-51c9-4070-8419-9f70738ec8fa", "9edde9e7-8dee-47ea-99df-e6faf2ed44bf")
        factory = create(wic, "cacaf262-9370-4615-a13b-9f5539da4c0a", "ec5ec8a9-c395-4314-9c77-54d7a935ff70")
        streams.SHCreateMemStream.argtypes, streams.SHCreateMemStream.restype = [pointer, uint], pointer
        buffer = ctypes.create_string_buffer(payload)
        stream = streams.SHCreateMemStream(buffer, len(payload))
        if not stream:
            raise ValueError("无法创建图片内存流")
        objects.append(stream)
        check(call(decoder, 4, [pointer, uint], stream, 0))
        frame = pointer()
        check(call(decoder, 13, [uint, ctypes.POINTER(pointer)], 0, ctypes.byref(frame)))
        objects.append(frame)
        width, height = uint(), uint()
        check(call(frame, 3, [ctypes.POINTER(uint), ctypes.POINTER(uint)], ctypes.byref(width), ctypes.byref(height)))
        if (width.value, height.value) != dimensions:
            raise ValueError("WebP 图片尺寸不一致")
        ratio = min(1, max_size / width.value, max_size / height.value)
        w, h = max(1, int(width.value * ratio)), max(1, int(height.value * ratio))
        scaler, converter = pointer(), pointer()
        check(call(factory, 11, [ctypes.POINTER(pointer)], ctypes.byref(scaler)))
        objects.append(scaler)
        check(call(scaler, 8, [pointer, uint, uint, uint], frame, w, h, 1))
        check(call(factory, 10, [ctypes.POINTER(pointer)], ctypes.byref(converter)))
        objects.append(converter)
        check(call(converter, 8, [pointer, pointer, uint, pointer, ctypes.c_double, uint], scaler,
                   guid("6fddc324-4e03-4bfe-b185-3d77768dc90f"), 0, None, 0.0, 0))
        raw = (ctypes.c_ubyte * (w * h * 4))()
        check(call(converter, 7, [pointer, uint, uint, pointer], None, w * 4, len(raw), raw))
        pixels = bytearray()
        for offset in range(0, len(raw), 4):
            blue, green, red, alpha = raw[offset:offset + 4]
            pixels.extend(channel * alpha // 255 + 255 - alpha for channel in (red, green, blue))
        return f"P6\n{w} {h}\n255\n".encode("ascii") + pixels
    except (OSError, AttributeError):
        raise ValueError("Windows WebP 解码器不可用，请查看商品原页") from None
    finally:
        for obj in reversed(objects):
            call(obj, 2, [])
        if initialized >= 0:
            ole.RoUninitialize()
