import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:qingying/data/direct_catalog.dart';
import 'package:qingying/data/media_probe.dart';
import 'package:qingying/data/source_recovery.dart';
import 'package:qingying/domain/models.dart';

import 'original_catalog_test.dart' show FixtureAdapter;

Map<String, dynamic> row(
  String code, {
  String year = '2026',
  String title = '剧集 第二季',
  String actor = '甲',
  String? episodes,
}) => {
  'vod_id': code == 'lzm3u8' ? 1 : 2,
  'vod_year': year,
  'vod_name': title,
  'vod_actor': actor,
  'vod_content': '剧情简介\n扫码下载',
  'vod_play_from': 'web\$\$\$$code',
  'vod_play_url':
      r'网页$https://ad.test/play.html$$$' +
      (episodes ??
          r'第01集$https://film.test/a.m3u8#广告$https://ad.test/ad.mp4#第二集$https://ad.test/a.html'),
};
DirectCatalog catalog(
  Future<Map<String, dynamic>> Function(RequestOptions) reply, {
  Set<String> disabled = const {'xiguam3u8'},
}) => DirectCatalog(
  filterAds: () => true,
  disabled: disabled,
  client: Dio()..httpClientAdapter = FixtureAdapter(reply),
);

void main() {
  test('刚查到的同一影片复用线路，故障恢复仍重新请求详情', () async {
    var calls = 0;
    final p = catalog((o) async {
      calls++;
      return {
        'list': [row('lzm3u8')],
      };
    }, disabled: {'xiguam3u8', 'bfzym3u8'});
    final film = (await p.browse()).items.single;
    expect((await p.detail(film)).lines.single.episodes, isNotEmpty);
    expect(calls, 1);
    await p.detail(Film.fromJson(film.toJson()));
    expect(calls, 2);
    await p.refreshForRecovery(film);
    expect(calls, 3);
  });
  test('搜索保留较慢站点的独有影片和分页', () async {
    final p = catalog((o) async {
      if (o.uri.host == 'lzzyapi.com') {
        return {
          'list': [row('lzm3u8')],
        };
      }
      await Future<void>.delayed(const Duration(milliseconds: 1400));
      return {
        'list': [row('bfzym3u8', title: '剧集 第三季')],
        'pagecount': 3,
      };
    });
    final page = await p.browse(query: '剧集');
    expect(page.items.map((f) => f.title), ['剧集 第二季', '剧集 第三季']);
    expect(page.pages, 3);
  });

  test('单集特辑不代替正片，高清和正片可互换', () {
    const main = PlayLine('主站', [Episode('正片', '')]);
    expect(
      recoveryEpisode(main, 0, const PlayLine('备用', [Episode('花絮', '')])),
      -1,
    );
    expect(
      recoveryEpisode(main, 0, const PlayLine('备用', [Episode('HD', '')])),
      0,
    );
  });
  test('站点重新编号后按片名重查并替换旧地址', () async {
    final calls = <Map<String, dynamic>>[];
    final p = catalog((o) async {
      calls.add(o.queryParameters);
      return {
        'list': o.queryParameters.containsKey('ids') ? [] : [row('lzm3u8')],
      };
    }, disabled: {'xiguam3u8', 'bfzym3u8'});
    const film = Film(
      id: 'vod:剧集第二季:2026',
      title: '剧集 第二季',
      year: '2026',
      lines: [
        PlayLine(
          '量子资源',
          [Episode('第1集', 'https://old.test/f.m3u8')],
          {'code': 'lzm3u8', 'siteId': '12'},
        ),
      ],
    );
    final refreshed = await p.detail(film);
    expect(calls.first['ids'], '12');
    expect(calls.last['wd'], film.title);
    expect(refreshed.lines.single.metadata['siteId'], '1');
    expect(
      refreshed.lines.single.episodes.single.url,
      'https://film.test/a.m3u8',
    );
  });
  test('主站数据类型异常转备用，其他站断网，停用站不访问；短期内跳过坏入口', () async {
    final hosts = <String>[];
    final p = catalog((o) async {
      hosts.add(o.uri.host);
      if (o.uri.host == 'lzzyapi.com') {
        return {
          'list': [null],
        };
      }
      if (o.uri.host == 'cj.lziapi.com') {
        return {
          'list': [row('lzm3u8')],
        };
      }
      throw const SocketException('offline');
    });
    for (var n = 0; n < 2; n++) {
      final f = (await p.browse()).items.single;
      expect(f.lines.single.episodes.single.name, '第01集');
      expect(f.description, '剧情简介');
      expect(f.lines.single.episodes.single.headers, isEmpty);
    }
    expect(hosts.where((h) => h == 'lzzyapi.com'), hasLength(1));
    expect(hosts.where((h) => h == 'cj.lziapi.com'), hasLength(2));
    expect(
      hosts.any(
        (h) => h.contains('xgzy') || h.contains('xigua') || h.contains('dsx'),
      ),
      false,
    );
    expect(p.status['lzm3u8'], '备用站可用');
  });
  test('分类 ID 分站映射，同片合并，年份、季数或演员冲突不自动合并', () async {
    final categories = <String, String>{};
    final p = catalog((o) async {
      final first = o.uri.host == 'lzzyapi.com';
      if (o.queryParameters['ac'] == 'list') {
        return {
          'class': [
            {'type_id': first ? 1 : 17, 'type_name': first ? '连续剧' : '电视剧'},
          ],
        };
      }
      categories[o.uri.host] = o.queryParameters['t'];
      return {
        'list': first
            ? [row('lzm3u8')]
            : [
                row('bfzym3u8'),
                row('bfzym3u8', year: '2024'),
                row('bfzym3u8', title: '剧集 第三季'),
                row('bfzym3u8', actor: '乙'),
                row('bfzym3u8', title: '关注公众号'),
              ],
      };
    });
    final page = await p.browse(category: '剧集');
    expect(categories, {'lzzyapi.com': '1', 'apibfzy.com': '17'});
    expect(page.items, hasLength(4));
    expect(page.items.first.lines.map((l) => l.name), ['量子资源', '暴风资源']);
  });
  test('旧收藏按片名获取详情，不复用旧线路，不转发账号，禁用站的缓存不能复活', () async {
    final requests = <RequestOptions>[];
    final p = catalog((o) async {
      requests.add(o);
      return {
        'list': [row('bfzym3u8')],
      };
    }, disabled: {'xiguam3u8', 'lzm3u8'});
    const previous = Film(
      id: '1',
      title: '剧集 第二季',
      year: '2026',
      lines: [
        PlayLine(
          '旧线路',
          [
            Episode('第1集', 'https://old.test/a.m3u8', {'token': 'legacy'}),
          ],
          {'code': 'bfzym3u8'},
        ),
        PlayLine(
          '停用站',
          [Episode('第1集', 'https://disabled.test/a.m3u8')],
          {'code': 'lzm3u8', 'siteId': '3'},
        ),
      ],
    );
    final film = await p.detail(previous);
    expect(film.lines.single.name, '暴风资源');
    expect(requests.single.queryParameters['wd'], previous.title);
    expect(requests.single.headers.containsKey('token'), false);
    await expectLater(
      p.resolveEpisode(
        previous,
        previous.lines.first,
        previous.lines.first.episodes.single,
      ),
      throwsFormatException,
    );
    await expectLater(
      p.resolveEpisode(
        previous,
        previous.lines.last,
        previous.lines.last.episodes.single,
      ),
      throwsFormatException,
    );
  });
  test('所有站失败明确报错，历史直连仍有可用地址时保留', () async {
    final p = catalog((o) async => throw const SocketException('offline'));
    await expectLater(p.browse(), throwsFormatException);
    const film = Film(
      id: 'saved',
      title: '片名',
      lines: [
        PlayLine(
          '量子资源',
          [Episode('正片', 'https://film.test/f.mp4')],
          {'code': 'lzm3u8', 'siteId': '5'},
        ),
      ],
    );
    expect(
      (await p.detail(film)).lines.single.episodes.single.url,
      'https://film.test/f.mp4',
    );
  });
  test('容灾等待慢站返回，跳过错集与广告分片，验证备用站正片', () async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    addTearDown(() => server.close(force: true));
    final base = 'http://127.0.0.1:${server.port}';
    final requests = <String>[];
    server.listen((r) async {
      requests.add(r.uri.path);
      if (r.uri.path == '/2.m3u8') {
        r.response.write(
          '#EXTM3U\n#EXT-X-CUE-OUT:5\n#EXTINF:5,\nad.ts\n#EXT-X-CUE-IN\n#EXTINF:10,\na.ts\n#EXTINF:10,\nb.ts\n#EXT-X-ENDLIST\n',
        );
      } else if (['/a.ts', '/b.ts'].contains(r.uri.path)) {
        r.response.add(List.filled(2048, 0x47));
      } else {
        r.response.statusCode = 503;
      }
      await r.response.close();
    });
    final p = catalog((o) async {
      if (o.uri.host == 'lzzyapi.com') {
        return {
          'list': [row('lzm3u8', episodes: '第02集\$$base/down.m3u8')],
        };
      }
      await Future<void>.delayed(const Duration(milliseconds: 1400));
      return {
        'list': [
          row('bfzym3u8', episodes: '第1集\$$base/1.m3u8#第2集\$$base/2.m3u8'),
        ],
      };
    });
    final f = (await p.browse()).items.single;
    expect(f.lines, hasLength(1));
    final recovered = await SourceRecovery(p).run(
      film: f,
      line: 0,
      episode: 0,
      active: () => true,
      progress: (_) {},
      tryPlay: (_) async => true,
    );
    expect(recovered?.episode, 1);
    expect(recovered?.line.name, '暴风资源');
    expect((recovered?.media as CheckedEpisode).playlist?.removedMs, 5000);
    expect(requests.take(2), ['/down.m3u8', '/2.m3u8']);
    expect(requests.skip(2), unorderedEquals(['/a.ts', '/b.ts']));
    expect(
      recoveryEpisode(
        f.lines.single,
        0,
        const PlayLine('错集', [Episode('第1集', '')]),
      ),
      -1,
    );
  });
}
