import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:sqflite/sqflite.dart';
import 'package:qingying/app_state.dart';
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
  String? saved;
  test('持久化资料只保留必要字段，不写入回传的密码或重复令牌',(){const value=AccountSession('fixture','fixture-token',{'user_id':7,'password':'not-persisted','token':'duplicate'});final profile=value.toJson()['profile'] as Map;expect(profile.containsKey('password'),false);expect(profile.containsKey('token'),false);expect(profile['user_id'],7);});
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
  test('原片源会话不发送给其他片源，退出同时清除持久化与内存', () async {
    saved = const AccountSession(
      'original:http://app2.dsx.ac/ndsx.php/v7/logs',
      'fixture-token',
      {'user_id': 7},
    ).encode();
    final state = AppState(
      await SharedPreferences.getInstance(),
      LibraryStore(UnusedDatabase()),
    );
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
