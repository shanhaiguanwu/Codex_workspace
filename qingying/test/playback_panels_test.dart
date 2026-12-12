import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:qingying/domain/models.dart';
import 'package:qingying/ui/playback_panels.dart';

const film = Film(
  id: 'layout',
  title: '布局测试',
  lines: [
    PlayLine('线路一', [
      Episode('第一集', '1'),
      Episode('第二集', '2'),
      Episode('第三集', '3'),
    ]),
    PlayLine('线路二', [Episode('第一集', '4'), Episode('第二集', '5')]),
    PlayLine('空线路', []),
  ],
);

void main() {
  PlaybackSelection? selection;

  Future<void> open(
    WidgetTester tester, {
    bool fullscreen = true,
    bool light = false,
    bool chooseSource = false,
    int episode = 1,
    Size size = const Size(800, 450),
    double scale = 1,
  }) async {
    selection = null;
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = size;
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    await tester.pumpWidget(
      MaterialApp(
        theme: light
            ? ThemeData.light(useMaterial3: true)
            : ThemeData.dark(useMaterial3: true),
        builder: (context, child) => MediaQuery(
          data: MediaQuery.of(context)
              .copyWith(textScaler: TextScaler.linear(scale)),
          child: child!,
        ),
        home: Scaffold(
          body: Builder(
            builder: (context) => Center(
              child: TextButton(
                onPressed: () async {
                  selection = await showPlaybackPicker(
                    context: context,
                    film: film,
                    line: 0,
                    episode: episode,
                    fullscreen: fullscreen,
                    chooseSource: chooseSource,
                  );
                },
                child: const Text('打开'),
              ),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('打开'));
    await tester.pumpAndSettle();
  }

  testWidgets('浅色应用中的全屏选集和换线面板均使用深色背景', (tester) async {
    for (final chooseSource in [true, false]) {
      await open(tester, chooseSource: chooseSource, light: true);
      final material = tester.widget<Material>(
        find
            .descendant(
              of: find.byKey(const ValueKey('player-right-panel')),
              matching: find.byType(Material),
            )
            .first,
      );
      expect(
        ThemeData.estimateBrightnessForColor(material.color!),
        Brightness.dark,
      );
      await tester.binding.handlePopRoute();
      await tester.pumpAndSettle();
      await tester.pumpWidget(const SizedBox());
    }
  });

  testWidgets('全屏播放源从右侧展开为独立竖向列表，换源返回续播选择', (tester) async {
    await open(tester, chooseSource: true);
    final panel = tester.getRect(
      find.byKey(const ValueKey('player-right-panel')),
    );
    expect(panel, const Rect.fromLTWH(440, 0, 360, 450));
    expect(find.byType(BottomSheet), findsNothing);
    expect(find.byKey(const ValueKey('player-episode-list')), findsNothing);
    final first = tester.getRect(find.byKey(const ValueKey('player-source-0')));
    final second = tester.getRect(
      find.byKey(const ValueKey('player-source-1')),
    );
    expect(first.left, closeTo(second.left, .01));
    expect(first.bottom, lessThan(second.top));
    expect(
      tester
          .widget<ChoiceChip>(find.byKey(const ValueKey('player-source-0')))
          .selected,
      isTrue,
    );
    expect(find.text('当前线路'), findsOneWidget);
    expect(find.text('备用线路'), findsOneWidget);
    expect(find.text('空线路'), findsNothing);
    await tester.tap(find.byKey(const ValueKey('player-source-1')));
    await tester.pumpAndSettle();
    expect(selection, (1, 1, true));
    expect(find.byKey(const ValueKey('player-right-panel')), findsNothing);
    expect(tester.takeException(), isNull);
  });

  test('当前线路置顶，移除同地址和缺集项，保留不同请求头与解析器', () {
    const sample = Film(
      id: 'a',
      title: '片名',
      lines: [
        PlayLine('重复', [Episode('第2集', 'shared')], {'siteId': '1'}),
        PlayLine('缺集', [Episode('第1集', 'other')]),
        PlayLine(
          '当前',
          [Episode('第1集', 'first'), Episode('第02集', 'shared')],
          {'siteId': '2'},
        ),
        PlayLine('备用', [Episode('EP2', 'different'), Episode('EP1', 'second')]),
        PlayLine(
          '请求头',
          [
            Episode('第2集', 'shared', {'Referer': 'other'}),
          ],
          {'siteId': '3'},
        ),
        PlayLine('解析一', [Episode('第2集', 'id')], {'parse_api': 'a'}),
        PlayLine('解析二', [Episode('第2集', 'id')], {'parse_api': 'b'}),
      ],
    );
    expect(playbackSources(sample, 2, 1), [
      (2, 1, true),
      (3, 0, true),
      (4, 0, true),
      (5, 0, true),
      (6, 0, true),
    ]);
  });

  testWidgets('只展示对应集数，当前集无备选时不显示备用分组', (tester) async {
    await open(
      tester,
      chooseSource: true,
      episode: 2,
      fullscreen: false,
      size: const Size(360, 720),
    );
    expect(find.text('线路一'), findsOneWidget);
    expect(find.text('线路二'), findsNothing);
    expect(find.text('备用线路'), findsNothing);
    expect(tester.getSize(find.byType(BottomSheet)).height, lessThan(360));
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
  });

  testWidgets('选集单列排序不混入线路，倒序选择仍返回真实集索引', (tester) async {
    await open(tester);
    expect(find.byKey(const ValueKey('player-source-list')), findsNothing);
    final first = tester.getRect(
      find.byKey(const ValueKey('player-episode-0')),
    );
    final second = tester.getRect(
      find.byKey(const ValueKey('player-episode-1')),
    );
    expect(first.left, closeTo(second.left, .01));
    expect(first.bottom, lessThan(second.top));
    expect(
      tester
          .widget<ChoiceChip>(find.byKey(const ValueKey('player-episode-1')))
          .selected,
      isTrue,
    );
    await tester.tap(find.byTooltip('正序'));
    await tester.pump();
    expect(
      tester.getTopLeft(find.byKey(const ValueKey('player-episode-2'))).dy,
      lessThan(
        tester.getTopLeft(find.byKey(const ValueKey('player-episode-0'))).dy,
      ),
    );
    await tester.tap(find.byKey(const ValueKey('player-episode-2')));
    await tester.pumpAndSettle();
    expect(selection, (0, 2, false));
    expect(tester.takeException(), isNull);
  });

  testWidgets('选集保留上一集功能，关闭面板不触发选择', (tester) async {
    await open(tester);
    await tester.tap(find.byTooltip('上一集'));
    await tester.pumpAndSettle();
    expect(selection, (0, 0, false));
    await tester.pumpWidget(const SizedBox());
    await open(tester);
    await tester.tapAt(const Offset(100, 200));
    await tester.pumpAndSettle();
    expect(selection, isNull);
    expect(find.byKey(const ValueKey('player-right-panel')), findsNothing);
  });

  testWidgets('竖屏保留底部展开，窄屏大字的右侧面板不会溢出', (tester) async {
    await open(
      tester,
      fullscreen: false,
      chooseSource: true,
      size: const Size(360, 720),
      scale: 1.6,
    );
    expect(find.byType(BottomSheet), findsOneWidget);
    expect(find.byKey(const ValueKey('player-right-panel')), findsNothing);
    expect(tester.takeException(), isNull);
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    await tester.pumpWidget(const SizedBox());
    await open(tester, size: const Size(480, 270), scale: 1.6);
    final panel = tester.getRect(
      find.byKey(const ValueKey('player-right-panel')),
    );
    expect(panel.right, 480);
    expect(panel.height, 270);
    expect(tester.takeException(), isNull);
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
  });
}
