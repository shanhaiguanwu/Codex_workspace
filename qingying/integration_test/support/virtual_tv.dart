import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:media_kit/media_kit.dart';
import 'package:xml/xml.dart';
import 'package:qingying/platform/dlna.dart';

/// Local renderer with an actual decoder; no external account or TV is used.
class VirtualTv {
  final Player player;
  VirtualTv(this.player);
  late HttpServer server;
  late RawDatagramSocket socket;
  StreamSubscription? httpSub, udpSub;
  final commands = <String>[];
  String uri = '';
  int searches = 0;
  String get transport => uri.isEmpty || player.state.completed
      ? 'STOPPED'
      : player.state.playing
      ? 'PLAYING'
      : 'PAUSED_PLAYBACK';
  String time(Duration d) =>
      '${d.inHours.toString().padLeft(2, '0')}:${(d.inMinutes % 60).toString().padLeft(2, '0')}:${(d.inSeconds % 60).toString().padLeft(2, '0')}';

  Future<void> start() async {
    server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    httpSub = server.listen(_request);
    socket = await RawDatagramSocket.bind(
      InternetAddress.anyIPv4,
      1900,
      reuseAddress: true,
    );
    socket.joinMulticast(InternetAddress('239.255.255.250'));
    udpSub = socket.listen((event) {
      if (event != RawSocketEvent.read) return;
      final packet = socket.receive();
      if (packet == null || !utf8.decode(packet.data).startsWith('M-SEARCH')) {
        return;
      }
      searches++;
      final reply = utf8.encode(
        'HTTP/1.1 200 OK\r\nLOCATION: http://127.0.0.1:${server.port}/device.xml\r\nST: urn:schemas-upnp-org:device:MediaRenderer:1\r\n\r\n',
      );
      socket.send(reply, packet.address, packet.port);
      socket.send(reply, packet.address, packet.port);
    });
  }

  Future<void> _request(HttpRequest request) async {
    request.response.headers.contentType = ContentType(
      'text',
      'xml',
      charset: 'utf-8',
    );
    if (request.uri.path == '/device.xml') {
      request.response.write(
        '''<root xmlns="urn:schemas-upnp-org:device-1-0"><URLBase>http://127.0.0.1:${server.port}/tv/</URLBase><device><deviceType>urn:schemas-upnp-org:device:MediaRenderer:1</deviceType><friendlyName>清影虚拟电视</friendlyName><serviceList><service><serviceType>urn:schemas-upnp-org:service:AVTransport:2</serviceType><controlURL>control</controlURL></service></serviceList></device></root>''',
      );
      await request.response.close();
      return;
    }
    final action = (request.headers.value('soapaction') ?? '')
        .replaceAll('"', '')
        .split('#')
        .last;
    final xml = XmlDocument.parse(await utf8.decoder.bind(request).join());
    String value(String name) =>
        xml.descendants
            .whereType<XmlElement>()
            .where((e) => e.name.local == name)
            .firstOrNull
            ?.innerText ??
        '';
    commands.add(action);
    var values = <String, String>{};
    try {
      switch (action) {
        case 'SetAVTransportURI':
          uri = value('CurrentURI');
          await player.open(Media(uri), play: false);
        case 'Play':
          await player.play();
        case 'Pause':
          await player.pause();
        case 'Stop':
          await player.stop();
          uri = '';
        case 'Seek':
          await player.seek(DlnaClient.parseTime(value('Target')));
        case 'GetPositionInfo':
          values = {
            'Track': '1',
            'TrackDuration': time(player.state.duration),
            'RelTime': time(player.state.position),
            'TrackURI': uri,
          };
        case 'GetTransportInfo':
          values = {
            'CurrentTransportState': transport,
            'CurrentTransportStatus': 'OK',
            'CurrentSpeed': '1',
          };
        default:
          throw const FormatException('Unsupported action');
      }
      String escape(String v) => XmlText(v).toString();
      request.response.write(
        '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body><u:${action}Response xmlns:u="urn:schemas-upnp-org:service:AVTransport:2">${values.entries.map((e) => '<${e.key}>${escape(e.value)}</${e.key}>').join()}</u:${action}Response></s:Body></s:Envelope>',
      );
    } catch (_) {
      request.response.statusCode = 500;
      request.response.write(
        '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body><s:Fault><faultstring>Renderer failed</faultstring></s:Fault></s:Body></s:Envelope>',
      );
    }
    await request.response.close();
  }

  Future<void> dispose() async {
    await udpSub?.cancel();
    socket.close();
    await httpSub?.cancel();
    await server.close(force: true);
    await player.dispose();
  }
}
