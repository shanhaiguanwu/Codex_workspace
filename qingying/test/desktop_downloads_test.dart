import 'dart:io';
import 'dart:convert';

import 'package:encrypt/encrypt.dart' as crypto;

import 'package:flutter_test/flutter_test.dart';
import 'package:qingying/platform/desktop_downloads.dart';

void main() {
  final key = crypto.Key.fromUtf8('0123456789abcdef');
  late Directory directory;
  late HttpServer server;
  late DesktopDownloads downloads;
  late String base;
  setUp(() async {
    directory = await Directory.systemTemp.createTemp(
      'qingying-download-test-',
    );
    downloads = DesktopDownloads(directory: directory);
    server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    base = 'http://127.0.0.1:${server.port}';
    server.listen((request) async {
      if (request.uri.path == '/master.m3u8') {
        request.response.write(
          '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1000\nvod.m3u8\n',
        );
      } else if (request.uri.path == '/vod.m3u8') {
        request.response.write(
          '#EXTM3U\n#EXT-X-TARGETDURATION:5\n#EXT-X-KEY:METHOD=AES-128,URI="key.bin"\n#EXTINF:5,\nsegment.ts\n#EXT-X-ENDLIST\n',
        );
      } else if (request.uri.path == '/live.m3u8') {
        request.response.write('#EXTM3U\n#EXTINF:5,\nsegment.ts\n');
      } else if (request.uri.path == '/key.bin') {
        request.response.add(key.bytes);
      } else {
        if (request.headers.value('X-Test') != 'qingying') {
          request.response.statusCode = 403;
        } else {
          final bytes = List.generate(4096, (i) => i % 256);
          request.response.add(
            request.uri.path == '/segment.ts'
                ? crypto.Encrypter(crypto.AES(key, mode: crypto.AESMode.cbc))
                      .encryptBytes(bytes, iv: crypto.IV.fromBase16('00000000000000000000000000000000'))
                      .bytes
                : bytes,
          );
        }
      }
      await request.response.close();
    });
  });
  tearDown(() async {
    await server.close(force: true);
    await directory.delete(recursive: true);
  });
  Future<Map<String, dynamic>> finish(String path) async {
    await downloads.invoke('downloadEnqueue', {
      'title': '测试',
      'url': '$base/$path',
      'headers': {'X-Test': 'qingying'},
    });
    for (var i = 0; i < 200; i++) {
      final jobs = await downloads.invoke('downloadList', {}) as List;
      final job = jobs.last as Map<String, dynamic>;
      if (job['state'] == 'complete' || job['state'] == 'failed') {
        // Wait for the terminal state to be persisted.
        await Future<void>.delayed(const Duration(milliseconds: 50));
        return job;
      }
      await Future<void>.delayed(const Duration(milliseconds: 20));
    }
    throw StateError('下载未完成');
  }

  test(
    'Windows direct download preserves headers, persists and deletes files',
    () async {
      final job = await finish('video.mp4');
      expect(job['state'], 'complete');
      expect(await File(job['path']).length(), 4096);
      expect(job.containsKey('headers'), false);
      final restored = DesktopDownloads(directory: directory);
      expect(
        (await restored.invoke('downloadList', {}) as List).single['state'],
        'complete',
      );
      await downloads.invoke('downloadAction', {
        'id': job['id'],
        'action': 'remove',
      });
      expect(await File(job['path']).exists(), false);
    },
  );
  test(
    'Windows HLS cache follows master and decrypts AES-128 with implicit IV',
    () async {
      final job = await finish('master.m3u8');
      expect(job['state'], 'complete');
      expect(job['segments'], 1);
      final playlist = await File(job['path']).readAsString();
      expect(playlist, contains('#EXT-X-KEY:METHOD=NONE'));
      expect(playlist, contains('0.ts'));
      expect(playlist, isNot(contains('http')));
      expect(
        await File('${File(job['path']).parent.path}/0.ts').readAsBytes(),
        List.generate(4096, (i) => i % 256),
      );
    },
  );
  test('Windows refuses live playlists with a clear reason', () async {
    final job = await finish('live.m3u8');
    expect(job['state'], 'failed');
    expect(job['error'], contains('点播'));
  });
  test('Interrupted desktop jobs restore as paused and can restart', () async {
    await File('${directory.path}/tasks.json').writeAsString(
      jsonEncode([
        {
          'id': '123456',
          'title': '中断恢复',
          'url': '$base/video.mp4',
          'headers': {'X-Test': 'qingying'},
          'state': 'downloading',
          'bytes': 2048,
          'total': 4096,
        },
      ]),
    );
    final restored = await downloads.invoke('downloadList', {}) as List;
    expect(restored.single['state'], 'paused');
    await downloads.invoke('downloadAction', {
      'id': '123456',
      'action': 'resume',
    });
    Map<String, dynamic>? completed;
    for (var i = 0; i < 200; i++) {
      completed = (await downloads.invoke('downloadList', {}) as List).single;
      if (completed!['state'] == 'complete') break;
      await Future<void>.delayed(const Duration(milliseconds: 20));
    }
    expect(completed!['state'], 'complete');
    expect(completed['bytes'], 4096);
    await Future<void>.delayed(const Duration(milliseconds: 50));
  });
}
