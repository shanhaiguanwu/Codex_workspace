import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart' show inMemoryDatabasePath;
import 'package:qingying/app_state.dart';
import 'package:qingying/data/catalog.dart';
import 'package:qingying/data/library_store.dart';
import 'package:qingying/domain/models.dart';
import 'package:qingying/ui/shell.dart';

class _Provider extends CatalogProvider {
  @override
  final SourceConfig config = const SourceConfig(
    name: '测试片源',
    endpoint: 'https://example.test/api',
  );
  @override
  Future<List<Category>> categories() async => const [];
  @override
  Future<CatalogPage> browse({
    String category = '',
    String query = '',
    int page = 1,
    Map<String, String> filters = const {},
  }) async => const CatalogPage([], 1, 1);
  @override
  Future<Film> detail(Film film) async => film;
}

void main() {
  testWidgets('首页继续观看在从影片页返回后刷新', (tester) async {
    SharedPreferences.setMockInitialValues({});
    final app = (await tester.runAsync(() async {
      final state = AppState(
        await SharedPreferences.getInstance(),
        await LibraryStore.open(databasePath: inMemoryDatabasePath),
      );
      state.provider = _Provider();
      await state.library.remember(
        state.sourceId,
        const Film(id: '1', title: '第一部'),
        0,
        0,
        1000,
        2000,
      );
      return state;
    }))!;
    addTearDown(app.library.db.close);
    await tester.pumpWidget(
      AppScope(
        state: app,
        child: MaterialApp(
          navigatorObservers: [routeObserver],
          home: const HomeShell(),
        ),
      ),
    );
    // 片库走真实 SQLite，假时钟等不到它；交替放行真实时间与重绘。
    Future<void> settle() async {
      for (var i = 0; i < 6; i++) {
        await tester.runAsync(
          () => Future<void>.delayed(const Duration(milliseconds: 40)),
        );
        await tester.pump(const Duration(milliseconds: 120));
      }
    }

    await settle();
    expect(find.text('第一部'), findsAtLeastNWidgets(1));
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(320, 640);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    tester.platformDispatcher.textScaleFactorTestValue = 1.6;
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    await settle();
    expect(tester.takeException(), isNull, reason: '小屏大字首页不能溢出');
    tester.platformDispatcher.clearTextScaleFactorTestValue();
    await settle();
    final context = tester.element(find.byType(HomeShell));
    Navigator.of(context)
        .push(MaterialPageRoute<void>(builder: (_) => const Scaffold()));
    await tester.pumpAndSettle();
    await tester.runAsync(
      () => app.library.remember(
        app.sourceId,
        const Film(id: '2', title: '第二部'),
        0,
        0,
        1000,
        2000,
      ),
    );
    await settle();
    expect(
      find.text('第二部', skipOffstage: false),
      findsNothing,
      reason: '播放期间不轮询片库',
    );
    Navigator.of(context).pop();
    await settle();
    expect(find.text('第二部'), findsAtLeastNWidgets(1));
    await tester.tap(find.text('片库'));
    await settle();
    await tester.tap(find.text('历史'));
    await settle();
    await tester.tap(
      find.descendant(
        of: find.widgetWithText(Card, '第二部'),
        matching: find.byTooltip('移除记录'),
      ),
    );
    await settle();
    expect(find.text('第二部'), findsNothing);
    await tester.tap(find.text('首页'));
    await settle();
    expect(find.text('第二部'), findsNothing, reason: '在片库移除的记录不能留在首页');
    expect(find.text('第一部'), findsAtLeastNWidgets(1));
    await tester.runAsync(() => app.library.clearHistory());
    await settle();
    expect(find.text('继续观看'), findsNothing);
    expect(tester.takeException(), isNull);
  });
}
