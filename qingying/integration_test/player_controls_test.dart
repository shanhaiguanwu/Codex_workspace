import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:media_kit/media_kit.dart';
import 'package:media_kit_video/media_kit_video.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:qingying/app_state.dart';
import 'package:qingying/data/library_store.dart';
import 'package:qingying/data/catalog.dart';
import 'package:qingying/domain/models.dart';
import 'package:qingying/platform/native_bridge.dart';
import 'package:qingying/ui/movie_page.dart';
import 'package:qingying/ui/player_controls.dart';

// Deliberately inject the exact decoder event into the real player's stream.
// No production error-injection API is added to the application.
// ignore_for_file: invalid_use_of_protected_member

class FailingLineProvider extends MacCmsProvider {
  FailingLineProvider()
    : super(
        const SourceConfig(
          name: '本地切线验收',
          endpoint: 'http://10.0.2.2:18765/api',
        ),
      );
  @override
  Future<Film> detail(Film film) async => film;
  @override
  Future<Episode> resolveEpisode(
    Film film,
    PlayLine line,
    Episode episode,
  ) async {
    if (line.name == '失败线路') {
      throw const FormatException('媒体服务器拒绝播放（HTTP 403），请切换线路');
    }
    return episode;
  }
}

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  Future<void> until(
    WidgetTester tester,
    bool Function() ready, {
    int seconds = 25,
  }) async {
    final end = DateTime.now().add(Duration(seconds: seconds));
    while (!ready()) {
      if (DateTime.now().isAfter(end)) throw TestFailure('播放器控制等待超时');
      await tester.pump(const Duration(milliseconds: 250));
    }
  }

  Finder getSurface() => find.byKey(const ValueKey('player-gesture-surface'));
  Future<void> showControls(WidgetTester tester) async {
    if (find.byKey(const ValueKey('player-progress')).evaluate().isEmpty &&
        find.byTooltip('解锁触控').evaluate().isEmpty) {
      final box = tester.getRect(getSurface());
      await tester.tapAt(
        Offset(box.left + box.width * .35, box.top + box.height * .4),
      );
      await tester.pump(const Duration(milliseconds: 400));
    }
  }

  Future<void> click(WidgetTester tester, Finder finder) async {
    await until(tester, () {
      try {
        return finder.evaluate().isNotEmpty;
      } on StateError {
        return false;
      }
    });
    await tester.ensureVisible(finder);
    await tester.pump();
    await until(tester, () => finder.hitTestable().evaluate().isNotEmpty);
    await tester.tap(finder.hitTestable().first);
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 350));
    await tester.pump();
  }

  testWidgets('TCP 告警不误报，手势/锁定/比例/全屏选集切线及原位重试', (tester) async {
    MediaKit.ensureInitialized();
    SharedPreferences.setMockInitialValues({});
    final state = AppState(
      await SharedPreferences.getInstance(),
      await LibraryStore.open(),
    );
    state.autoNext = false;
    await state.library.db.delete(
      'history',
      where: 'key=?',
      whereArgs: ['${state.sourceId}::controls-acceptance'],
    );
    const film = Film(
      id: 'controls-acceptance',
      title: '播放器功能验收',
      lines: [
        PlayLine('线路一', [
          Episode('第一集', 'http://10.0.2.2:18765/bee.mp4?line=one&ep=1'),
          Episode('第二集', 'http://10.0.2.2:18765/bee.mp4?line=one&ep=2'),
        ]),
        PlayLine('线路二', [
          Episode('第一集', 'http://10.0.2.2:18765/bee.mp4?line=two&ep=1'),
          Episode('第二集', 'http://10.0.2.2:18765/bee.mp4?line=two&ep=2'),
        ]),
      ],
    );
    await tester.pumpWidget(
      MaterialApp(
        home: MoviePage(app: state, initial: film, local: true),
      ),
    );
    await until(tester, () => find.byType(Video).evaluate().isNotEmpty);
    final player = tester
        .widget<Video>(find.byType(Video).first)
        .controller
        .player;
    await until(tester, () => player.state.position.inMilliseconds > 2000);
    player.platform!.errorController.add('tcp: ffurl_read returned 0xffffff99');
    final beforeWarning = player.state.position;
    for (var i = 0; i < 24; i++) {
      await tester.pump(const Duration(milliseconds: 250));
    }
    expect(player.state.position, greaterThan(beforeWarning));
    expect(find.text('视频暂时无法继续播放，请重试续播或切换线路。'), findsNothing);

    await showControls(tester);
    await click(tester, find.byTooltip('全屏播放'));
    await until(tester, () => find.byTooltip('退出全屏播放').evaluate().isNotEmpty);
    await click(tester, find.byTooltip('播放器倍速'));
    await click(tester, find.widgetWithText(PopupMenuItem<double>, '1.5×'));
    await until(tester, () => player.state.rate == 1.5);
    final box = tester.getRect(getSurface());
    final hold = await tester.startGesture(
      Offset(box.left + box.width * .4, box.top + box.height * .4),
    );
    await tester.pump(const Duration(milliseconds: 800));
    await until(tester, () => player.state.rate == 3);
    await hold.up();
    await tester.pump();
    await until(tester, () => player.state.rate == 1.5);
    final seekFrom = player.state.position;
    await tester.dragFrom(
      Offset(box.left + box.width * .35, box.top + box.height * .4),
      Offset(box.width * .2, 0),
    );
    await tester.pump();
    await until(
      tester,
      () => player.state.position > seekFrom + const Duration(seconds: 3),
    );

    final levels = await NativeBridge.invoke<Map>('mediaLevels');
    final initialBrightness = (levels!['brightness'] as num).toDouble();
    final initialVolume = (levels['volume'] as num).toDouble();
    await tester.dragFrom(
      Offset(box.left + box.width * .2, box.top + box.height * .5),
      Offset(0, initialBrightness > .7 ? 70 : -70),
    );
    await tester.pump(const Duration(milliseconds: 300));
    await tester.dragFrom(
      Offset(box.left + box.width * .8, box.top + box.height * .5),
      Offset(0, initialVolume > .5 ? 70 : -70),
    );
    await tester.pump(const Duration(milliseconds: 300));
    final changedLevels = await NativeBridge.invoke<Map>('mediaLevels');
    expect(
      ((changedLevels!['brightness'] as num) - initialBrightness).abs(),
      greaterThan(.1),
    );
    expect(
      ((changedLevels['volume'] as num) - initialVolume).abs(),
      greaterThan(.05),
    );

    await showControls(tester);
    for (final mode in VideoFitMode.values) {
      await click(tester, find.byTooltip('画面比例'));
      await click(
        tester,
        find.widgetWithText(PopupMenuItem<VideoFitMode>, mode.label),
      );
      final configured = tester.widget<Video>(find.byType(Video).first);
      expect(configured.fit, mode.fit);
      expect(configured.aspectRatio, mode.aspectRatio);
    }
    debugPrint('ACCEPT_ASPECTS count=5');
    await click(tester, find.byTooltip('画面比例'));
    await click(
      tester,
      find.widgetWithText(PopupMenuItem<VideoFitMode>, '4:3'),
    );
    expect(tester.widget<Video>(find.byType(Video).first).aspectRatio, 4 / 3);
    await click(tester, find.byTooltip('退出全屏播放'));
    await until(tester, () => find.byTooltip('全屏播放').evaluate().isNotEmpty);
    expect(tester.widget<Video>(find.byType(Video).first).aspectRatio, 4 / 3);
    await click(tester, find.byTooltip('全屏播放'));
    await until(tester, () => find.byTooltip('退出全屏播放').evaluate().isNotEmpty);
    expect(tester.widget<Video>(find.byType(Video).first).aspectRatio, 4 / 3);
    await click(tester, find.byTooltip('锁定触控'));
    expect(find.byTooltip('画面比例'), findsNothing);
    final lockedPosition = player.state.position;
    final lockedBox = tester.getRect(getSurface());
    await tester.dragFrom(lockedBox.center, Offset(lockedBox.width * .3, 0));
    await tester.pump(const Duration(milliseconds: 300));
    expect(
      player.state.position - lockedPosition,
      lessThan(const Duration(seconds: 3)),
    );
    await tester.binding.handlePopRoute();
    await tester.pump();
    expect(find.byTooltip('解锁触控'), findsOneWidget);
    await click(tester, find.byTooltip('解锁触控'));

    await player.seek(const Duration(seconds: 12));
    await tester.pump(const Duration(milliseconds: 500));
    await click(tester, find.byTooltip('切换播放源'));
    await click(tester, find.text('线路二').hitTestable().last);
    await until(
      tester,
      () =>
          player.state.playlist.medias.isNotEmpty &&
          player.state.playlist.medias.first.uri.contains('line=two') &&
          player.state.position.inSeconds >= 11,
    );
    await showControls(tester);
    await click(tester, find.byTooltip('选集'));
    await click(tester, find.text('第二集').hitTestable().last);
    await until(
      tester,
      () =>
          player.state.playlist.medias.isNotEmpty &&
          player.state.playlist.medias.first.uri.contains('ep=2') &&
          player.state.position.inMilliseconds > 500,
    );
    await showControls(tester);
    await click(tester, find.byTooltip('选集'));
    await click(tester, find.byTooltip('上一集'));
    await until(
      tester,
      () =>
          player.state.playlist.medias.isNotEmpty &&
          player.state.playlist.medias.first.uri.contains('ep=1'),
    );
    await showControls(tester);
    await click(tester, find.byTooltip('退出全屏播放'));
    await until(tester, () => find.byType(AppBar).evaluate().isNotEmpty);

    await player.seek(const Duration(seconds: 15));
    await tester.pump(const Duration(milliseconds: 500));
    await player.pause(); // Simulate a stopped decoder while the user still wants playback.
    player.platform!.errorController.add('tcp: ffurl_read returned 0xffffff99');
    await tester.pump(const Duration(seconds: 7));
    await until(tester, () => find.text('重新连接并续播').evaluate().isNotEmpty);
    await click(tester, find.text('重新连接并续播'));
    await until(
      tester,
      () => player.state.playing && player.state.position.inSeconds >= 14,
    );
    expect(find.text('视频暂时无法继续播放，请重试续播或切换线路。'), findsNothing);
    await tester.pumpWidget(const MaterialApp(home: SizedBox()));
    await tester.pump(const Duration(milliseconds: 500));
  }, timeout: const Timeout(Duration(minutes: 4)));

  testWidgets('新线路解析失败时保留原线路与实际播放', (tester) async {
    MediaKit.ensureInitialized();
    SharedPreferences.setMockInitialValues({});
    final state = AppState(
      await SharedPreferences.getInstance(),
      await LibraryStore.open(),
    );
    state.provider = FailingLineProvider();
    state.autoNext = false;
    const film = Film(
      id: 'line-failure',
      title: '切线失败验收',
      lines: [
        PlayLine('可用线路', [
          Episode('正片', 'http://10.0.2.2:18765/bee.mp4?original=1'),
        ]),
        PlayLine('失败线路', [Episode('正片', 'opaque-invalid')]),
      ],
    );
    await state.library.db.delete(
      'history',
      where: 'key=?',
      whereArgs: [state.library.key(state.sourceId, film)],
    );
    await tester.pumpWidget(
      MaterialApp(
        key: UniqueKey(),
        home: MoviePage(app: state, initial: film),
      ),
    );
    await until(tester, () => find.byType(Video).evaluate().isNotEmpty);
    final player = tester
        .widget<Video>(find.byType(Video).first)
        .controller
        .player;
    await until(tester, () => player.state.position.inMilliseconds > 1500);
    final before = player.state.position;
    await click(tester, find.byKey(const ValueKey('current-source')));
    await click(tester, find.widgetWithText(ChoiceChip, '失败线路'));
    await until(tester, () => find.text('切换失败，已保留原线路').evaluate().isNotEmpty);
    expect(find.widgetWithText(TextButton, '可用线路'), findsOneWidget);
    expect(find.text('失败线路'), findsNothing);
    await until(
      tester,
      () => player.state.position > before + const Duration(seconds: 1),
    );
    expect(find.text('视频暂时无法继续播放，请重试续播或切换线路。'), findsNothing);
    await tester.pumpWidget(const MaterialApp(home: SizedBox()));
    await tester.pump(const Duration(milliseconds: 500));
  });

  testWidgets('初始线路媒体 403 时自动找到可用线路实际播放', (tester) async {
    MediaKit.ensureInitialized();
    SharedPreferences.setMockInitialValues({});
    final app = AppState(
      await SharedPreferences.getInstance(),
      await LibraryStore.open(),
    );
    app.provider = FailingLineProvider();
    app.autoNext = false;
    const film = Film(
      id: 'initial-line-failure',
      title: '初始故障换线验收',
      lines: [
        PlayLine('失败线路', [Episode('正片', 'opaque-invalid')]),
        PlayLine('可用线路', [
          Episode('正片', 'http://10.0.2.2:18765/bee.mp4?fallback=1'),
        ]),
      ],
    );
    await app.library.db.delete(
      'history',
      where: 'key=?',
      whereArgs: [app.library.key(app.sourceId, film)],
    );
    await tester.pumpWidget(
      MaterialApp(
        key: UniqueKey(),
        home: MoviePage(app: app, initial: film),
      ),
    );
    await until(
      tester,
      () => find.text('已切换至 可用线路，已保留集数和进度').evaluate().isNotEmpty,
    );
    await until(tester, () => find.byType(Video).evaluate().isNotEmpty);
    final player = tester
        .widget<Video>(find.byType(Video).first)
        .controller
        .player;
    await until(tester, () => player.state.position.inSeconds >= 2);
    expect(player.state.playlist.medias.first.uri, contains('fallback=1'));
    expect(find.widgetWithText(TextButton, '可用线路'), findsOneWidget);
    expect(find.text('媒体服务器拒绝播放（HTTP 403），请切换线路'), findsNothing);
    await tester.pumpWidget(const MaterialApp(home: SizedBox()));
    await tester.pump(const Duration(milliseconds: 500));
  });

  testWidgets('片头起播与片尾跳过后下一集仍从片头设置起播', (tester) async {
    MediaKit.ensureInitialized();
    SharedPreferences.setMockInitialValues({});
    final state = AppState(
      await SharedPreferences.getInstance(),
      await LibraryStore.open(),
    );
    state.skipIntro = 3;
    state.skipOutro = 5;
    const film = Film(
      id: 'skip-head-tail',
      title: '片头片尾跳过验收',
      lines: [
        PlayLine('本地长片', [
          Episode('第一集', 'http://10.0.2.2:18765/bee.mp4?skip=1'),
          Episode('第二集', 'http://10.0.2.2:18765/bee.mp4?skip=2'),
        ]),
      ],
    );
    await state.library.db.delete(
      'history',
      where: 'key=?',
      whereArgs: [state.library.key(state.sourceId, film)],
    );
    await tester.pumpWidget(
      MaterialApp(
        key: UniqueKey(),
        home: MoviePage(app: state, initial: film, local: true),
      ),
    );
    await until(tester, () => find.byType(Video).evaluate().isNotEmpty);
    final player = tester
        .widget<Video>(find.byType(Video).first)
        .controller
        .player;
    await until(
      tester,
      () =>
          player.state.position.inSeconds >= 3 &&
          player.state.duration.inSeconds > 35,
    );
    expect(player.state.position.inSeconds, lessThan(10));
    await player.seek(player.state.duration - const Duration(seconds: 4));
    await until(
      tester,
      () =>
          player.state.playlist.medias.isNotEmpty &&
          player.state.playlist.medias.first.uri.contains('skip=2') &&
          player.state.position.inSeconds >= 3,
    );
    expect(player.state.playing, true);
    await tester.pumpWidget(const MaterialApp(home: SizedBox()));
    await tester.pump(const Duration(milliseconds: 500));
  });

  testWidgets('正常播毕即使有已恢复告警仍自动播放下一集', (tester) async {
    MediaKit.ensureInitialized();
    SharedPreferences.setMockInitialValues({});
    final state = AppState(
      await SharedPreferences.getInstance(),
      await LibraryStore.open(),
    );
    const film = Film(
      id: 'auto-next-acceptance',
      title: '自动下一集验收',
      lines: [
        PlayLine('本地短片', [
          Episode('第一集', 'http://10.0.2.2:18766/plain/index.m3u8?ep=1'),
          Episode('第二集', 'http://10.0.2.2:18766/plain/index.m3u8?ep=2'),
        ]),
      ],
    );
    await state.library.db.delete(
      'history',
      where: 'key=?',
      whereArgs: [state.library.key(state.sourceId, film)],
    );
    await tester.pumpWidget(
      MaterialApp(
        key: UniqueKey(),
        home: MoviePage(app: state, initial: film, local: true),
      ),
    );
    await until(tester, () => find.byType(Video).evaluate().isNotEmpty);
    final player = tester
        .widget<Video>(find.byType(Video).first)
        .controller
        .player;
    await until(tester, () => player.state.position.inMilliseconds > 800);
    player.platform!.errorController.add('tcp: ffurl_read returned 0xffffff99');
    await until(
      tester,
      () =>
          player.state.playlist.medias.isNotEmpty &&
          player.state.playlist.medias.first.uri.contains('ep=2'),
    );
    expect(find.text('视频暂时无法继续播放，请重试续播或切换线路。'), findsNothing);
    await tester.pumpWidget(const MaterialApp(home: SizedBox()));
    await tester.pump(const Duration(milliseconds: 500));
  });
}
