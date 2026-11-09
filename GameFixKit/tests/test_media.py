import struct
import unittest
import zlib
from unittest.mock import patch

from gamefixkit import media


def png(width, height, pixels):
    def chunk(kind, payload):
        return struct.pack('!I', len(payload)) + kind + payload + struct.pack('!I', zlib.crc32(kind + payload))
    rows = b''.join(b'\x00' + pixels[row * width * 4:(row + 1) * width * 4] for row in range(height))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!IIBBBBB', width, height, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


class ProductMediaTests(unittest.TestCase):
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
