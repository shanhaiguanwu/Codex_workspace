import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:encrypt/encrypt.dart' as crypto;
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';

/// Desktop downloads run while the app is open. Interrupted jobs are paused.
class DesktopDownloads {
  static final instance = DesktopDownloads();
  final Directory? directory;
  DesktopDownloads({this.directory});
  final Dio _dio = Dio(
    BaseOptions(
      connectTimeout: const Duration(seconds: 20),
      receiveTimeout: const Duration(seconds: 60),
    ),
  );
  final _jobs = <Map<String, dynamic>>[];
  final _active = <String, CancelToken>{};
  Future<void>? _loaded;
  Future<void> _writes = Future.value();
  late Directory _root;

  Future<void> _load() async {
    _root =
        directory ??
        Directory(
          p.join((await getApplicationSupportDirectory()).path, 'downloads'),
        );
    await _root.create(recursive: true);
    final file = File(p.join(_root.path, 'tasks.json'));
    if (await file.exists()) {
      final entries = jsonDecode(await file.readAsString()) as List;
      for (final entry in entries) {
        final job = Map<String, dynamic>.from(entry);
        if (!RegExp(r'^\d+$').hasMatch(job['id'].toString())) continue;
        if (job['state'] == 'downloading' || job['state'] == 'queued') {
          job['state'] = 'paused';
        }
        _jobs.add(job);
      }
    }
  }

  Future<void> _save() {
    final data = jsonEncode(_jobs);
    _writes = _writes.catchError((Object _) {}).then((_) async {
      final file = File(p.join(_root.path, 'tasks.json.tmp'));
      await file.writeAsString(data, flush: true);
      await file.rename(p.join(_root.path, 'tasks.json'));
    });
    return _writes;
  }

  Future<Object?> invoke(String method, Map<String, dynamic> args) async {
    await (_loaded ??= _load());
    if (method == 'downloadList') {
      return _jobs
          .map(
            (j) => Map<String, dynamic>.from(j)
              ..remove('headers')
              ..remove('playlist')
              ..remove('url'),
          )
          .toList();
    }
    if (method == 'downloadEnqueue') {
      final uri = Uri.parse(args['url'] as String);
      if (uri.scheme != 'http' && uri.scheme != 'https') {
        throw const FormatException('仅支持 HTTP/HTTPS 点播缓存');
      }
      final job = <String, dynamic>{
        ...args,
        'id': DateTime.now().microsecondsSinceEpoch.toString(),
        'state': 'queued',
        'bytes': 0,
        'total': 0,
      };
      _jobs.add(job);
      await _save();
      unawaited(_run(job));
      return null;
    }
    final job = _jobs.firstWhere((j) => j['id'] == args['id']);
    final id = job['id'] as String;
    switch (args['action']) {
      case 'pause':
        job['state'] = 'paused';
        _active[id]?.cancel();
      case 'remove':
        job['state'] = 'removed';
        _active[id]?.cancel();
        // Active workers remove their files after cancellation has settled.
        if (!_active.containsKey(id)) await _removeFiles(id);
      case 'resume':
        if (_active.containsKey(id)) throw StateError('任务正在停止，请稍后重试');
        if (job['state'] == 'paused' || job['state'] == 'failed') {
          unawaited(_run(job));
        }
      default:
        throw ArgumentError('未知缓存操作');
    }
    await _save();
    return null;
  }

  Future<void> _removeFiles(String id) async {
    final directory = Directory(p.join(_root.path, id));
    if (await directory.exists()) await directory.delete(recursive: true);
  }

  Future<void> _run(Map<String, dynamic> job) async {
    final id = job['id'] as String;
    final token = CancelToken();
    _active[id] = token;
    job.addAll({'state': 'downloading', 'bytes': 0, 'total': 0, 'error': null});
    try {
      await _removeFiles(id);
      final dir = await Directory(p.join(_root.path, id)).create();
      final headers = Map<String, dynamic>.from(job['headers'] as Map? ?? {});
      final url = job['url'] as String;
      if (job['playlist'] case final String playlist) {
        await _hls(job, Uri.parse(url), playlist, dir, headers, token, 0);
        job['path'] = p.join(dir.path, 'index.m3u8');
        if (token.isCancelled) throw token.cancelError!;
        job.remove('playlist');
        job['state'] = 'complete';
        return;
      }
      final response = await _dio.get<ResponseBody>(
        url,
        options: Options(headers: headers, responseType: ResponseType.stream),
        cancelToken: token,
      );
      final type = response.headers.value('content-type') ?? '';
      final hls =
          Uri.parse(url).path.toLowerCase().endsWith('.m3u8') ||
          type.contains('mpegurl');
      if (hls) {
        final text = await utf8.decodeStream(response.data!.stream);
        await _hls(job, response.realUri, text, dir, headers, token, 0);
        job['path'] = p.join(dir.path, 'index.m3u8');
      } else {
        final file = File(p.join(dir.path, 'video.mp4'));
        job['total'] =
            int.tryParse(response.headers.value('content-length') ?? '') ?? 0;
        final sink = file.openWrite();
        try {
          await for (final bytes in response.data!.stream) {
            if (token.isCancelled) {
              throw token.cancelError!;
            }
            sink.add(bytes);
            job['bytes'] = (job['bytes'] as int) + bytes.length;
          }
        } finally {
          await sink.close();
        }
        if ((job['bytes'] as int) == 0) throw const FormatException('下载内容为空');
        job['path'] = file.path;
      }
      if (token.isCancelled) {
        throw token.cancelError!;
      }
      job['state'] = 'complete';
    } catch (error) {
      if (!token.isCancelled) {
        job['state'] = 'failed';
        // Avoid exposing signed media URLs in the UI or task log.
        job['error'] = error is FormatException
            ? error.message
            : '缓存中断，请检查网络后重试';
      }
    } finally {
      _active.remove(id);
      if (job['state'] == 'removed') await _removeFiles(id);
      await _save();
    }
  }

  Future<void> _hls(
    Map<String, dynamic> job,
    Uri base,
    String text,
    Directory dir,
    Map<String, dynamic> headers,
    CancelToken token,
    int depth,
  ) async {
    if (depth > 3 || !text.trimLeft().startsWith('#EXTM3U')) {
      throw const FormatException('无效的 HLS 播放列表');
    }
    final lines = const LineSplitter().convert(text);
    if (text.contains('#EXT-X-STREAM-INF:')) {
      if (text.contains('#EXT-X-MEDIA:')) {
        throw const FormatException('暂不支持独立音轨的 HLS 缓存');
      }
      final variant = lines.lastWhere(
        (l) => l.trim().isNotEmpty && !l.startsWith('#'),
      );
      final result = await _dio.get<String>(
        base.resolve(variant).toString(),
        options: Options(headers: headers, responseType: ResponseType.plain),
        cancelToken: token,
      );
      return _hls(
        job,
        result.realUri,
        result.data!,
        dir,
        headers,
        token,
        depth + 1,
      );
    }
    if (!text.contains('#EXT-X-ENDLIST')) {
      throw const FormatException('仅支持已结束的点播 HLS 缓存');
    }
    if (text.contains('#EXT-X-BYTERANGE') ||
        text.contains('BYTERANGE=') ||
        text.contains('METHOD=SAMPLE-AES') ||
        text.contains('KEYFORMAT=')) {
      throw const FormatException('暂不支持此 HLS 加密或字节范围格式');
    }
    job['segmentTotal'] = lines
        .where((l) => l.isNotEmpty && !l.startsWith('#'))
        .length;
    job['segments'] = 0;
    final output = <String>[];
    var index = 0;
    var sequence = BigInt.parse(
      RegExp(r'#EXT-X-MEDIA-SEQUENCE:(\d+)').firstMatch(text)?.group(1) ?? '0',
    );
    Uint8List? key;
    Uint8List? explicitIv;
    final keys = <Uri, Uint8List>{};
    for (var line in lines) {
      line = line.trim();
      if (token.isCancelled) {
        throw token.cancelError!;
      }
      if (line.startsWith('#EXT-X-KEY:')) {
        final method = RegExp(r'METHOD=([^,]+)').firstMatch(line)?.group(1);
        if (method == 'NONE') {
          key = null;
          explicitIv = null;
        } else {
          if (method != 'AES-128') throw const FormatException('不支持此 HLS 加密类型');
          final resource = RegExp('URI="([^"]+)"').firstMatch(line)?.group(1);
          if (resource == null) throw const FormatException('缺少 HLS 密钥地址');
          final uri = base.resolve(resource);
          if (uri.scheme != 'https' && uri.scheme != 'http') {
            throw const FormatException('不支持的密钥地址');
          }
          key = keys[uri];
          if (key == null) {
            final response = await _dio.get<List<int>>(
              uri.toString(),
              options: Options(
                headers: headers,
                responseType: ResponseType.bytes,
              ),
              cancelToken: token,
            );
            key = Uint8List.fromList(response.data!);
            if (key.length != 16) {
              throw const FormatException('HLS AES-128 密钥长度错误');
            }
            keys[uri] = key;
          }
          final vector = RegExp(r'IV=0[xX]([0-9a-fA-F]+)')
              .firstMatch(line)
              ?.group(1);
          if (vector != null && vector.length > 32) {
            throw const FormatException('HLS IV 长度错误');
          }
          explicitIv = vector == null
              ? null
              : _iv(BigInt.parse(vector, radix: 16));
        }
        output.add('#EXT-X-KEY:METHOD=NONE');
        continue;
      }
      String? resource;
      final match = RegExp('URI="([^"]+)"').firstMatch(line);
      if (match != null && line.startsWith('#EXT-X-MAP:')) {
        if (key != null) throw const FormatException('暂不支持加密 fMP4 缓存');
        resource = match.group(1);
      } else if (line.trim().isNotEmpty && !line.startsWith('#')) {
        resource = line.trim();
      }
      if (resource != null) {
        final uri = base.resolve(resource);
        if (uri.scheme != 'https' && uri.scheme != 'http') {
          throw const FormatException('不支持的分片地址');
        }
        final extension = line.startsWith('#EXT-X-MAP:') ? '.mp4' : '.ts';
        final name = '${index++}$extension';
        final file = File(p.join(dir.path, name));
        await _dio.download(
          uri.toString(),
          file.path,
          options: Options(headers: headers),
          cancelToken: token,
        );
        if (key != null) {
          final cipher = crypto.Encrypter(
            crypto.AES(crypto.Key(key), mode: crypto.AESMode.cbc),
          );
          final bytes = cipher.decryptBytes(
            crypto.Encrypted(await file.readAsBytes()),
            iv: crypto.IV(explicitIv ?? _iv(sequence)),
          );
          await file.writeAsBytes(bytes, flush: true);
        }
        job['bytes'] = (job['bytes'] as int) + await file.length();
        if (match != null) {
          line = line.replaceRange(match.start, match.end, 'URI="$name"');
        } else {
          line = name;
          sequence += BigInt.one;
          job['segments'] = (job['segments'] as int) + 1;
        }
      }
      output.add(line);
    }
    await File(p.join(dir.path, 'index.m3u8'))
        .writeAsString('${output.join('\n')}\n', flush: true);
  }

  static Uint8List _iv(BigInt sequence) {
    final bytes = Uint8List(16);
    for (var i = 15; i >= 0; i--) {
      bytes[i] = (sequence & BigInt.from(255)).toInt();
      sequence >>= 8;
    }
    return bytes;
  }
}
