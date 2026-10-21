import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:qingying/platform/dlna.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('DLNA 实际 SSDP 发现、描述解析与播放控制', (tester) async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    final commands = <String>[];
    final serverSub = server.listen((request) async {
      if (request.uri.path == '/device.xml') {
        request.response.headers.contentType = ContentType(
          'text',
          'xml',
          charset: 'utf-8',
        );
        request.response.write('''<?xml version="1.0"?>
<root xmlns="urn:schemas-upnp-org:device-1-0">
<URLBase>http://127.0.0.1:${server.port}/renderer/</URLBase>
<device><deviceType>urn:schemas-upnp-org:device:MediaRenderer:1</deviceType>
<friendlyName>验收虚拟电视</friendlyName><serviceList><service>
<serviceType>urn:schemas-upnp-org:service:AVTransport:2</serviceType>
<controlURL>control</controlURL></service></serviceList></device></root>''');
      } else if (request.uri.path == '/renderer/control') {
        final body = await utf8.decoder.bind(request).join();
        commands.add(request.headers.value('soapaction') ?? '');
        expect(body, contains('<InstanceID>0</InstanceID>'));
        if (commands.length == 1) {
          expect(body, contains('a=1&amp;b=2'));
          expect(body, contains('验收 &amp;amp; 视频'));
        }
        request.response.headers.contentType = ContentType(
          'text',
          'xml',
          charset: 'utf-8',
        );
        request.response.write(
          '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body/></s:Envelope>',
        );
      } else {
        request.response.statusCode = 404;
      }
      await request.response.close();
    });
    final responder = await RawDatagramSocket.bind(
      InternetAddress.anyIPv4,
      1900,
      reuseAddress: true,
    );
    responder.joinMulticast(InternetAddress('239.255.255.250'));
    var requests = 0;
    final udpSub = responder.listen((event) {
      if (event != RawSocketEvent.read) {
        return;
      }
      final datagram = responder.receive();
      if (datagram == null ||
          !utf8.decode(datagram.data).startsWith('M-SEARCH')) {
        return;
      }
      requests++;
      final response = utf8.encode(
        'HTTP/1.1 200 OK\r\nLOCATION: http://127.0.0.1:${server.port}/device.xml\r\nST: urn:schemas-upnp-org:device:MediaRenderer:1\r\n\r\n',
      );
      responder.send(response, datagram.address, datagram.port);
      responder.send(response, datagram.address, datagram.port);
    });
    final client = DlnaClient();
    try {
      final devices = await tester.runAsync(client.discover);
      expect(requests, greaterThan(0), reason: '需实际收到 SSDP 组播请求');
      expect(devices, hasLength(1), reason: '重复响应应去重');
      expect(devices!.single.name, '验收虚拟电视');
      expect(
        devices.single.controlUrl,
        'http://127.0.0.1:${server.port}/renderer/control',
      );
      await tester.runAsync(() async {
        await client.play(
          devices.single,
          'https://example.test/video.m3u8?a=1&b=2',
          '验收 & 视频',
        );
        await client.action(devices.single, 'Pause', {});
        await client.action(devices.single, 'Stop', {});
      });
      expect(commands.map((v) => v.split('#').last), [
        'SetAVTransportURI"',
        'Play"',
        'Pause"',
        'Stop"',
      ]);
    } finally {
      client.dispose();
      await udpSub.cancel();
      responder.close();
      await serverSub.cancel();
      await server.close(force: true);
    }
  }, timeout: const Timeout(Duration(minutes: 1)));
}
