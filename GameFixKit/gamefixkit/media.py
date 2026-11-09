"""受限商品图片读取与 Windows 原生内存缩略图；不写文件或执行子进程。"""

import ctypes
import http.client
import struct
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


def fetch_image(url):
    parsed = image_source(url)
    path = quote(parsed.path, safe="/%:@-._~!$&'()*+,;=")
    if parsed.query:
        path += "?" + quote(parsed.query, safe="=&%:@-._~!$'()*+,;/")
    connection = http.client.HTTPSConnection(parsed.hostname, timeout=15)
    try:
        connection.request("GET", path, headers={"Accept": "image/jpeg,image/png,image/gif,image/bmp", "User-Agent": "GameFixKit"})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("图片读取失败，不跟随重定向")
        if response.getheader("Content-Type", "").split(";", 1)[0].lower() not in {
                "image/jpeg", "image/png", "image/gif", "image/bmp", "image/x-ms-bmp"}:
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


def thumbnail_ppm(payload):
    if (not isinstance(payload, bytes) or not payload or len(payload) > IMAGE_LIMIT
            or not payload.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8", b"GIF87a", b"GIF89a", b"BM"))):
        raise ValueError("图片内容无效或格式不支持")
    image_dimensions(payload)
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
        ratio = min(1, 512 / width.value, 512 / height.value)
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
