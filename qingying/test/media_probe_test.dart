import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:qingying/data/media_probe.dart';
import 'package:qingying/domain/models.dart';

void main() {
  late HttpServer server;
  late String base;
  final requests = <String>[];
  setUp(() async {
    requests.clear();
    server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    base = 'http://127.0.0.1:${server.port}';
    server.listen((r) async {
      requests.add(r.uri.path);
      if (r.headers.value('referer') != 'fixture') {
        r.response.statusCode = 403;
      } else {
        switch (r.uri.path) {
          case '/master.m3u8':
            r.response.write(
              '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1000\nmedia/index.m3u8\n',
            );
          case '/redirect.m3u8':
            r.response.statusCode = 302;
            r.response.headers.set('Location', '/media/index.m3u8');
          case '/media/index.m3u8':
            r.response.write(
              '#EXTM3U\n#EXTINF:10,\nfirst.ts\n#EXTINF:10,\nsecond.ts\n#EXT-X-ENDLIST\n',
            );
          case '/mixed.m3u8':
            r.response.write(
              '#EXTM3U\n#EXTINF:10,\n/media/first.ts\n#EXTINF:10,\n/denied.ts\n#EXT-X-ENDLIST\n',
            );
          case '/denied.ts':
            r.response.statusCode = 403;
          case '/region.ts':
            r.response.statusCode = 403;
            r.response.write(
              '<html><p>The region has been denied.</p><address>private diagnostic</address></html>',
            );
          case '/empty.mp4':
            break;
          case '/web.mp4':
            r.response.write('<!doctype html><html>blocked</html>');
          case '/live.m3u8':
            r.response.write('#EXTM3U\n#EXTINF:10,\n/media/first.ts\n');
          default:
            r.response.add(List.filled(4096, 0x47));
        }
      }
      await r.response.close();
    });
  });
  tearDown(() async => server.close(force: true));
  Episode episode(String path) =>
      Episode('fixture', '$base$path', {'Referer': 'fixture'});
  test('主清单与重定向保留相对路径和请求头，实际检查分片', () async {
    await MediaProbe.check(episode('/master.m3u8'));
    await MediaProbe.check(episode('/redirect.m3u8'));
    expect(
      requests,
      containsAll(['/media/index.m3u8', '/media/first.ts', '/media/second.ts']),
    );
  });
  test('首段可读但中间分片 403，不算可播放', () async {
    await expectLater(
      MediaProbe.check(episode('/mixed.m3u8')),
      throwsA(
        isA<FormatException>().having(
          (e) => e.message,
          'message',
          contains('403'),
        ),
      ),
    );
  });
  test('空内容与伪装视频的网页不能作为媒体', () async {
    await expectLater(
      MediaProbe.check(episode('/empty.mp4')),
      throwsFormatException,
    );
    await expectLater(
      MediaProbe.check(episode('/web.mp4')),
      throwsFormatException,
    );
  });
  test('识别明确的地区拒绝，不将通用 403 都解释成地区限制', () async {
    await expectLater(
      MediaProbe.check(episode('/region.ts')),
      throwsA(
        isA<MediaAccessException>()
            .having((e) => e.statusCode, 'status', 403)
            .having((e) => e.regionRestricted, 'region', true)
            .having(
              (e) => e.message,
              'message',
              isNot(contains('private diagnostic')),
            ),
      ),
    );
    await expectLater(
      MediaProbe.check(episode('/denied.ts')),
      throwsA(
        isA<MediaAccessException>().having(
          (e) => e.regionRestricted,
          'region',
          false,
        ),
      ),
    );
  });
  test('移除直播后不接受无结束标记的直播清单', () async {
    await expectLater(
      MediaProbe.check(episode('/live.m3u8')),
      throwsA(
        isA<FormatException>().having(
          (e) => e.message,
          'message',
          contains('仅支持点播'),
        ),
      ),
    );
  });
}
