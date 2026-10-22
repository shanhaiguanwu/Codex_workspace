import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:media_kit/media_kit.dart';
import 'package:media_kit_video/media_kit_video.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:qingying/app_state.dart';
import 'package:qingying/data/library_store.dart';
import 'package:qingying/domain/models.dart';
import 'package:qingying/platform/video_output.dart';
import 'package:qingying/ui/movie_page.dart';

import 'support/virtual_tv.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  Future<void> until(WidgetTester tester, bool Function() condition) async {
    final end = DateTime.now().add(const Duration(seconds: 30));
    while (!condition()) {
      if (DateTime.now().isAfter(end)) throw TestFailure('虚拟电视验收等待超时');
      await tester.pump(const Duration(milliseconds: 250));
    }
  }

  Future<void> click(WidgetTester tester, Finder finder) async {
    await tester.ensureVisible(finder);
    await tester.pump();
    await until(tester, () => finder.hitTestable().evaluate().isNotEmpty);
    await tester.tap(finder.hitTestable().first);
    await tester.pump(const Duration(milliseconds: 400));
  }

  testWidgets('投屏 UI 到真实解码虚拟电视：续播、状态、暂停、拖动、继续和停止', (tester) async {
    MediaKit.ensureInitialized();
    SharedPreferences.setMockInitialValues({});
    final app = AppState(
      await SharedPreferences.getInstance(),
      await LibraryStore.open(),
    );
    app.autoNext = false;
    final tv = VirtualTv(Player());
    final controller = VideoController(
      tv.player,
      configuration: await VideoOutput.configuration(),
    );
    await tv.start();
    const film = Film(
      id: 'virtual-tv-acceptance',
      title: '投屏验收',
      lines: [
        PlayLine('本地长片', [Episode('正片', 'http://10.0.2.2:18765/bee.mp4')]),
      ],
    );
    await app.library.db.delete(
      'history',
      where: 'key=?',
      whereArgs: [app.library.key(app.sourceId, film)],
    );
    try {
      await tester.pumpWidget(
        MaterialApp(
          home: MoviePage(app: app, initial: film, local: true),
          builder: (context, child) => Stack(
            children: [
              child!,
              Positioned(
                top: 40,
                right: 8,
                width: 180,
                height: 102,
                child: IgnorePointer(
                  child: Video(
                    controller: controller,
                    controls: NoVideoControls,
                  ),
                ),
              ),
            ],
          ),
        ),
      );
      await tv.player.setVolume(0);
      await until(tester, () => find.byType(Video).evaluate().length == 2);
      final phone = tester
          .widgetList<Video>(find.byType(Video))
          .first
          .controller
          .player;
      await until(tester, () => phone.state.position.inSeconds > 1);
      await phone.seek(const Duration(seconds: 12));
      await tester.pump(const Duration(milliseconds: 500));
      await click(tester, find.text('投屏'));
      await until(tester, () => find.text('清影虚拟电视').evaluate().isNotEmpty);
      await click(tester, find.text('清影虚拟电视'));
      await until(
        tester,
        () =>
            tv.player.state.position.inSeconds >= 12 && tv.player.state.playing,
      );
      await until(
        tester,
        () => find.text('电视正在播放').evaluate().isNotEmpty && !phone.state.playing,
      );
      expect(tv.searches, greaterThan(0));
      expect(find.text('清影虚拟电视'), findsOneWidget, reason: '重复 SSDP 响应去重');
      expect(tv.player.state.width ?? 0, greaterThan(0));
      final initial = tv.player.state.position;
      await tester.pump(const Duration(seconds: 3));
      expect(tv.player.state.position, greaterThan(initial));
      await click(tester, find.byTooltip('电视暂停'));
      await until(tester, () => !tv.player.state.playing);
      final paused = tv.player.state.position;
      await tester.pump(const Duration(seconds: 2));
      expect(
        (tv.player.state.position - paused).inMilliseconds.abs(),
        lessThan(500),
      );
      await until(
        tester,
        () => find.byKey(const ValueKey('cast-progress')).evaluate().isNotEmpty,
      );
      final slider = tester.getRect(
        find.byKey(const ValueKey('cast-progress')),
      );
      await tester.tapAt(
        Offset(slider.left + slider.width * .5, slider.center.dy),
      );
      await tester.pump(const Duration(milliseconds: 500));
      await until(tester, () => tv.player.state.position.inSeconds >= 25);
      await click(tester, find.byTooltip('电视播放'));
      await until(tester, () => tv.player.state.playing);
      final resumed = tv.player.state.position;
      await tester.pump(const Duration(seconds: 2));
      expect(tv.player.state.position, greaterThan(resumed));
      if (const bool.fromEnvironment('VIRTUAL_TV_CAPTURE')) {
        final view = find.byWidgetPredicate(
          (w) => w is Video && w.controller == controller,
        );
        final rect = tester.getRect(view);
        final ratio = tester.view.devicePixelRatio;
        debugPrint(
          'VIRTUAL_TV_FRAME_READY ${jsonEncode({
            'bounds': [rect.left * ratio, rect.top * ratio, rect.right * ratio, rect.bottom * ratio],
          })}',
        );
        await tester.pump(const Duration(seconds: 4));
      }
      await click(tester, find.byTooltip('电视停止'));
      await until(tester, () => tv.uri.isEmpty && !tv.player.state.playing);
      expect(
        tv.commands,
        containsAll([
          'SetAVTransportURI',
          'Play',
          'Seek',
          'GetPositionInfo',
          'GetTransportInfo',
          'Pause',
          'Stop',
        ]),
      );
      debugPrint(
        'ACCEPT_VIRTUAL_TV actualDecode=true seek=true pausedStable=true resumed=true stopped=true',
      );
    } finally {
      await tester.pumpWidget(const MaterialApp(home: SizedBox()));
      await tester.pump(const Duration(milliseconds: 500));
      await tv.dispose();
    }
  }, timeout: const Timeout(Duration(minutes: 3)));
}
