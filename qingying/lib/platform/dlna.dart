import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:xml/xml.dart';

import 'native_bridge.dart';

class CastDevice {
  final String name, controlUrl, serviceType;
  const CastDevice(this.name, this.controlUrl, this.serviceType);
}

class DlnaClient {
  final HttpClient http = HttpClient()
    ..connectionTimeout = const Duration(seconds: 6);
  String _value(XmlElement element, String name) =>
      element.descendants
          .whereType<XmlElement>()
          .where((e) => e.name.local == name)
          .map((e) => e.innerText)
          .firstOrNull ??
      '';
  Future<List<CastDevice>> discover() async {
    if (!NativeBridge.isWindows) {
      await NativeBridge.invoke<void>('multicast', {'enabled': true});
    }
    final socket = await RawDatagramSocket.bind(InternetAddress.anyIPv4, 0);
    final locations = <String>{};
    final devices = <String, CastDevice>{};
    final sub = socket.listen((event) {
      if (event == RawSocketEvent.read) {
        final d = socket.receive();
        if (d != null) {
          final text = latin1.decode(d.data);
          final match = RegExp(
            r'^location:\s*(.+)$',
            caseSensitive: false,
            multiLine: true,
          ).firstMatch(text);
          if (match != null) locations.add(match[1]!.trim());
        }
      }
    });
    const request =
        'M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: "ssdp:discover"\r\nMX: 2\r\nST: urn:schemas-upnp-org:device:MediaRenderer:1\r\n\r\n';
    try {
      for (var i = 0; i < 3; i++) {
        socket.send(
          utf8.encode(request),
          InternetAddress('239.255.255.250'),
          1900,
        );
        await Future<void>.delayed(const Duration(seconds: 1));
      }
      await Future<void>.delayed(const Duration(seconds: 2));
      await Future.wait(
        locations.take(30).map((url) async {
          try {
            final uri = Uri.parse(url);
            final req = await http.getUrl(uri);
            final response = await req.close().timeout(
              const Duration(seconds: 6),
            );
            final xml = XmlDocument.parse(
              await response.transform(utf8.decoder).join(),
            );
            final device = xml.descendants
                .whereType<XmlElement>()
                .where((e) => e.name.local == 'device')
                .firstOrNull;
            if (device == null) return;
            final service = device.descendants
                .whereType<XmlElement>()
                .where(
                  (e) =>
                      e.name.local == 'service' &&
                      _value(e, 'serviceType').contains('AVTransport'),
                )
                .firstOrNull;
            if (service == null) return;
            final type = _value(service, 'serviceType');
            final control = _value(service, 'controlURL');
            final base = xml.descendants
                .whereType<XmlElement>()
                .where((e) => e.name.local == 'URLBase')
                .firstOrNull
                ?.innerText;
            final absolute = Uri.parse(base?.isNotEmpty == true ? base! : url)
                .resolve(control)
                .toString();
            devices[absolute] = CastDevice(
              _value(device, 'friendlyName'),
              absolute,
              type,
            );
          } catch (_) {}
        }),
      );
      return devices.values.toList();
    } finally {
      await sub.cancel();
      socket.close();
      if (!NativeBridge.isWindows) {
        await NativeBridge.invoke<void>('multicast', {'enabled': false});
      }
    }
  }

  String escape(String s) => s
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;');
  Future<Map<String, String>> query(
    CastDevice device,
    String action,
    Map<String, String> arguments,
  ) async {
    final body =
        '<?xml version="1.0" encoding="utf-8"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body><u:$action xmlns:u="${device.serviceType}"><InstanceID>0</InstanceID>${arguments.entries.map((e) => '<${e.key}>${escape(e.value)}</${e.key}>').join()}</u:$action></s:Body></s:Envelope>';
    final req = await http.postUrl(Uri.parse(device.controlUrl));
    req.headers.set(HttpHeaders.contentTypeHeader, 'text/xml; charset="utf-8"');
    req.headers.set('SOAPACTION', '"${device.serviceType}#$action"');
    req.write(body);
    final response = await req.close().timeout(const Duration(seconds: 10));
    final text = await response.transform(utf8.decoder).join();
    if (response.statusCode >= 400) {
      throw HttpException(
        '设备拒绝操作：${response.statusCode} ${text.replaceAll(RegExp(r'<[^>]+>'), ' ').trim().substring(0, text.replaceAll(RegExp(r'<[^>]+>'), ' ').trim().length.clamp(0, 120))}',
      );
    }
    final document = XmlDocument.parse(text);
    if (document.descendants.whereType<XmlElement>().any(
      (e) => e.name.local == 'Fault',
    )) {
      throw const HttpException('设备无法完成操作');
    }
    return {
      for (final e in document.descendants.whereType<XmlElement>())
        if (e.childElements.isEmpty) e.name.local: e.innerText,
    };
  }

  Future<void> action(
    CastDevice device,
    String action,
    Map<String, String> arguments,
  ) async {
    await query(device, action, arguments);
  }

  static Duration parseTime(String? value) {
    final parts = (value ?? '').split(':');
    if (parts.length != 3) return Duration.zero;
    return Duration(
      milliseconds:
          ((double.tryParse(parts[0]) ?? 0) * 3600000 +
                  (double.tryParse(parts[1]) ?? 0) * 60000 +
                  (double.tryParse(parts[2]) ?? 0) * 1000)
              .round(),
    );
  }

  Future<void> seek(
    CastDevice device,
    Duration position,
  ) => action(device, 'Seek', {
    'Unit': 'REL_TIME',
    'Target':
        '${position.inHours.toString().padLeft(2, '0')}:${(position.inMinutes % 60).toString().padLeft(2, '0')}:${(position.inSeconds % 60).toString().padLeft(2, '0')}',
  });

  Future<Map<String, String>> position(CastDevice device) =>
      query(device, 'GetPositionInfo', {});
  Future<Map<String, String>> transport(CastDevice device) =>
      query(device, 'GetTransportInfo', {});

  Future<void> play(
    CastDevice device,
    String url,
    String title, {
    Duration start = Duration.zero,
  }) async {
    final metadata =
        '<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/"><item id="0" parentID="0" restricted="1"><dc:title>${escape(title)}</dc:title><upnp:class>object.item.videoItem</upnp:class><res protocolInfo="http-get:*:video/*:*">${escape(url)}</res></item></DIDL-Lite>';
    await action(device, 'SetAVTransportURI', {
      'CurrentURI': url,
      'CurrentURIMetaData': metadata,
    });
    await action(device, 'Play', {'Speed': '1'});
    if (start > Duration.zero) await seek(device, start);
  }

  void dispose() => http.close(force: true);
}
