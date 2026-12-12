import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:flutter/material.dart' show MaterialApp, Scaffold;
import 'package:qingying/ui/shell.dart' show SettingsPage;
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:sqflite/sqflite.dart';
import 'package:qingying/app_state.dart';
import 'package:qingying/data/direct_catalog.dart';
import 'package:qingying/data/library_store.dart';
import 'package:qingying/data/original_catalog.dart';
import 'package:qingying/domain/models.dart';
import 'package:qingying/domain/social.dart';
import 'package:qingying/platform/native_bridge.dart';

import 'original_catalog_test.dart' show FixtureAdapter, plainRequest;

class UnusedDatabase implements Database {
  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('默认和升级都启用直连，管理页至少留一个站，重启沿用选择', (tester) async {
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    AppState create() => AppState(prefs, LibraryStore(UnusedDatabase()));
    expect(create().source, directSource);
    await prefs.setString('source', jsonEncode(originalSource.toJson()));
    final app = create();
    expect(app.provider, isA<DirectCatalog>());
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: SettingsPage(app: app)),
      ),
    );
    expect(find.text('登录原片源账号'), findsNothing);
    expect(find.text('内容片源'), findsNothing);
    await tester.tap(find.text('管理资源站'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('自定义片源'));
    await tester.pumpAndSettle();
    expect(find.text('接口地址'), findsOneWidget);
    await tester.tap(find.text('取消'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('管理资源站'));
    await tester.pumpAndSettle();
    for (final name in ['量子资源', '西瓜资源', '暴风资源']) {
      await tester.tap(find.text(name));
      await tester.pumpAndSettle();
    }
    await tester.tap(find.text('保存'));
    await tester.pumpAndSettle();
    expect((create().provider as DirectCatalog).enabledSites, {'bfzym3u8'});
    await expectLater(app.setEnabledSites({}), throwsFormatException);
  });
  String? saved;
  test('持久化资料只保留必要字段，不写入回传的密码或重复令牌', () {
    const value = AccountSession('fixture', 'fixture-token', {
      'user_id': 7,
      'password': 'not-persisted',
      'token': 'duplicate',
    });
    final profile = value.toJson()['profile'] as Map;
    expect(profile.containsKey('password'), false);
    expect(profile.containsKey('token'), false);
    expect(profile['user_id'], 7);
  });
  setUp(() {
    saved = null;
    SharedPreferences.setMockInitialValues({});
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(NativeBridge.channel, (call) async {
          if (call.method == 'sessionRead') return saved;
          if (call.method == 'sessionSave') saved = call.arguments['value'];
          if (call.method == 'sessionClear') saved = null;
          return null;
        });
  });
  tearDown(
    () => TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(NativeBridge.channel, null),
  );
  test('旧入口自动迁移至直连，不带入请求头和账号令牌', () async {
    const legacy = SourceConfig(
      name: '我的原片源',
      endpoint: 'http://app2.dsx.ac/ndsx.php/v7/logs',
      kind: 'original',
      headers: {'X-Test': 'preserved'},
    );
    SharedPreferences.setMockInitialValues({
      'source': jsonEncode(legacy.toJson()),
    });
    saved = AccountSession(legacy.identity, 'old-token', {}).encode();
    final state = AppState(
      await SharedPreferences.getInstance(),
      LibraryStore(UnusedDatabase()),
    );
    await state.restoreSession();
    expect(state.source, directSource);
    expect(state.provider, isA<DirectCatalog>());
    expect(state.source!.headers, isEmpty);
    expect(state.social, isNull);
    expect(state.session, isNull);
    expect(state.hasAccount, false);
  });
  test('自定义原片源及同地址的 MacCMS 配置不自动改写', () async {
    for (final custom in [
      const SourceConfig(
        name: '其他原片源',
        endpoint: 'https://other.test/api',
        kind: 'original',
      ),
      const SourceConfig(
        name: '我的采集接口',
        endpoint: 'http://app2.dsx.ac/ndsx.php/v7/logs',
      ),
    ]) {
      SharedPreferences.setMockInitialValues({
        'source': jsonEncode(custom.toJson()),
      });
      final state = AppState(
        await SharedPreferences.getInstance(),
        LibraryStore(UnusedDatabase()),
      );
      expect(state.source!.toJson(), custom.toJson());
    }
  });
  test('原片源会话不发送给其他片源，退出同时清除持久化与内存', () async {
    saved = const AccountSession(
      'original:http://appp.dsx.ac/ndsx.php/v7/logs',
      'fixture-token',
      {'user_id': 7},
    ).encode();
    final state = AppState(
      await SharedPreferences.getInstance(),
      LibraryStore(UnusedDatabase()),
    );
    await state.setSource(originalSource);
    await state.restoreSession();
    expect(state.hasAccount, true);
    final tokens = <String>[];
    void capture() {
      (state.provider as OriginalProvider).client.httpClientAdapter =
          FixtureAdapter((o) async {
            tokens.add(plainRequest(o)['data']['token']);
            return {'code': 1, 'data': []};
          });
    }

    capture();
    await (state.provider as OriginalProvider).request('nav');
    await state.setSource(
      const SourceConfig(
        name: '其他服务',
        endpoint: 'https://other.test/api',
        kind: 'original',
      ),
    );
    expect(state.hasAccount, false);
    capture();
    await (state.provider as OriginalProvider).request('nav');
    await state.setSource(originalSource);
    await state.signOut();
    capture();
    await (state.provider as OriginalProvider).request('nav');
    expect(tokens, ['fixture-token', '', '']);
    expect(saved, isNull);
    expect(state.session, isNull);
  });
  test('原生会话保存失败时不将登录标记为成功，也不保存密码', () async {
    final state = AppState(
      await SharedPreferences.getInstance(),
      LibraryStore(UnusedDatabase()),
    );
    await state.setSource(originalSource);
    (state.provider as OriginalProvider).client.httpClientAdapter =
        FixtureAdapter(
          (o) async => {
            'code': 1,
            'data': {'token': 'fixture-token', 'user_id': 7},
          },
        );
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(NativeBridge.channel, (call) async {
          if (call.method == 'sessionSave') {
            final value = jsonDecode(call.arguments['value']);
            expect(value.containsKey('password'), false);
            throw PlatformException(
              code: 'storage',
              message: 'mock storage failure',
            );
          }
          return null;
        });
    await expectLater(
      state.signIn('fixture-user', 'fixture-password'),
      throwsA(isA<PlatformException>()),
    );
    expect(state.hasAccount, false);
    expect(saved, isNull);
  });
}
