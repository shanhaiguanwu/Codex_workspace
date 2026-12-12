import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:qingying/app_state.dart';
import 'package:qingying/data/catalog.dart';
import 'package:qingying/data/library_store.dart';
import 'package:qingying/domain/models.dart';
import 'package:qingying/ui/shell.dart';
import 'package:qingying/ui/common.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('片源新增影片后手机下拉可见，空列表可刷新，加载更多不重复', (tester) async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    var updated = false;
    final requests = <int>[];
    final sub = server.listen((r) async {
      Map<String, dynamic> film(int id, String name) => {
        'vod_id': id,
        'vod_name': name,
      };
      final page = int.tryParse(r.uri.queryParameters['pg'] ?? '') ?? 1;
      final Map<String, dynamic> result;
      if (r.uri.queryParameters['ac'] == 'list') {
        result = {
          'code': 1,
          'class': [
            {'type_id': 1, 'type_name': '电影'},
          ],
        };
      } else {
        requests.add(page);
        result = {
          'code': 1,
          'pagecount': updated ? 2 : 1,
          'list': !updated
              ? []
              : page == 1
              ? [film(99, '服务端刚上新的影片'), film(1, '已有影片')]
              : [film(1, '已有影片'), film(2, '第二页影片')],
        };
      }
      r.response.write(jsonEncode(result));
      await r.response.close();
    });
    SharedPreferences.setMockInitialValues({});
    final app = AppState(
      await SharedPreferences.getInstance(),
      await LibraryStore.open(),
    );
    app.provider = MacCmsProvider(
      SourceConfig(
        name: '本地更新验收',
        endpoint: 'http://127.0.0.1:${server.port}/api',
      ),
    );
    Future<void> until(bool Function() ready) async {
      final end = DateTime.now().add(const Duration(seconds: 20));
      while (!ready()) {
        if (DateTime.now().isAfter(end)) throw TestFailure('片库刷新等待超时');
        await tester.pump(const Duration(milliseconds: 250));
      }
    }

    try {
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: BrowsePage(app: app)),
        ),
      );
      // 首次响应刻意为空，只有下拉刷新后才会出现影片卡片。
      await until(() => find.text('这个分类暂时没有影片').evaluate().isNotEmpty);
      expect(requests, [1]);
      expect(find.byType(FilmTile), findsNothing);
      expect(find.text('服务端刚上新的影片'), findsNothing);
      updated = true;
      await tester.drag(find.byType(CustomScrollView), const Offset(0, 500));
      await tester.pump();
      await until(() => find.text('服务端刚上新的影片').evaluate().isNotEmpty);
      expect(requests.where((p) => p == 1).length, greaterThanOrEqualTo(2));
      final loadMore = find.text('加载更多');
      await tester.ensureVisible(loadMore);
      await tester.tap(loadMore);
      await tester.pump();
      await until(
        () => requests.contains(2) && find.text('第二页影片').evaluate().isNotEmpty,
      );
      expect(
        find.byWidgetPredicate((w) => w is FilmTile && w.film.id == '1'),
        findsOneWidget,
      );
      expect(find.byTooltip('刷新片库'), findsNothing, reason: '按用户要求不新增刷新按钮');
    } finally {
      await tester.pumpWidget(const MaterialApp(home: SizedBox()));
      await sub.cancel();
      await server.close(force: true);
    }
  }, timeout: const Timeout(Duration(minutes: 2)));
}
