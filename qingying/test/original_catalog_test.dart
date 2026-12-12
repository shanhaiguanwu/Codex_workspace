import 'dart:convert';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';
import 'package:encrypt/encrypt.dart' as crypt;
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:qingying/data/original_catalog.dart';
import 'package:qingying/domain/models.dart';

class FixtureAdapter implements HttpClientAdapter {
  final Future<Map<String, dynamic>> Function(RequestOptions) reply;
  FixtureAdapter(this.reply);
  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async => ResponseBody.fromString(
    jsonEncode(await reply(options)),
    200,
    headers: {
      Headers.contentTypeHeader: ['application/json'],
    },
  );
  @override
  void close({bool force = false}) {}
}

Map<String, dynamic> plainRequest(
  RequestOptions o, {
  String buildTime = '1796658348939',
  String packageId = 'com.ld.mcy.dk1',
}) {
  final raw = base64Url.decode(base64Url.normalize(o.data));
  final key = crypt.Key(
    Uint8List.fromList(
      md5.convert(utf8.encode('$buildTime^~!@#[-$packageId')).bytes,
    ),
  );
  return jsonDecode(
    crypt.Encrypter(crypt.AES(key, mode: crypt.AESMode.cbc)).decrypt(
      crypt.Encrypted(Uint8List.sublistView(raw, 16)),
      iv: crypt.IV(Uint8List.sublistView(raw, 0, 16)),
    ),
  );
}

void main() {
  test('原片源请求使用已验证的 4.5.1 入口和客户端参数', () async {
    final dio = Dio()
      ..httpClientAdapter = FixtureAdapter((o) async {
        expect(o.uri.toString(), 'http://appp.dsx.ac/ndsx.php/v7/logs');
        expect(o.headers['version'], '4.5.1');
        expect(o.headers['version-number'], '4501');
        expect(o.headers['pk-id'], 'com.ld.mcy.dk1');
        expect(o.headers['build-time'], '1796658348939');
        expect(o.headers['user-agent'], 'Dart/3.14 (dart:io)');
        expect(plainRequest(o)['method'], 'nav');
        return {'code': 1, 'data': []};
      });
    await OriginalProvider(originalSource, dio).categories();
  });
  test('移除直播分类、搜索结果与详情播放线路', () async {
    final dio = Dio()
      ..httpClientAdapter = FixtureAdapter((o) async {
        final method = plainRequest(o)['method'];
        return {
          'code': 1,
          'data': method == 'nav'
              ? [
                  {'type_id': 1, 'type_name': '电影'},
                  {'type_id': 58, 'type_name': '直播'},
                ]
              : [
                  {'vod_id': 1, 'vod_name': '电影', 'type_id': 1},
                  {'vod_id': 2, 'vod_name': '频道', 'type_id': 58},
                ],
        };
      });
    final provider = OriginalProvider(originalSource, dio);
    expect((await provider.categories()).any((v) => v.name == '直播'), false);
    expect((await provider.browse(query: '测试')).items.map((v) => v.id), ['1']);
    expect((await provider.browse(category: '58')).items, isEmpty);
    expect(
      OriginalProvider.parseDetail({
        'vod_id': 2,
        'vod_url_with_player': [
          {'code': 'dsxzb', 'url': r'频道$token'},
        ],
      }).lines,
      isEmpty,
    );
  });
  test('解析成功但媒体被拒绝时尝试备用解析，保留实际故障原因', () async {
    var calls = 0;
    final dio = Dio()
      ..httpClientAdapter = FixtureAdapter(
        (o) async => {
          'code': 200,
          'url': o.uri.host == 'primary.test'
              ? 'https://cdn.test/denied.m3u8'
              : 'https://cdn.test/valid.m3u8',
        },
      );
    final provider = OriginalProvider(originalSource, dio, null, (ep) async {
      calls++;
      if (ep.url.contains('denied')) {
        throw const FormatException('媒体服务器拒绝播放（HTTP 403），请切换线路');
      }
      return ep;
    });
    const line = PlayLine(
      '测试',
      [Episode('正片', 'opaque')],
      {
        'parse_api': 'https://primary.test/?url=',
        'extra_parse_api': 'https://backup.test/?url=',
      },
    );
    final resolved = await provider.resolveEpisode(
      const Film(id: '1', title: '影片'),
      line,
      line.episodes.first,
    );
    expect(resolved.url, contains('valid.m3u8'));
    expect(calls, 2);
    const noBackup = PlayLine(
      '测试',
      [Episode('正片', 'opaque')],
      {'parse_api': 'https://primary.test/?url='},
    );
    await expectLater(
      provider.resolveEpisode(
        const Film(id: '1', title: '影片'),
        noBackup,
        noBackup.episodes.first,
      ),
      throwsA(
        isA<FormatException>().having(
          (e) => e.message,
          'message',
          contains('403'),
        ),
      ),
    );
  });
  test('首页只消费影片推荐，忽略广告横幅并去重', () async {
    final dio = Dio()
      ..httpClientAdapter = FixtureAdapter((o) async {
        expect(plainRequest(o)['method'], 'index_recommend');
        return {
          'code': 1,
          'data': {
            'banners': [
              {'name': '广告'},
            ],
            'videos': [
              {
                'vlist': [
                  {'vod_id': 1, 'vod_name': '影片'},
                ],
              },
              {
                'vlist': [
                  {'vod_id': 1, 'vod_name': '影片'},
                ],
              },
            ],
          },
        };
      });
    final page = await OriginalProvider(originalSource, dio).browse();
    expect(page.items.map((v) => v.title), ['影片']);
    expect(page.hasMore, false);
  });
  test('分类筛选和翻页通过加密业务参数发送', () async {
    final dio = Dio()
      ..httpClientAdapter = FixtureAdapter((o) async {
        final p = plainRequest(o);
        expect(p['method'], 'video_list');
        expect(p['data'], containsPair('tid', 2));
        expect(p['data'], containsPair('year', '2026'));
        expect(p['data'], containsPair('pg', 3));
        expect(p['data'], containsPair('token', ''));
        return {'code': 1, 'page': 3, 'pagecount': 5, 'data': []};
      });
    expect(
      (await OriginalProvider(
        originalSource,
        dio,
      ).browse(category: '2', page: 3, filters: {'year': '2026'})).hasMore,
      true,
    );
  });
  test('详情线路配置在收藏序列化后仍可用于解析', () {
    final film = OriginalProvider.parseDetail({
      'vod_id': 7,
      'vod_name': '影片',
      'vod_class': '剧情',
      'vod_url_with_player': [
        {
          'name': '高清',
          'code': 'lineA',
          'url': r'第1集$opaque-token',
          'parse_api': 'https://parser.test/?url=',
          'parse_secret': true,
          'headers': 'Referer: https://example.test/',
        },
      ],
    });
    final line = Film.fromJson(film.toJson()).lines.first;
    expect(line.metadata['code'], 'lineA');
    expect(line.metadata['parse_secret'], true);
    expect(line.episodes.first.url, 'opaque-token');
    expect(line.episodes.first.headers['Referer'], 'https://example.test/');
  });
  test('解析器失败会尝试备用，并保留播放请求头', () async {
    var count = 0;
    final dio = Dio()
      ..httpClientAdapter = FixtureAdapter((o) async {
        count++;
        if (count == 1) return {'code': 500};
        return {
          'code': 200,
          'url': 'https://cdn.test/video.m3u8',
          'headers': 'Referer: https://player.test/',
          'UA': 'test-agent',
        };
      });
    const line = PlayLine(
      '高清',
      [Episode('第1集', 'token')],
      {
        'parse_api': 'https://parser.test/?url=',
        'extra_parse_api': 'https://backup.test/?url=',
      },
    );
    final ep = await OriginalProvider(originalSource, dio, null, (e) async => e)
        .resolveEpisode(
          const Film(id: '7', title: '影片'),
          line,
          line.episodes.first,
        );
    expect(count, 2);
    expect(ep.headers['User-Agent'], 'test-agent');
    expect(ep.headers['Referer'], 'https://player.test/');
  });
  test('客户端校验错误明确呈现且不伪造播放线路', () async {
    final dio = Dio()
      ..httpClientAdapter = FixtureAdapter(
        (_) async => {'code': 666, 'msg': 'internal vendor text'},
      );
    expect(
      () => OriginalProvider(originalSource, dio).browse(category: '1'),
      throwsA(
        isA<FormatException>().having(
          (e) => e.message,
          'message',
          contains('校验失败'),
        ),
      ),
    );
  });
}
