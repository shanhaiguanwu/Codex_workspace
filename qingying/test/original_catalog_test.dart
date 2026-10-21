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

Map<String, dynamic> plainRequest(RequestOptions o) {
  final raw = base64Url.decode(base64Url.normalize(o.data));
  final key = crypt.Key(
    Uint8List.fromList(
      md5.convert(utf8.encode('1786613938967^~!@#[-com.qdsj.zxt.hzjc')).bytes,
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
    final ep = await OriginalProvider(originalSource, dio).resolveEpisode(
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
