import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:qingying/data/hls_ads.dart';
import 'package:qingying/data/media_probe.dart';
import 'package:qingying/domain/models.dart';
import 'package:qingying/platform/desktop_downloads.dart';

const start = '#EXTM3U\n#EXT-X-TARGETDURATION:10\n';
const end = '#EXT-X-ENDLIST\n';
const cut = '#EXT-X-DISCONTINUITY\n';
const marked = '#EXT-X-CUE-OUT:5\n#EXTINF:5,\n../spots/a.ts\n#EXT-X-CUE-IN\n';
const movie = '#EXTINF:10,\na.ts?x=1&y=2\n#EXTINF:10,\nb.ts\n';
const insert =
    '$cut#EXTINF:10.5,\n../extra/1.ts\n#EXTINF:15.26,\n../extra/2.ts\n$cut';
final base = Uri.parse('https://cdn.test/show/index.m3u8');

void main() {
  test('独立目录的重复插播切除两次，正片时序、签名参数和旧进度正确', () {
    final main = List.generate(
      14,
      (i) => '#EXTINF:10,\nseg$i.ts?x=1&y=2\n',
    ).join();
    final clean = CleanPlaylist.filter(
      base,
      '$start$main$insert$main$insert$main$end',
    )!;
    expect(clean.removedMs, 51520);
    expect(clean.cuts.length, 2);
    expect(clean.fromOriginal(10000), 10000);
    expect(clean.fromOriginal(155000), 140000);
    expect(clean.fromOriginal(225760), 200000);
    expect(clean.fromOriginal(451520), 400000);
    expect(clean.text, isNot(contains('extra')));
    expect(clean.text, contains('https://cdn.test/show/seg1.ts?x=1&y=2'));
    expect(clean.text.split(cut).length, 3);
    expect(clean.text.split('#EXTINF:').length, 43);
  });
  test('保留正常切段、一次性片段、同目录短片、未配对广告及复杂清单', () {
    final main = movie * 10;
    final same = insert.replaceAll('../extra/', '');
    for (final text in [
      '$start$main$cut$main$cut$main$end',
      '$start$main$insert$main$end',
      '$start$main$same$main$same$main$end',
      '$start$main$insert$main${insert.replaceAll("2.ts", "3.ts")}$main$end',
      '$start$main$marked$end'.replaceAll('#EXT-X-CUE-IN', ''),
      '$start$main$marked',
      '$start$marked$end',
      '$start#EXT-X-KEY:METHOD=AES-128,URI="key"\n$marked$movie$end',
      '$start#EXT-X-BYTERANGE:1000@0\n$marked$movie$end',
      '$start#EXT-X-MAP:URI="init.mp4"\n$marked$movie$end',
      '$start$marked$movie$end'.replaceAll('b.ts', 'file:///tmp/b.ts'),
    ]) {
      expect(CleanPlaylist.filter(base, text), isNull);
    }
  });
  test('本机仅提供随机路径上的过滤清单，原始链接保留用于投屏', () async {
    final playlist = CleanPlaylist.filter(base, '$start$marked$movie$end')!;
    final local = await PlaylistServer.open(playlist);
    addTearDown(local.close);
    final client = HttpClient();
    addTearDown(() => client.close(force: true));
    final uri = Uri.parse(local.url);
    expect(uri.host, '127.0.0.1');
    final response = await (await client.getUrl(uri)).close();
    expect(await utf8.decodeStream(response), playlist.text);
    expect(playlist.text, isNot(contains('CUE-')));
    expect(playlist.text, isNot(contains('spots')));
    final unknown = await (await client.getUrl(uri.resolve('/index.m3u8')))
        .close();
    expect(unknown.statusCode, 404);
    await unknown.drain<void>();
  });
  test('单线路主清单过滤后缓存只请求正片，禁用时保持原链接', () async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    addTearDown(() => server.close(force: true));
    final requests = <String>[];
    server.listen((r) async {
      requests.add(r.uri.path);
      if (r.headers.value('referer') != 'fixture') {
        r.response.statusCode = 403;
      } else if (r.uri.path == '/master.m3u8') {
        r.response.write(
          '$start#EXT-X-STREAM-INF:BANDWIDTH=1024\nshow/vod.m3u8\n',
        );
      } else if (r.uri.path == '/show/vod.m3u8') {
        r.response.write('$start$marked$movie$end');
      } else if (r.uri.path.startsWith('/show/')) {
        r.response.add(List.filled(188, 71));
      } else {
        r.response.statusCode = 403;
      }
      await r.response.close();
    });
    final ep = Episode('播放', 'http://127.0.0.1:${server.port}/master.m3u8', {
      'Referer': 'fixture',
    });
    expect(await MediaProbe.prepare(ep, filterAds: false), same(ep));
    expect(requests, isEmpty);
    final checked =
        await MediaProbe.prepare(ep, filterAds: true) as CheckedEpisode;
    expect(checked.url, ep.url);
    expect(checked.playlist!.removedMs, 5000);
    expect(requests.take(2), ['/master.m3u8', '/show/vod.m3u8']);
    expect(requests.skip(2), unorderedEquals(['/show/a.ts', '/show/b.ts']));
    requests.clear();
    final dir = await Directory.systemTemp.createTemp('qingying-filter-test-');
    addTearDown(() => dir.delete(recursive: true));
    final service = DesktopDownloads(directory: dir);
    await service.invoke('downloadEnqueue', {
      'url': ep.url,
      'headers': ep.headers,
      'playlist': checked.playlist!.text,
    });
    for (var i = 0; i < 100; i++) {
      await Future<void>.delayed(const Duration(milliseconds: 30));
      final job = (await service.invoke('downloadList', {}) as List).single;
      expect(job.containsKey('playlist'), false);
      if (job['state'] == 'complete') {
        expect(requests, ['/show/a.ts', '/show/b.ts']);
        expect(await File(job['path']).readAsString(), isNot(contains('http')));
        return;
      }
    }
    fail('缓存未完成');
  });
}
