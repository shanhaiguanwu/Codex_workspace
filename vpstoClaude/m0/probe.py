"""M0 traffic generator and receiver. Logs observations as UTC JSON Lines."""

import argparse
from datetime import datetime, timezone
import ipaddress
import json
import re
import secrets
import socket
import socketserver
import struct
import sys
import threading
import time


COOKIE = bytes.fromhex("2112a442")
MARKER = re.compile(rb"M0:[A-Za-z0-9_-]{1,40}:(tcp-old|tcp-new|udp):[0-9]{1,12}\n")


def log(event, **fields):
    print(json.dumps({"utc": datetime.now(timezone.utc).isoformat(), "event": event, **fields}), flush=True)


def stun_reply(request, source):
    if len(request) < 20 or request[:2] != b"\x00\x01" or request[4:8] != COOKIE:
        return None
    length = int.from_bytes(request[2:4], "big")
    if length % 4 or len(request) != 20 + length:
        return None
    address = ipaddress.ip_address(source[0].split("%")[0])
    mask = request[4:20]
    mapped = bytes(a ^ b for a, b in zip(address.packed, mask))
    value = struct.pack("!BBH", 0, 1 if address.version == 4 else 2, source[1] ^ 0x2112) + mapped
    attr = struct.pack("!HH", 0x0020, len(value)) + value
    return struct.pack("!HH", 0x0101, len(attr)) + mask + attr


class TcpHandler(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(60)
        try:
            for line in iter(lambda: self.rfile.readline(128), b""):
                if not MARKER.fullmatch(line):
                    return
                log("received", protocol="tcp", source=self.client_address[:2], marker=line.decode().strip())
        except OSError:
            pass


class UdpHandler(socketserver.BaseRequestHandler):
    def handle(self):
        packet, listener = self.request
        if MARKER.fullmatch(packet):
            log("received", protocol="udp", source=self.client_address[:2], marker=packet.decode().strip())
            return
        reply = stun_reply(packet, self.client_address)
        if reply:
            log("received", protocol="stun", source=self.client_address[:2], transaction=packet[8:20].hex())
            listener.sendto(reply, self.client_address)


def listen(address, port, family):
    class TcpServer(socketserver.ThreadingTCPServer):
        address_family = family
        daemon_threads = True

    class UdpServer(socketserver.UDPServer):
        address_family = family

    with TcpServer((address, port), TcpHandler) as tcp, UdpServer((address, port), UdpHandler) as udp:
        threading.Thread(target=tcp.serve_forever, daemon=True).start()
        log("listening", address=address, port=port)
        try:
            udp.serve_forever()
        finally:
            tcp.shutdown()


def send(args, family):
    peer = (args.address, args.port)
    kind = args.kind
    socket_type = socket.SOCK_DGRAM if kind in {"stun", "udp"} else socket.SOCK_STREAM
    with socket.socket(family, socket_type) as stream:
        stream.settimeout(1)
        if args.source_port:
            stream.bind(("0.0.0.0" if family == socket.AF_INET else "::", args.source_port))
        if kind == "tcp-old":
            stream.connect(peer)
            log("connection-established", kind=kind, peer=peer, local=stream.getsockname()[:2])
        for seq in range(1, (args.count or 999_999_999_999) + 1):
            marker = f"M0:{args.round}:{kind}:{seq}\n".encode("ascii")
            fields = {"round": args.round, "kind": kind, "sequence": seq, "peer": peer}
            if kind == "stun":
                transaction = secrets.token_bytes(12)
                fields["transaction"] = transaction.hex()
            if kind == "dns":
                fields["name"] = f"{args.round}-{secrets.token_hex(4)}-{seq}.{args.suffix.rstrip('.')}."
            log("attempt", **fields)
            try:
                if kind == "tcp-old":
                    stream.sendall(marker)
                elif kind == "tcp-new":
                    with socket.socket(family, socket_type) as connection:
                        connection.settimeout(1)
                        connection.connect(peer)
                        connection.sendall(marker)
                elif kind == "udp":
                    stream.sendto(marker, peer)
                elif kind == "stun":
                    stream.sendto(b"\x00\x01\x00\x00" + COOKIE + transaction, peer)
                    reply, sender = stream.recvfrom(512)
                    if reply[:2] != b"\x01\x01" or reply[4:20] != COOKIE + transaction:
                        raise ValueError("unexpected STUN response")
                    log("response", **fields, source=sender[:2])
                else:
                    records = socket.getaddrinfo(fields["name"], None, family)
                    log("response", **fields, answers=sorted({record[4][0] for record in records}))
                log("call-returned", **fields)
            except (OSError, ValueError) as error:
                log("call-error", **fields, detail=str(error))
            if seq != args.count:
                time.sleep(args.interval)


def main():
    def port_number(value):
        port = int(value)
        if not 1 <= port <= 65535:
            raise argparse.ArgumentTypeError("port must be from 1 to 65535")
        return port

    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    receiver = commands.add_parser("listen")
    sender = commands.add_parser("send")
    for command in (receiver, sender):
        command.add_argument("address", type=ipaddress.ip_address)
        command.add_argument("port", type=port_number, metavar="PORT")
    sender.add_argument("kind", choices=("tcp-old", "tcp-new", "udp", "stun", "dns"))
    sender.add_argument("round", help="1–40 ASCII letters, digits, underscores or hyphens")
    sender.add_argument("--count", type=int, default=0, help="0 keeps generating traffic")
    sender.add_argument("--interval", type=float, default=1)
    sender.add_argument("--suffix", help="controlled DNS suffix, required for dns")
    sender.add_argument("--source-port", type=port_number, help="fixed source port for an endpoint UDP control")
    args = parser.parse_args()
    family = socket.AF_INET if args.address.version == 4 else socket.AF_INET6
    args.address = str(args.address)
    try:
        if args.command == "listen":
            listen(args.address, args.port, family)
        else:
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", args.round) or not 0 <= args.count < 10**12:
                parser.error("invalid round or count")
            if not 0.05 <= args.interval <= 3600:
                parser.error("interval must be between 0.05 and 3600 seconds")
            if args.kind == "dns" and not args.suffix:
                parser.error("dns requires --suffix")
            if args.source_port and args.kind != "udp":
                parser.error("--source-port requires udp")
            send(args, family)
    except KeyboardInterrupt:
        return 0
    except OSError as error:
        log("error", detail=str(error))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
