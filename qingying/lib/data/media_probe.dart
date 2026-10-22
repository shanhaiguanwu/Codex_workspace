import 'dart:async';
import 'dart:convert';
import 'dart:io';

import '../domain/models.dart';

class MediaAccessException extends FormatException {
  final int statusCode;
  final bool regionRestricted;
  MediaAccessException(this.statusCode, {this.regionRestricted = false})
    : super(
        regionRestricted
            ? '媒体服务限制当前地区播放，请使用其他线路'
            : '媒体服务器拒绝播放（HTTP $statusCode），请切换线路',
      );
}

/// Checks a small part of the actual media, not just the parser response.
class MediaProbe {
  static Future<Episode> check(Episode episode) async {
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 8);
    try {
      final uri = await _playlist(
        client,
        Uri.parse(episode.url),
        episode.headers,
        0,
      );
      return Episode(episode.name, uri.toString(), episode.headers);
    } on HandshakeException {
      throw const FormatException('媒体服务器证书校验失败，请切换线路');
    } on TimeoutException {
      throw const FormatException('媒体服务器响应超时，请重试或切换线路');
    } on SocketException {
      throw const FormatException('无法连接媒体服务器，请重试或切换线路');
    } finally {
      client.close(force: true);
    }
  }

  static void _validate(List<int> bytes) {
    if (bytes.isEmpty) throw const FormatException('媒体服务器返回空内容，请切换线路');
    final prefix = utf8
        .decode(bytes.take(128).toList(), allowMalformed: true)
        .trimLeft()
        .toLowerCase();
    if (prefix.startsWith('<!doctype') || prefix.startsWith('<html')) {
      throw const FormatException('媒体地址返回了网页，请切换线路');
    }
  }

  static Future<(Uri, List<int>)> _read(
    HttpClient client,
    Uri uri,
    Map<String, String> headers,
    int limit,
  ) async {
    final request = await client
        .getUrl(uri)
        .timeout(const Duration(seconds: 8));
    headers.forEach(request.headers.set);
    request.headers.set(HttpHeaders.rangeHeader, 'bytes=0-${limit - 1}');
    final response = await request.close().timeout(const Duration(seconds: 8));
    if (response.statusCode != 200 && response.statusCode != 206) {
      final errorBytes = <int>[];
      try {
        await for (final chunk in response.timeout(
          const Duration(seconds: 8),
        )) {
          errorBytes.addAll(chunk.take(2048 - errorBytes.length));
          if (errorBytes.length >= 2048) break;
        }
      } catch (_) {
        // Keep the status if the optional error body cannot be read completely.
      }
      final body = utf8.decode(errorBytes, allowMalformed: true).toLowerCase();
      throw MediaAccessException(
        response.statusCode,
        regionRestricted:
            response.statusCode == 403 &&
            (body.contains('the region has been denied') ||
                body.contains('not available in your region')),
      );
    }
    var finalUri = uri;
    for (final redirect in response.redirects) {
      finalUri = finalUri.resolveUri(redirect.location);
    }
    final bytes = <int>[];
    await for (final chunk in response.timeout(const Duration(seconds: 8))) {
      bytes.addAll(chunk.take(limit - bytes.length));
      if (bytes.length >= limit) break;
    }
    _validate(bytes);
    return (finalUri, bytes);
  }

  static Future<Uri> _playlist(
    HttpClient client,
    Uri uri,
    Map<String, String> headers,
    int depth,
  ) async {
    if (depth > 3) throw const FormatException('媒体清单嵌套异常，请切换线路');
    final result = await _read(
      client,
      uri,
      headers,
      uri.path.toLowerCase().endsWith('.mp4') ? 4096 : 2 * 1024 * 1024,
    );
    final text = utf8.decode(result.$2, allowMalformed: true).trimLeft();
    if (!text.startsWith('#EXTM3U')) return result.$1;
    final rows = text.split(RegExp(r'[\r\n]+')).map((v) => v.trim()).toList();
    final media = rows
        .where((v) => v.isNotEmpty && !v.startsWith('#'))
        .toList();
    if (media.isEmpty) throw const FormatException('媒体清单没有视频分片，请切换线路');
    if (text.contains('#EXT-X-STREAM-INF')) {
      await _playlist(
        client,
        result.$1.resolve(media.first),
        headers,
        depth + 1,
      );
      return result.$1;
    }
    if (!text.contains('#EXT-X-ENDLIST')) {
      throw const FormatException('当前版本仅支持点播影片');
    }
    // A successful first segment may only be a bumper. Also sample the middle.
    for (final segment in {media.first, media[media.length ~/ 2]}) {
      await _read(client, result.$1.resolve(segment), headers, 2048);
    }
    return result.$1;
  }
}
