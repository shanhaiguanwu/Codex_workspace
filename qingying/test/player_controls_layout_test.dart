import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:media_kit/media_kit.dart';
import 'package:qingying/platform/native_bridge.dart';
import 'package:qingying/ui/player_controls.dart';

// A layout test must not start a native decoder or access media/network services.
class _LayoutPlayer implements Player {
  final rates = <double>[];

  @override
  Future<void> setRate(double value) async => rates.add(value);

  @override
  final state = PlayerState(
    playing: true,
    position: const Duration(minutes: 5),
    duration: const Duration(minutes: 42),
  );
  @override
  final stream = _LayoutStreams();
  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _LayoutStreams implements PlayerStream {
  @override
  Stream<Duration> get position => const Stream.empty();
  @override
  Stream<Duration> get duration => const Stream.empty();
  @override
  Stream<bool> get playing => const Stream.empty();
  @override
  Stream<bool> get buffering => const Stream.empty();
  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

void main() {
  final boundaryKey = GlobalKey();

  setUp(() {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(
          NativeBridge.channel,
          (_) async => {'brightness': .5, 'volume': .5},
        );
  });
  tearDown(() {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(NativeBridge.channel, null);
  });

  Future<void> show(
    WidgetTester tester,
    PlaybackPresentation presentation, {
    required bool fullscreen,
    Size size = const Size(800, 450),
    double scale = 1,
    VoidCallback? onFull,
    VoidCallback? onNext,
    bool danmakuEnabled = true,
    VoidCallback? onToggleDanmaku,
    VoidCallback? onSendDanmaku,
    Player? player,
  }) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = size;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(
      MaterialApp(
        theme: ThemeData.dark(useMaterial3: true),
        home: MediaQuery(
          data: MediaQueryData(
            size: size,
            textScaler: TextScaler.linear(scale),
          ),
          child: RepaintBoundary(
            key: boundaryKey,
            child: Material(
              color: Colors.black,
              child: PlayerControls(
                player: player ?? _LayoutPlayer(),
                presentation: presentation,
                title: '清影播放布局 · 测试影片 第一集',
                fullscreen: fullscreen,
                onFullscreen: onFull ?? () {},
                onChoose: () {},
                onChooseSource: () {},
                onNext: onNext ?? () {},
                onPictureInPicture: () {},
                onSleep: () {},
                onCast: () {},
                onSkipSegments: () {},
                danmakuEnabled: danmakuEnabled,
                onToggleDanmaku: onToggleDanmaku ?? () {},
                onDanmakuSettings: () {},
                onSendDanmaku: onSendDanmaku ?? () {},
                onSeek: (_) {},
                onPlaying: (_) {},
              ),
            ),
          ),
        ),
      ),
    );
    await tester.pump();
  }

  testWidgets('非全屏只显示底部播放、进度和全屏入口', (tester) async {
    final presentation = PlaybackPresentation();
    var entered = false;
    await show(
      tester,
      presentation,
      fullscreen: false,
      size: const Size(360, 203),
      onFull: () => entered = true,
    );
    expect(find.byKey(const ValueKey('player-top-bar')), findsNothing);
    expect(find.byTooltip('下一集'), findsNothing);
    expect(find.byTooltip('画面比例'), findsNothing);
    expect(find.byTooltip('锁定触控'), findsNothing);
    final play = tester.getCenter(find.byTooltip('暂停播放'));
    final progress = tester.getCenter(
      find.byKey(const ValueKey('player-progress')),
    );
    final full = tester.getCenter(find.byTooltip('全屏播放'));
    expect(play.dx, lessThan(progress.dx));
    expect(progress.dx, lessThan(full.dx));
    expect((play.dy - full.dy).abs(), lessThan(2));
    expect(play.dy, greaterThan(160));
    await tester.tap(find.byTooltip('全屏播放'));
    await tester.pump(const Duration(milliseconds: 350));
    expect(entered, isTrue);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    presentation.dispose();
  });

  testWidgets('全屏顶部工具、左侧锁按钮和底部操作排列与证据一致', (tester) async {
    final presentation = PlaybackPresentation();
    var next = 0;
    await show(tester, presentation, fullscreen: true, onNext: () => next++);
    final top = tester.getRect(find.byKey(const ValueKey('player-top-bar')));
    final lock = tester.getCenter(find.byTooltip('锁定触控'));
    final progress = tester.getRect(
      find.byKey(const ValueKey('player-progress')),
    );
    final progressRow = tester.getRect(
      find.byKey(const ValueKey('player-full-progress-row')),
    );
    final actionRow = tester.getRect(
      find.byKey(const ValueKey('player-full-actions')),
    );
    expect(actionRow.top - progressRow.bottom, closeTo(12, .01));
    final currentTime = tester.getRect(find.text('05:00'));
    final totalTime = tester.getRect(find.text('42:00'));
    expect(currentTime.left - progressRow.left, closeTo(16, .01));
    expect(progress.left - currentTime.right, closeTo(16, .01));
    expect(totalTime.left - progress.right, closeTo(16, .01));
    expect(progressRow.right - totalTime.right, closeTo(12, .01));
    expect(top.bottom, lessThan(80));
    expect(lock.dx, lessThan(60));
    expect(lock.dy, closeTo(225, 1));
    final tools = ['小窗播放', '定时停止', '画面比例', '投屏'];
    for (var i = 0; i < tools.length; i++) {
      final center = tester.getCenter(find.byTooltip(tools[i]));
      expect(center.dy, lessThan(80));
      if (i > 0) {
        expect(
          center.dx,
          greaterThan(tester.getCenter(find.byTooltip(tools[i - 1])).dx),
        );
      }
    }
    final actions = [
      find.byTooltip('暂停播放'),
      find.byTooltip('下一集'),
      find.byKey(const ValueKey('player-danmaku-bar')),
      find.byTooltip('跳过片头片尾'),
      find.byTooltip('播放器倍速'),
      find.byTooltip('切换播放源'),
      find.byTooltip('选集'),
    ];
    for (var i = 0; i < actions.length; i++) {
      final center = tester.getCenter(actions[i]);
      expect(center.dy, greaterThan(progress.bottom));
      if (i > 0) {
        expect(center.dx, greaterThan(tester.getCenter(actions[i - 1]).dx));
      }
    }
    expect(find.byTooltip('暂停播放'), findsOneWidget);
    await tester.tap(find.byTooltip('下一集'));
    await tester.pump(const Duration(milliseconds: 350));
    expect(next, 1);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    presentation.dispose();
  });

  testWidgets('关闭弹幕后收起设置和输入，开启后恢复弹性输入区域且右侧操作不移位', (tester) async {
    final presentation = PlaybackPresentation();
    var enabled = false;
    var sent = 0;
    await show(
      tester,
      presentation,
      fullscreen: true,
      danmakuEnabled: enabled,
      onToggleDanmaku: () => enabled = true,
    );
    final skip = tester.getRect(find.byTooltip('跳过片头片尾'));
    expect(find.byTooltip('弹幕设置'), findsNothing);
    expect(find.byKey(const ValueKey('player-danmaku-entry')), findsNothing);
    await tester.tap(find.byTooltip('开启弹幕'));
    await tester.pump(const Duration(milliseconds: 350));
    expect(enabled, isTrue);
    await show(
      tester,
      presentation,
      fullscreen: true,
      danmakuEnabled: enabled,
      onSendDanmaku: () => sent++,
    );
    final settings = tester.getRect(find.byTooltip('弹幕设置'));
    final entry = tester.getRect(
      find.byKey(const ValueKey('player-danmaku-entry')),
    );
    final placeholder = tester.getRect(find.text('说点什么吧...'));
    expect(entry.left, greaterThanOrEqualTo(settings.right));
    expect(entry.right, lessThanOrEqualTo(skip.left));
    expect(placeholder.left - entry.left, closeTo(16, .01));
    expect(tester.getRect(find.byTooltip('跳过片头片尾')), skip);
    await tester.tap(find.byKey(const ValueKey('player-danmaku-entry')));
    await tester.pump(const Duration(milliseconds: 350));
    expect(sent, 1);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    presentation.dispose();
  });

  testWidgets('长按提示在顶部居中且使用轻透明背景，松手恢复选定倍速', (tester) async {
    final presentation = PlaybackPresentation()..speed(1.5);
    final player = _LayoutPlayer();
    await show(tester, presentation, fullscreen: true, player: player);
    final gesture = await tester.startGesture(const Offset(350, 210));
    await tester.pump(const Duration(milliseconds: 800));
    final hint = tester.getRect(find.byKey(const ValueKey('player-hold-hint')));
    expect(hint.center.dx, closeTo(400, .01));
    expect(hint.top, closeTo(64, .01));
    expect(hint.bottom, lessThan(450 / 2));
    final decoration =
        tester
                .widget<DecoratedBox>(
                  find.byKey(const ValueKey('player-hold-hint')),
                )
                .decoration
            as BoxDecoration;
    expect(decoration.color!.a, lessThanOrEqualTo(.27));
    expect(find.text('3x快进中'), findsOneWidget);
    expect(find.byKey(const ValueKey('player-top-bar')), findsNothing);
    expect(player.rates.last, 3);
    await gesture.up();
    await tester.pump();
    expect(find.byKey(const ValueKey('player-hold-hint')), findsNothing);
    expect(player.rates.last, 1.5);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    presentation.dispose();
  });

  testWidgets('锁定仅保留左侧解锁入口，隐藏后点击画面可唤出', (tester) async {
    final presentation = PlaybackPresentation();
    await show(tester, presentation, fullscreen: true);
    await tester.tap(find.byTooltip('锁定触控'));
    await tester.pump(const Duration(milliseconds: 350));
    expect(find.byKey(const ValueKey('player-top-bar')), findsNothing);
    expect(find.byKey(const ValueKey('player-full-bottom-bar')), findsNothing);
    expect(find.byTooltip('解锁触控'), findsOneWidget);
    await tester.pump(const Duration(seconds: 5));
    expect(find.byTooltip('解锁触控'), findsNothing);
    await tester.tapAt(const Offset(600, 200));
    await tester.pump();
    await tester.tap(find.byTooltip('解锁触控'));
    await tester.pump(const Duration(milliseconds: 350));
    expect(presentation.locked, isFalse);
    expect(
      find.byKey(const ValueKey('player-full-bottom-bar')),
      findsOneWidget,
    );
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    presentation.dispose();
  });

  testWidgets('窄横屏大字体无溢出且可以滚动到选集', (tester) async {
    final presentation = PlaybackPresentation();
    await show(
      tester,
      presentation,
      fullscreen: true,
      size: const Size(480, 270),
      scale: 1.6,
    );
    expect(tester.takeException(), isNull);
    final scroll = find.descendant(
      of: find.byKey(const ValueKey('player-full-bottom-bar')),
      matching: find.byType(SingleChildScrollView),
    );
    await tester.drag(scroll, const Offset(-650, 0));
    await tester.pump(const Duration(milliseconds: 350));
    expect(find.byTooltip('选集').hitTestable(), findsOneWidget);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    presentation.dispose();
  });
}
