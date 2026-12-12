// 一次性界面预览：把真实页面渲染成 PNG，供人工核对新界面。核对后即可删除。
import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart' show inMemoryDatabasePath;
import 'package:qingying/app_state.dart';
import 'package:qingying/data/catalog.dart';
import 'package:qingying/data/library_store.dart';
import 'package:qingying/domain/models.dart';
import 'package:qingying/ui/shell.dart';
import 'package:qingying/ui/theme.dart';

class _FakeProvider extends CatalogProvider {
  final bool pending;
  final pendingBrowse = Completer<void>();
  _FakeProvider({this.pending = false});
  @override
  final SourceConfig config = const SourceConfig(
    name: '多源直连',
    endpoint: 'https://example.test/api',
    kind: 'direct',
  );
  static final films = [
    for (var i = 0; i < 8; i++)
      Film(
        id: '$i',
        title: ['嫁金钗', '美人余', '小城良方', '兰香如故', '玉簟秋', '魅影神捕', '沉默的真相', '漫长的季节'][i],
        year: '${2020 + i}',
        area: i.isEven ? '中国大陆' : '中国香港',
        genre: '剧情',
        remarks: i.isEven ? '更新至第${10 + i}集' : '完结',
        score: i.isEven ? '8.$i' : '',
        description:
            '这是一段足够长的剧情简介，用来检查简介卡片的折叠与展开是否正常显示。它会超过三行的长度，从而出现展开按钮。',
        actors: '演员甲,演员乙,演员丙,演员丁,演员戊,演员己,演员庚,演员辛',
        director: '导演某',
        lines: [
          PlayLine('线路一', [
            for (var e = 1; e <= 12; e++)
              Episode('第${e.toString().padLeft(2, '0')}集', 'https://example.test/$e'),
          ]),
          PlayLine('线路二', [
            for (var e = 1; e <= 12; e++)
              Episode('第${e.toString().padLeft(2, '0')}集', 'https://example.test/b$e'),
          ]),
        ],
      ),
  ];
  @override
  Future<List<Category>> categories() async => const [
    Category('1', '电影', {
      'class': ['剧情', '动作', '悬疑'],
      'area': ['中国大陆', '中国香港', '日本'],
    }),
    Category('2', '剧集'),
    Category('3', '综艺'),
    Category('4', '动漫'),
  ];
  @override
  Future<CatalogPage> browse({
    String category = '',
    String query = '',
    int page = 1,
    Map<String, String> filters = const {},
  }) async {
    if (pending) await pendingBrowse.future;
    return CatalogPage(films, 1, 3);
  }

  @override
  Future<Film> detail(Film film) async => film;
}

void main() {
  setUpAll(() async {
    final bytes = await File(r'C:\Windows\Fonts\simhei.ttf').readAsBytes();
    await (FontLoader('SimHei')
          ..addFont(Future.value(ByteData.sublistView(bytes))))
        .load();
    final root = Platform.environment['FLUTTER_ROOT'] ?? '.local/flutter-sdk';
    final icons = await File(
      '$root/bin/cache/artifacts/material_fonts/materialicons-regular.otf',
    ).readAsBytes();
    await (FontLoader('MaterialIcons')
          ..addFont(Future.value(ByteData.sublistView(icons))))
        .load();
  });

  Future<AppState> createApp({bool pending = false}) async {
    // ignore: invalid_use_of_visible_for_testing_member
    SharedPreferences.setMockInitialValues({});
    final app = AppState(
      await SharedPreferences.getInstance(),
      await LibraryStore.open(databasePath: inMemoryDatabasePath),
    );
    app.provider = _FakeProvider(pending: pending);
    for (var i = 0; i < 3; i++) {
      await app.library.remember(
        app.sourceId,
        _FakeProvider.films[i],
        0,
        1,
        754000 - i * 200000,
        1500000,
      );
    }
    await app.library.toggleFavorite(app.sourceId, _FakeProvider.films[1]);
    await app.library.toggleFavorite(app.sourceId, _FakeProvider.films[4]);
    // Mock inserts can share a millisecond. Give each card a stable order.
    for (final table in ['history', 'favorites']) {
      await app.library.db.execute('UPDATE $table SET updated = rowid');
    }
    addTearDown(app.library.db.close);
    return app;
  }

  // 片库走真实 SQLite，测试的假时钟等不到它；交替放行真实时间与重绘。
  Future<void> settle(WidgetTester tester) async {
    for (var i = 0; i < 6; i++) {
      await tester.runAsync(
        () => Future<void>.delayed(const Duration(milliseconds: 40)),
      );
      await tester.pump(const Duration(milliseconds: 120));
    }
  }

  Future<void> pump(
    WidgetTester tester,
    AppState app, {
    bool dark = false,
    Size size = const Size(390, 844),
    double ratio = 2,
  }) async {
    tester.view.physicalSize = size * ratio;
    tester.view.devicePixelRatio = ratio;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final lightTheme = buildTheme(Brightness.light);
    final darkTheme = buildTheme(Brightness.dark);
    await tester.pumpWidget(
      AppScope(
        state: app,
        child: RepaintBoundary(
          key: const ValueKey('preview'),
          child: MaterialApp(
            debugShowCheckedModeBanner: false,
            theme: lightTheme.copyWith(
              textTheme: lightTheme.textTheme.apply(fontFamily: 'SimHei'),
            ),
            darkTheme: darkTheme.copyWith(
              textTheme: darkTheme.textTheme.apply(fontFamily: 'SimHei'),
            ),
            themeMode: dark ? ThemeMode.dark : ThemeMode.light,
            navigatorObservers: [routeObserver],
            home: const HomeShell(),
          ),
        ),
      ),
    );
    await tester.pump();
    await settle(tester);
  }

  Future<void> shoot(WidgetTester tester, String name) async {
    expect(tester.takeException(), isNull, reason: name);
    await expectLater(
      find.byKey(const ValueKey('preview')),
      matchesGoldenFile('.fixtures/ui-redesign/$name.png'),
    );
  }

  testWidgets('手机浅色：首页、片库、我的、搜索', (tester) async {
    final app = (await tester.runAsync(createApp))!;
    await pump(tester, app);
    await shoot(tester, 'home-light');
    await tester.tap(find.text('片库'));
    await settle(tester);
    await shoot(tester, 'library-favorites-light');
    await tester.tap(find.text('历史'));
    await settle(tester);
    await shoot(tester, 'library-history-light');
    await tester.tap(find.text('缓存'));
    await settle(tester);
    await shoot(tester, 'library-downloads-light');
    await tester.tap(find.text('我的'));
    await settle(tester);
    await shoot(tester, 'profile-light');
    await tester.tap(find.text('首页'));
    await settle(tester);
    await tester.tap(find.text('搜索电影、剧集、动漫…'));
    await settle(tester);
    await tester.enterText(find.byType(TextField), '测试');
    await tester.testTextInput.receiveAction(TextInputAction.search);
    await settle(tester);
    await shoot(tester, 'search-light');
  });

  testWidgets('手机深色：首页与我的', (tester) async {
    final app = (await tester.runAsync(createApp))!;
    await pump(tester, app, dark: true);
    await shoot(tester, 'home-dark');
    await tester.tap(find.text('我的'));
    await settle(tester);
    await shoot(tester, 'profile-dark');
  });

  testWidgets('加载中骨架屏', (tester) async {
    final app = (await tester.runAsync(() => createApp(pending: true)))!;
    await pump(tester, app);
    await shoot(tester, 'home-loading-light');
    (app.provider as _FakeProvider).pendingBrowse.complete();
    await settle(tester);
  });

  testWidgets('宽屏侧栏与小屏手机', (tester) async {
    final app = (await tester.runAsync(createApp))!;
    await pump(tester, app, size: const Size(1280, 800), ratio: 1);
    await shoot(tester, 'home-wide-light');
    await pump(tester, app, size: const Size(320, 640));
    await shoot(tester, 'home-small-light');
    await tester.tap(find.text('我的'));
    await settle(tester);
    await shoot(tester, 'profile-small-light');
  });
}
