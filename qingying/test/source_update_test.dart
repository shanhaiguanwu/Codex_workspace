import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart' show MaterialApp, Scaffold, TextField;
import 'package:qingying/ui/shell.dart' show SettingsPage;
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:qingying/app_state.dart';
import 'package:qingying/data/library_store.dart';
import 'package:qingying/data/original_catalog.dart';
import 'package:qingying/data/original_update.dart';
import 'package:qingying/domain/social.dart';
import 'package:qingying/domain/models.dart';

import 'original_catalog_test.dart' show FixtureAdapter, plainRequest;
import 'session_test.dart' show UnusedDatabase;

class _OldWire implements HttpClientAdapter {
  final HttpClientAdapter fallback;
  _OldWire(this.fallback);

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? stream,
    Future<void>? cancelFuture,
  ) async {
    if (options.uri.host == 'appp.dsx.ac') {
      final old = jsonDecode(
        File('test/fixtures/original_wire_4000.json').readAsStringSync(),
      );
      return ResponseBody.fromString(old['wrapped'][0], 200);
    }
    return fallback.fetch(options, stream, cancelFuture);
  }

  @override
  void close({bool force = false}) => fallback.close(force: force);
}

const candidate = {
  'host': 'http://appnew.dsx.ac/ndsx.php',
  'version': '4.5.2',
  'version_number': '4502',
  'pk_id': 'com.ld.mcy.dk1',
  'build_time': '1796658348939',
  'sign_md5': '1234567890abcdef1234567890abcdef',
  'apk_length': '47925278',
  'user_agent': 'Dart/3.14 (dart:io)',
};

Map<String, dynamic> feed(Map ext) => {
  'sites': [
    {'key': '师兄', 'api': 'csp_AppV7', 'ext': ext},
  ],
};

Map<String, dynamic> reply(String method) {
  const film = {'vod_id': 12, 'vod_name': '影片'};
  return {
    'code': 1,
    'data': switch (method) {
      'nav' => [
        {'type_id': 1, 'type_name': '电影'},
      ],
      'index_recommend' => {
        'videos': [
          {
            'vlist': [film],
          },
        ],
      },
      'video_detail' => {
        'vod_info': {
          ...film,
          'vod_url_with_player': [
            {'code': 'ok', 'url': r'正片$https://example.test/a.mp4'},
          ],
        },
      },
      _ => [film],
    },
  };
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late SharedPreferences prefs;
  late AppState app;
  OriginalProvider provider() => app.provider as OriginalProvider;
  AppState create() {
    final state = AppState(prefs, LibraryStore(UnusedDatabase()));
    state.source = originalSource;
    state.provider = state.createProvider(originalSource);
    return state;
  }

  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    prefs = await SharedPreferences.getInstance();
    app = create();
  });

  test('原入口连接被重置时验证新入口，重试并跨重启保留片库身份和账号隔离', () async {
    final id = app.sourceId;
    app.session = AccountSession(id, 'fixture-token', {});
    final calls = <String>[];
    final adapter = FixtureAdapter((o) async {
      if (o.method == 'GET') {
        calls.add('feed');
        return feed(candidate);
      }
      final request = plainRequest(o);
      final method = request['method'] as String;
      calls.add('${o.uri.host}/$method');
      if (o.uri.host == 'appp.dsx.ac') {
        expect(request['data']['token'], 'fixture-token');
        if (method == 'current_user_info') return {'code': 1, 'data': {}};
        throw const HttpException('Connection reset by peer');
      }
      expect(o.uri.host, 'appnew.dsx.ac');
      expect(o.followRedirects, false);
      expect(o.headers['version-number'], '4502');
      expect(request['data']['token'], '');
      if (method == 'video_detail') {
        expect(request['data']['apk_length'], 47925278);
      }
      return reply(method);
    });
    provider().client.httpClientAdapter = adapter;
    expect((await provider().browse(query: '影片')).items.single.id, '12');
    expect(calls, [
      'appp.dsx.ac/search',
      'feed',
      'appnew.dsx.ac/nav',
      'appnew.dsx.ac/index_recommend',
      'appnew.dsx.ac/video_detail',
      'appnew.dsx.ac/search',
    ]);
    await app.social!.profile();
    expect(calls.last, 'appp.dsx.ac/current_user_info');
    app = create();
    expect(app.sourceId, id);
    provider().client.httpClientAdapter = adapter;
    await provider().browse();
    expect(calls.last, 'appnew.dsx.ac/index_recommend');
    expect(calls.where((e) => e == 'feed'), hasLength(1));
    expect(
      jsonEncode(prefs.getKeys().map(prefs.get).toList()),
      isNot(contains('fixture-token')),
    );
  });

  test('新版本更换包名和构建时间后使用新参数编解码请求', () async {
    const package = 'com.example.next';
    const time = '1797658348939';
    provider().client.httpClientAdapter = FixtureAdapter((o) async {
      if (o.method == 'GET') {
        return feed({...candidate, 'pk_id': package, 'build_time': time});
      }
      if (o.uri.host == 'appp.dsx.ac') return {'code': 999};
      expect(o.headers['pk-id'], package);
      expect(o.headers['build-time'], time);
      return reply(
        plainRequest(o, buildTime: time, packageId: package)['method'],
      );
    });
    expect((await provider().browse()).items.single.id, '12');
  });

  test('校验失败并发请求只检查一次，关闭后立即恢复内置片源', () async {
    var checks = 0;
    provider().client.httpClientAdapter = FixtureAdapter((o) async {
      if (o.method == 'GET') {
        checks++;
        return feed(candidate);
      }
      if (o.uri.host == 'appp.dsx.ac') return {'code': 666};
      return reply(plainRequest(o)['method']);
    });
    await Future.wait([provider().categories(), provider().browse()]);
    expect(checks, 1);
    expect(provider().updated, isTrue);
    await app.setAutoUpdateSource(false);
    expect(provider().updated, isFalse);
    expect(prefs.containsKey(OriginalRoute.cacheKey), isFalse);
    app = create();
    expect(app.autoUpdateSource, isFalse);
    provider().client.httpClientAdapter = FixtureAdapter((o) async {
      expect(o.uri.host, 'appp.dsx.ac');
      return {'code': 999};
    });
    await expectLater(provider().categories(), throwsFormatException);
  });

  test('同版本同域名重新构建后，验证并保存较新的整套参数', () async {
    const time = '1797658348939';
    provider().client.httpClientAdapter = FixtureAdapter((o) async {
      if (o.method == 'GET') {
        return feed({
          ...candidate,
          'host': 'http://appp.dsx.ac/ndsx.php',
          'version': '4.5.1',
          'version_number': '4501',
          'build_time': time,
        });
      }
      if (o.headers['build-time'] != time) return {'code': 999};
      expect(o.uri.host, 'appp.dsx.ac');
      return reply(plainRequest(o, buildTime: time)['method']);
    });
    expect((await provider().browse()).items.single.id, '12');
    app = create();
    expect(provider().updated, isTrue);
  });

  test('目录首项过时、首部影片没有线路时继续验证后续候选', () async {
    provider().client.httpClientAdapter = FixtureAdapter((o) async {
      if (o.method == 'GET') {
        return {
          'sites': [
            ...feed({
              ...candidate,
              'version_number': '4006',
              'version': '4.0.6',
            })['sites'],
            ...feed(candidate)['sites'],
          ],
        };
      }
      if (o.uri.host == 'appp.dsx.ac') throw const HttpException('reset');
      final request = plainRequest(o);
      if (request['method'] == 'index_recommend') {
        return {
          'code': 1,
          'data': {
            'videos': [
              {
                'vlist': [
                  {'vod_id': 11, 'vod_name': '预告片'},
                  {'vod_id': 12, 'vod_name': '影片'},
                ],
              },
            ],
          },
        };
      }
      if (request['method'] == 'video_detail' && request['data']['id'] == 11) {
        return {
          'code': 1,
          'data': {
            'vod_info': {'vod_id': 11},
          },
        };
      }
      return reply(request['method']);
    });
    expect((await provider().browse()).items, hasLength(2));
    expect(provider().updated, isTrue);
  });

  test('拒绝回退版本、非服务域名、异常路径和损坏的缓存', () {
    for (final change in [
      {'version_number': '4006'},
      {'version': '4.0.6'},
      {'host': 'http://app.dsx.ac.other.test/ndsx.php'},
      {'host': 'http://app.dsx.ac@other.test/ndsx.php'},
      {'host': 'http://app.dsx.ac/ndsx.php?abc'},
      {'build_time': '1700000000000'},
      {'user_agent': 'Dart/3.14 (dart:io)\r\nX-Test: x'},
      {'apk_length': '0'},
    ]) {
      expect(
        OriginalRoute.restore(jsonEncode({...candidate, ...change})),
        isNull,
      );
    }
    expect(OriginalRoute.restore('{'), isNull);
    expect(
      OriginalRoute.restore(
        jsonEncode({
          ...candidate,
          'version_number': '4501',
          'version': '4.5.1',
        }),
      ),
      isNotNull,
    );
  });

  test('新入口详情无可用线路时不覆盖缓存，冷却期内保留原始错误', () async {
    var checks = 0, details = 0;
    provider().client.httpClientAdapter = FixtureAdapter((o) async {
      if (o.method == 'GET') {
        checks++;
        return feed(candidate);
      }
      if (o.uri.host == 'appp.dsx.ac') throw const HttpException('reset');
      final method = plainRequest(o)['method'];
      if (method == 'video_detail') {
        details++;
        return {
          'code': 1,
          'data': {
            'vod_info': {'vod_id': 12},
          },
        };
      }
      return reply(method);
    });
    await expectLater(provider().categories(), throwsA(isA<DioException>()));
    await expectLater(provider().browse(), throwsA(isA<DioException>()));
    expect(checks, 1);
    expect(details, 1);
    expect(prefs.containsKey(OriginalRoute.cacheKey), isFalse);
  });

  test('缓存入口断连时可验证并恢复内置入口', () async {
    await prefs.setString(OriginalRoute.cacheKey, jsonEncode(candidate));
    app = create();
    provider().client.httpClientAdapter = FixtureAdapter((o) async {
      if (o.uri.host == 'appnew.dsx.ac') throw const HttpException('reset');
      expect(o.uri.host, 'appp.dsx.ac');
      return reply(plainRequest(o)['method']);
    });
    await provider().categories();
    expect(provider().updated, isFalse);
    expect(prefs.containsKey(OriginalRoute.cacheKey), isFalse);
  });

  test('自动检查遇到旧目录，手动导入可立即验证，失败不改已用配置', () async {
    final calls = <String>[];
    provider().client.httpClientAdapter = FixtureAdapter((o) async {
      calls.add(o.uri.host);
      if (o.method == 'GET') {
        return feed({
          ...candidate,
          'version': '4.0.6',
          'version_number': '4006',
        });
      }
      if (o.uri.host == 'appp.dsx.ac') throw const HttpException('reset');
      expect(plainRequest(o)['data']['token'], '');
      return reply(plainRequest(o)['method']);
    });
    await expectLater(provider().categories(), throwsA(isA<DioException>()));
    expect(provider().updateStatus, contains('没有'));
    calls.clear();
    expect(await provider().checkUpdate(json: '{'), isFalse);
    expect(
      await provider().checkUpdate(
        json: jsonEncode({
          ...candidate,
          'host': 'https://example.org/ndsx.php',
        }),
      ),
      isFalse,
    );
    expect(calls, isEmpty);
    expect(
      await provider().checkUpdate(
        json: jsonEncode({...candidate, 'token': 'do-not-persist'}),
      ),
      isTrue,
    );
    expect(calls, List.filled(3, 'appnew.dsx.ac'));
    final saved = prefs.getString(OriginalRoute.cacheKey)!;
    expect(saved, isNot(contains('do-not-persist')));
    expect(await provider().checkUpdate(), isFalse);
    expect(prefs.getString(OriginalRoute.cacheKey), saved);
  });

  test('目录格式变化触发修复，首选候选校验失败继续尝试兼容入口', () async {
    final hosts = <String>[];
    provider().client.httpClientAdapter = FixtureAdapter((o) async {
      if (o.method == 'GET') {
        return {
          'sites': [
            ...feed(candidate)['sites'],
            ...feed({
              ...candidate,
              'host': 'http://next.dsx.ac/ndsx.php',
              'version': '4.5.3',
              'version_number': '4503',
            })['sites'],
          ],
        };
      }
      hosts.add(o.uri.host);
      if (o.uri.host == 'appp.dsx.ac') return {'code': 1, 'data': '升级提示'};
      if (o.uri.host == 'next.dsx.ac') return {'code': 999};
      return reply(plainRequest(o)['method']);
    });
    await provider().browse();
    expect(hosts.take(3), ['appp.dsx.ac', 'next.dsx.ac', 'appnew.dsx.ac']);
    expect(provider().version, '4.5.2');
  });

  test('收到其他构建的有效 V7 密文时触发更新，拒绝把乱码当作业务响应', () async {
    provider().client.httpClientAdapter = _OldWire(
      FixtureAdapter((o) async {
        if (o.method == 'GET') return feed(candidate);
        return reply(plainRequest(o)['method']);
      }),
    );
    expect((await provider().browse(query: '测试')).items.single.id, '12');
    expect(provider().updated, isTrue);
  });

  testWidgets('从我的页面导入配置，格式错误可改正，成功后关闭并刷新', (tester) async {
    provider().client.httpClientAdapter = FixtureAdapter((o) async {
      expect(o.method, 'POST');
      return reply(plainRequest(o)['method']);
    });
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: SettingsPage(app: app)),
      ),
    );
    final entry = find.text('检查或导入片源更新');
    await tester.ensureVisible(entry);
    await tester.tap(entry);
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), '{');
    await tester.tap(find.text('检查并应用'));
    await tester.pumpAndSettle();
    expect(find.textContaining('配置格式不正确'), findsOneWidget);
    await tester.enterText(find.byType(TextField), jsonEncode(candidate));
    await tester.tap(find.text('检查并应用'));
    await tester.pumpAndSettle();
    expect(find.text('检查并应用'), findsNothing);
    expect(provider().manualRevision, 1);
    expect(provider().version, '4.5.2');
  });

  test('账号写操作和自定义入口断连不检查也不重放', () async {
    var calls = 0;
    final adapter = FixtureAdapter((o) async {
      calls++;
      throw const HttpException('reset');
    });
    provider().client.httpClientAdapter = adapter;
    await expectLater(
      app.social!.publishComment('1', '测试'),
      throwsA(isA<DioException>()),
    );
    await app.setSource(
      const SourceConfig(
        name: '自定义',
        endpoint: 'https://custom.test',
        kind: 'original',
      ),
    );
    provider().client.httpClientAdapter = adapter;
    await expectLater(provider().categories(), throwsA(isA<DioException>()));
    expect(calls, 2);
  });
}
