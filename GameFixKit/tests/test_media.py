import base64
import struct
import unittest
import zlib
from unittest.mock import patch

from gamefixkit import media

# Local ffmpeg-generated fixtures; tests need no encoder, network or extra package.
WEBP_RGBA = base64.b64decode('UklGRigAAABXRUJQVlA4TBwAAAAvAUAAEB8Q8y8gKPJ/NAFB0XXLBfwQbsAQ0f8Q')
WEBP_LARGE = base64.b64decode('UklGRjoAAABXRUJQVlA4TC0AAAAv/8N/AAdQlFKUp/8BgUCyv/gIRfQ/4z//+c9//vOf//znP//5z3/+85///F8A')
WEBP_LOSSY = base64.b64decode('UklGRjwAAABXRUJQVlA4IDAAAADQAQCdASoCAAIAAgA0JaACdLoB+AADsAD+8MQL/yC5YXXI1/8gP+QH/ID/+PIAAAA=')


def png(width, height, pixels):
    def chunk(kind, payload):
        return struct.pack('!I', len(payload)) + kind + payload + struct.pack('!I', zlib.crc32(kind + payload))
    rows = b''.join(b'\x00' + pixels[row * width * 4:(row + 1) * width * 4] for row in range(height))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!IIBBBBB', width, height, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


class ProductMediaTests(unittest.TestCase):
    def test_analysis_png_matches_preview_and_strips_source_metadata(self):
        for source in (WEBP_RGBA, png(2, 1, bytes((255, 0, 0, 255, 0, 0, 255, 0)))):
            ppm, encoded = media.analysis_image(source)
            self.assertEqual(media.image_dimensions(encoded), media.image_dimensions(source))
            self.assertEqual(media.thumbnail_ppm(encoded), ppm)
            kinds = []
            position = 8
            while position < len(encoded):
                length = int.from_bytes(encoded[position:position + 4], 'big')
                kinds.append(encoded[position + 4:position + 8])
                position += 12 + length
            self.assertEqual(kinds, [b'IHDR', b'IDAT', b'IEND'])
        source = png(1024, 512, bytes((10, 20, 30, 255)) * (1024 * 512))
        ppm, encoded = media.analysis_image(source)
        self.assertEqual(media.image_dimensions(encoded), (512, 256))
        self.assertLess(len(encoded), 1024 * 1024)

    def test_analysis_image_rejects_corrupt_or_invalid_native_pixels(self):
        with self.assertRaises(ValueError):
            media.analysis_image(b'not an image')
        for ppm in (b'P6\n2 2\n255\n\xff\0\0', b'P6\n513 1\n255\n' + b'x' * (513 * 3)):
            with patch('gamefixkit.media.thumbnail_ppm', return_value=ppm), self.assertRaises(ValueError):
                media.analysis_image(WEBP_RGBA)

    def test_source_rejects_unapproved_hosts_schemes_credentials_and_controls(self):
        self.assertEqual(media.image_source('https://img.alicdn.com/a.jpg').hostname, 'img.alicdn.com')
        self.assertEqual(media.image_source('https://gw.alicdn.com/a.png?size=large').hostname, 'gw.alicdn.com')
        for url in ('http://img.alicdn.com/a.jpg', 'https://img.alicdn.com.evil.test/a.jpg',
                    'https://img.alicdn.com@evil.test/a.jpg', 'https://user@img.alicdn.com/a.jpg',
                    'https://127.0.0.1/a.jpg', 'https://img.alicdn.com:444/a.jpg',
                    'https://img.alicdn.com/a\r\nb.jpg', 'https://img.alicdn.com/a\\b.jpg',
                    'https://[', None):
            with self.subTest(url=url), self.assertRaises(ValueError):
                media.image_source(url)

    @patch('gamefixkit.media.http.client.HTTPSConnection')
    def test_fetch_is_bounded_and_never_sends_cookies_or_follows_redirects(self, connect):
        response = connect.return_value.getresponse.return_value
        response.status = 200
        response.getheader.side_effect = lambda key, default=None: 'image/png' if key == 'Content-Type' else None
        response.read.return_value = b'fixture bytes'
        self.assertEqual(media.fetch_image('https://img.alicdn.com/image.png'), b'fixture bytes')
        connect.assert_called_with('img.alicdn.com', timeout=15)
        headers = connect.return_value.request.call_args.kwargs['headers']
        self.assertNotIn('Cookie', headers)
        self.assertNotIn('Authorization', headers)
        response.read.assert_called_with(media.IMAGE_LIMIT + 1)
        for status in (301, 302, 403, 500):
            response.status = status
            with self.assertRaises(ValueError):
                media.fetch_image('https://img.alicdn.com/image.png')
        self.assertEqual(connect.call_count, 5)
        self.assertEqual(connect.return_value.close.call_count, 5)

    @patch('gamefixkit.media.http.client.HTTPSConnection')
    def test_non_image_oversized_and_empty_responses_are_rejected(self, connect):
        response = connect.return_value.getresponse.return_value
        response.status = 200
        for content_type, length, body in (('text/html', None, b'html'), ('image/png', str(media.IMAGE_LIMIT + 1), b''),
                                           ('image/png', 'invalid', b''), ('image/png', '100', b'short'), ('image/png', None, b''),
                                           ('image/png', None, b'x' * (media.IMAGE_LIMIT + 1))):
            response.getheader.side_effect = lambda key, default=None, c=content_type, n=length: c if key == 'Content-Type' else n
            response.read.return_value = body
            with self.subTest(content_type=content_type, length=length), self.assertRaises(ValueError):
                media.fetch_image('https://gw.alicdn.com/image.png')

    def test_native_decoder_preserves_rgb_alpha_and_aspect_ratio(self):
        opaque = png(2, 1, bytes((255, 0, 0, 255, 0, 0, 255, 255)))
        self.assertEqual(media.thumbnail_ppm(opaque), b'P6\n2 1\n255\n' + bytes((255, 0, 0, 0, 0, 255)))
        transparent = png(1, 1, bytes((255, 0, 0, 0)))
        self.assertEqual(media.thumbnail_ppm(transparent), b'P6\n1 1\n255\n' + bytes((255, 255, 255)))
        large = png(1024, 512, bytes((20, 40, 60, 255)) * (1024 * 512))
        result = media.thumbnail_ppm(large)
        self.assertTrue(result.startswith(b'P6\n512 256\n255\n'))
        self.assertEqual(len(result), len(b'P6\n512 256\n255\n') + 512 * 256 * 3)

    def test_webp_native_decoder_preserves_rgb_alpha_and_scales(self):
        self.assertEqual(media.thumbnail_ppm(WEBP_RGBA), b'P6\n2 2\n255\n' +
                         bytes((255, 0, 0, 0, 0, 255, 255, 255, 255, 255, 127, 127)))
        result = media.thumbnail_ppm(WEBP_LARGE, max_size=48)
        self.assertEqual(result, b'P6\n48 24\n255\n' + bytes((20, 40, 60)) * (48 * 24))
        self.assertTrue(media.thumbnail_ppm(WEBP_LOSSY).startswith(b'P6\n2 2\n255\n'))
        extended = b'VP8X' + struct.pack('<I', 10) + b'\x10\0\0\0\x01\0\0\x01\0\0' + WEBP_RGBA[12:]
        payload = b'RIFF' + struct.pack('<I', 4 + len(extended)) + b'WEBP' + extended
        self.assertEqual(media.image_dimensions(payload), (2, 2))
        self.assertEqual(media.thumbnail_ppm(payload), media.thumbnail_ppm(WEBP_RGBA))

    def test_webp_invalid_or_huge_headers_are_rejected_before_loading_decoder(self):
        huge = b'VP8X' + struct.pack('<I', 10) + b'\0' * 4 + b'\xff' * 6
        huge = b'RIFF' + struct.pack('<I', len(huge) + 4) + b'WEBP' + huge
        for payload in (WEBP_RGBA[:-1], WEBP_RGBA + b'x', huge,
                        WEBP_RGBA[:16] + b'\xff' * 4 + WEBP_RGBA[20:]):
            with self.subTest(payload=payload), patch('gamefixkit.media.ctypes.WinDLL') as load:
                with self.assertRaises(ValueError):
                    media.thumbnail_ppm(payload)
                load.assert_not_called()

    def test_webp_decoder_unavailable_is_an_actionable_error(self):
        original = media.ctypes.WinDLL
        def load(name, **kwargs):
            if name == 'mswebp.dll':
                raise OSError('fixture secret')
            return original(name, **kwargs)
        with patch('gamefixkit.media.ctypes.WinDLL', side_effect=load), self.assertRaises(ValueError) as error:
            media.thumbnail_ppm(WEBP_RGBA)
        self.assertIn('商品原页', str(error.exception))
        self.assertNotIn('secret', str(error.exception))

    @patch('gamefixkit.media.http.client.HTTPSConnection')
    def test_webp_mime_is_accepted_without_relaxing_source_policy(self, connect):
        response = connect.return_value.getresponse.return_value
        response.status = 200
        response.getheader.side_effect = lambda key, default=None: 'image/webp' if key == 'Content-Type' else None
        response.read.return_value = WEBP_RGBA
        self.assertEqual(media.fetch_image('https://img.alicdn.com/a.webp'), WEBP_RGBA)
        self.assertIn('image/webp', connect.return_value.request.call_args.kwargs['headers']['Accept'])
        with self.assertRaises(ValueError):
            media.fetch_image('https://evil.test/a.webp')
        self.assertEqual(connect.call_count, 1)

    def test_thumbnail_size_is_bounded_for_all_formats(self):
        self.assertEqual(media.thumbnail_ppm(png(96, 48, b'\xff\0\0\xff' * (96 * 48)), max_size=48),
                         b'P6\n48 24\n255\n' + b'\xff\0\0' * (48 * 24))
        for limit in (0, 513, True, '48'):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                media.thumbnail_ppm(WEBP_RGBA, max_size=limit)

    def test_native_decoder_keeps_top_down_and_bottom_up_bmp_rows_correct(self):
        top = bytes((0, 0, 255, 0, 255, 0, 0, 0))
        bottom = bytes((255, 0, 0, 255, 255, 255, 0, 0))
        for height, rows in ((2, bottom + top), (-2, top + bottom)):
            payload = struct.pack('<2sIHHI', b'BM', 54 + len(rows), 0, 0, 54)
            payload += struct.pack('<IiiHHIIiiII', 40, 2, height, 1, 24, 0, len(rows), 0, 0, 0, 0) + rows
            self.assertEqual(media.thumbnail_ppm(payload), b'P6\n2 2\n255\n' + bytes((255, 0, 0, 0, 255, 0, 0, 0, 255, 255, 255, 255)))

    def test_oversized_header_is_rejected_before_native_decoder_is_loaded(self):
        payload = b'\x89PNG\r\n\x1a\n' + struct.pack('!I', 13) + b'IHDR' + struct.pack('!II', 100000, 100000)
        with patch('gamefixkit.media.ctypes.WinDLL') as load:
            with self.assertRaises(ValueError):
                media.thumbnail_ppm(payload)
        load.assert_not_called()
        jpeg = b'\xff\xd8\xff\xc0\x00\x0b\x08\x00\x02\x00\x03\x01\x01\x11\x00'
        self.assertEqual(media.image_dimensions(jpeg), (3, 2))

    def test_native_decoder_rejects_unknown_and_corrupt_images(self):
        for payload in (b'', b'html', b'RIFF\x00\x00WEBP', b'\x89PNG\r\n\x1a\ncorrupt'):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                media.thumbnail_ppm(payload)
