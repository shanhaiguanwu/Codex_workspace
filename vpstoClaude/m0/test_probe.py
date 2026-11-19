import ipaddress
import struct
import unittest

from probe import COOKIE, stun_reply


class StunTest(unittest.TestCase):
    def test_xor_mapped_address(self):
        transaction = bytes(range(12))
        request = b"\x00\x01\x00\x00" + COOKIE + transaction
        for source, family in [("192.0.2.50", 1), ("2001:db8::50", 2)]:
            with self.subTest(source=source):
                reply = stun_reply(request, (source, 49152))
                self.assertEqual(reply[:2], b"\x01\x01")
                self.assertEqual(reply[4:20], COOKIE + transaction)
                attribute, size, reserved, address_family, port = struct.unpack("!HHBBH", reply[20:28])
                mapped = bytes(a ^ b for a, b in zip(reply[28:], request[4:20]))
                self.assertEqual((attribute, reserved, address_family, port ^ 0x2112), (0x20, 0, family, 49152))
                self.assertEqual(size, len(mapped) + 4)
                self.assertEqual(ipaddress.ip_address(mapped), ipaddress.ip_address(source))

    def test_rejects_truncated_or_non_stun_payload(self):
        source = ("192.0.2.50", 49152)
        self.assertIsNone(stun_reply(b"M0:R01:udp:42\n", source))
        request = b"\x00\x01\x00\x04" + COOKIE + bytes(12)
        self.assertIsNone(stun_reply(request, source))


if __name__ == "__main__":
    unittest.main()
