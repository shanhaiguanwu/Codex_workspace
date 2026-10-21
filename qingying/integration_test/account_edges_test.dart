import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:qingying/app_state.dart';
import 'package:qingying/data/library_store.dart';
import 'package:qingying/domain/models.dart';
import 'package:qingying/platform/native_bridge.dart';
import 'package:qingying/ui/account_page.dart';
import 'package:qingying/ui/comments_page.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  Future<Map<String, dynamic>> fixture(String path) async {
    final client = HttpClient();
    try {
      final response = await (await client.getUrl(
        Uri.parse('http://10.0.2.2:18767/$path'),
      )).close();
      return jsonDecode(await utf8.decoder.bind(response).join());
    } finally {
      client.close();
    }
  }

  Future<void> until(WidgetTester tester, bool Function() ready) async {
    final end = DateTime.now().add(const Duration(seconds: 15));
    while (!ready()) {
      if (DateTime.now().isAfter(end)) throw TestFailure('账号异常场景等待超时');
      await tester.pump(const Duration(milliseconds: 250));
    }
  }

  Future<void> click(WidgetTester tester, Finder finder) async {
    await tester.ensureVisible(finder);
    await tester.tap(finder);
    await tester.pump(const Duration(milliseconds: 500));
  }

  testWidgets('本地注册、资料编辑、改密校验、失败草稿重试与举报', (tester) async {
    await fixture('reset');
    await NativeBridge.clearSession();
    SharedPreferences.setMockInitialValues({});
    final state = AppState(
      await SharedPreferences.getInstance(),
      await LibraryStore.open(),
    );
    await state.setSource(
      const SourceConfig(
        name: '本地异常验收',
        endpoint: 'http://10.0.2.2:18767/original',
        kind: 'original',
      ),
    );
    await tester.pumpWidget(MaterialApp(home: AccountPage(app: state)));
    await click(tester, find.text('没有账号，去注册'));
    await tester.enterText(find.byType(TextField).at(0), 'fixture-user');
    await tester.enterText(find.byType(TextField).at(1), 'fixture-password');
    await tester.enterText(find.byType(TextField).at(2), 'mismatch');
    await click(tester, find.widgetWithText(FilledButton, '注册并登录'));
    expect(find.text('两次密码不一致'), findsOneWidget);
    expect(((await fixture('state'))['received'] as List), isEmpty);
    await tester.enterText(find.byType(TextField).at(2), 'fixture-password');
    await click(tester, find.widgetWithText(FilledButton, '注册并登录'));
    await until(tester, () => state.hasAccount);
    await click(tester, find.text('编辑资料'));
    await tester.enterText(find.byType(TextField).at(0), '验收昵称');
    await click(tester, find.widgetWithText(FilledButton, '保存'));
    await until(tester, () => state.session?.name == '验收昵称');
    expect(await NativeBridge.readSession(), contains('验收昵称'));
    await click(tester, find.text('修改密码'));
    await click(tester, find.widgetWithText(FilledButton, '修改'));
    expect(find.text('请填写当前密码和新密码'), findsOneWidget);
    await tester.enterText(find.byType(TextField).at(0), 'wrong');
    await tester.enterText(
      find.byType(TextField).at(1),
      'replacement-password',
    );
    await tester.enterText(find.byType(TextField).at(2), 'mismatch');
    await click(tester, find.widgetWithText(FilledButton, '修改'));
    expect(find.text('两次新密码不一致'), findsOneWidget);
    await tester.enterText(
      find.byType(TextField).at(2),
      'replacement-password',
    );
    await click(tester, find.widgetWithText(FilledButton, '修改'));
    await until(tester, () => find.text('当前密码错误').evaluate().isNotEmpty);
    expect(state.hasAccount, true);
    await tester.pump(const Duration(seconds: 4));
    await click(tester, find.text('修改密码'));
    await tester.enterText(find.byType(TextField).at(0), 'fixture-password');
    await tester.enterText(
      find.byType(TextField).at(1),
      'replacement-password',
    );
    await tester.enterText(
      find.byType(TextField).at(2),
      'replacement-password',
    );
    await click(tester, find.widgetWithText(FilledButton, '修改'));
    await until(tester, () => !state.hasAccount);
    expect(await NativeBridge.readSession(), isNull);
    await state.signIn('fixture-user', 'replacement-password');
    await tester.pumpWidget(
      MaterialApp(
        key: UniqueKey(),
        home: CommentsPage(app: state, filmId: '55', title: '异常验收'),
      ),
    );
    await until(tester, () => find.text('第一条讨论').evaluate().isNotEmpty);
    await fixture('fail-next?method=save_comment');
    await tester.enterText(find.byType(TextField), '失败后仍保留的草稿');
    await click(tester, find.widgetWithText(FilledButton, '发送'));
    await until(
      tester,
      () => find.widgetWithText(FilledButton, '发送').evaluate().isNotEmpty,
    );
    expect(
      tester.widget<TextField>(find.byType(TextField)).controller!.text,
      '失败后仍保留的草稿',
    );
    await click(tester, find.widgetWithText(FilledButton, '发送'));
    await until(
      tester,
      () => find
          .byWidgetPredicate((w) => w is Text && w.data == '失败后仍保留的草稿')
          .evaluate()
          .isNotEmpty,
    );
    expect(
      tester.widget<TextField>(find.byType(TextField)).controller!.text,
      isEmpty,
    );
    await click(tester, find.byType(PopupMenuButton<String>).first);
    await click(tester, find.text('举报'));
    await click(tester, find.widgetWithText(FilledButton, '确认'));
    await until(tester, () => find.text('已提交举报').evaluate().isNotEmpty);
    final received = (await fixture('state'))['received'] as List;
    expect(received.where((v) => v['method'] == 'save_comment'), hasLength(2));
    expect(received.any((v) => v['method'] == 'report_comment'), true);
    await state.signOut();
    await tester.pumpWidget(const SizedBox());
  }, timeout: const Timeout(Duration(minutes: 2)));
}
