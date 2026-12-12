import 'dart:convert';

import 'package:dio/dio.dart';

import 'original_protocol.dart';

/// Public catalogue transport only. Never import request headers, parser keys
/// or code from the external directory.
class OriginalRoute {
  static const cacheKey = 'original.route.v7.4501';
  static const endpoint = 'http://appp.dsx.ac/ndsx.php/v7/logs';
  static final bundled = OriginalRoute._({
    'host': endpoint.split('/v7/').first,
    'version': '4.5.1',
    'version_number': '4501',
    'pk_id': OriginalProtocol.packageId,
    'build_time': OriginalProtocol.buildTime,
    'sign_md5': const String.fromEnvironment('ORIGINAL_SIGN_MD5'),
    'apk_length': const String.fromEnvironment('ORIGINAL_APK_LENGTH'),
    'user_agent': 'Dart/3.14 (dart:io)',
  });

  final Map<String, String> _fields;
  OriginalRoute._(this._fields);
  String get url => "${_fields['host']}/v7/logs";
  String get version => _fields['version']!;
  String get build => _fields['build_time']!;
  int get _release =>
      version.split('.').map(int.parse).fold<int>(0, (a, b) => a * 1000 + b);
  int get number => int.parse(_fields['version_number']!);
  String get sign => _fields['sign_md5']!;
  int get length => int.tryParse(_fields['apk_length']!) ?? 0;
  String get userAgent => _fields['user_agent']!;
  late final protocol = OriginalProtocol(
    _fields['build_time']!,
    _fields['pk_id']!,
  );
  String get encoded => jsonEncode(_fields);
  Map<String, String> get headers => {
    'user-agent': userAgent,
    'version': version,
    'version-number': _fields['version_number']!,
    'pk-id': _fields['pk_id']!,
    'build-time': _fields['build_time']!,
    'platform': 'android',
    'platform-version': 'CP21.260306.017.A1 dev-keys',
  };

  static OriginalRoute? restore(String? saved) {
    if (saved == null) return null;
    try {
      return _parse(jsonDecode(saved), bundled);
    } on FormatException {
      return null;
    }
  }

  static OriginalRoute? _parse(Object? ext, OriginalRoute current) {
    if (ext is! Map) return null;
    final fields = <String, String>{};
    for (final key in bundled._fields.keys) {
      final value = ext[key];
      if (value is! String && value is! int) return null;
      fields[key] = value.toString();
    }
    if (!RegExp(
          r'^https?://[a-z0-9][a-z0-9-]{0,61}[a-z0-9]\.dsx\.ac/ndsx\.php$',
        ).hasMatch(fields['host']!) ||
        !RegExp(r'^\d{1,3}\.\d{1,3}\.\d{1,3}$').hasMatch(fields['version']!) ||
        !RegExp(r'^\d{4,8}$').hasMatch(fields['version_number']!) ||
        fields['pk_id']!.length > 128 ||
        !RegExp(r'^[a-zA-Z]\w*(?:\.[a-zA-Z]\w*)+$')
            .hasMatch(fields['pk_id']!) ||
        !RegExp(r'^\d{13}$').hasMatch(fields['build_time']!) ||
        !RegExp(r'^[a-fA-F0-9]{32}$').hasMatch(fields['sign_md5']!) ||
        !RegExp(r'^[1-9]\d{5,8}$').hasMatch(fields['apk_length']!) ||
        !RegExp(r'^Dart/\d{1,2}\.\d{1,2}(?:\.\d{1,3})? \(dart:io\)$')
            .hasMatch(fields['user_agent']!)) {
      return null;
    }
    final route = OriginalRoute._(fields);
    if (route.number < current.number ||
        route._release < current._release ||
        route.build.compareTo(current.build) < 0 ||
        (route.number == current.number &&
            route.url == current.url &&
            route.build == current.build) ||
        (current.url.startsWith('https:') && route.url.startsWith('http:'))) {
      return null;
    }
    return route;
  }

  List<OriginalRoute> candidates(String text) {
    if (text.length > 512 * 1024) throw const FormatException('配置过大');
    final directory = jsonDecode(text);
    if (directory is! Map) throw const FormatException('需要 JSON 对象');
    final routes = <String, OriginalRoute>{};
    void add(Object? item) {
      final parsed = _parse(item, this);
      if (parsed != null) routes[parsed.encoded] = parsed;
    }

    if (directory['sites'] is List) {
      for (final site in directory['sites'] as List) {
        if (site is Map && site['api'] == 'csp_AppV7' && site['key'] == '师兄') {
          add(site['ext']);
        }
      }
    } else if (directory['api'] == 'csp_AppV7' && directory['key'] == '师兄') {
      add(directory['ext']);
    } else {
      add(directory);
    }
    final sorted = routes.values.toList()
      ..sort((a, b) {
        final order = b.number.compareTo(a.number);
        return order == 0 ? b.build.compareTo(a.build) : order;
      });
    return sorted.take(3).toList();
  }

  Future<List<OriginalRoute>> discover(Dio client, CancelToken cancel) async {
    final response = await client.get<String>(
      'https://raw.githubusercontent.com/qist/tvbox/master/dianshi.json',
      cancelToken: cancel,
      options: Options(
        responseType: ResponseType.plain,
        followRedirects: false,
        connectTimeout: const Duration(seconds: 4),
        receiveTimeout: const Duration(seconds: 4),
      ),
      onReceiveProgress: (count, _) {
        if (count > 512 * 1024) cancel.cancel();
      },
    );
    return candidates(response.data ?? '');
  }
}
