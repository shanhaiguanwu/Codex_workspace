import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:media_kit/media_kit.dart';
import 'package:media_kit_video/media_kit_video.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:qingying/app_state.dart';
import 'package:qingying/data/library_store.dart';
import 'package:qingying/domain/models.dart';
import 'package:qingying/ui/movie_page.dart';
import 'package:qingying/platform/native_bridge.dart';

void main() {
  final binding = IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  binding.framePolicy = LiveTestWidgetsFlutterBindingFramePolicy.fullyLive;
  testWidgets('Android 画中画中视频继续播放', (tester) async {
    MediaKit.ensureInitialized();
    SharedPreferences.setMockInitialValues({});
    final state = AppState(
      await SharedPreferences.getInstance(),
      await LibraryStore.open(),
    );
    const film = Film(
      id: 'pip-acceptance',
      title: '画中画验收',
      lines: [
        PlayLine('本地验证', [Episode('正片', 'http://10.0.2.2:18765/bee.mp4')]),
      ],
    );
    await tester.pumpWidget(
      MaterialApp(
        home: MoviePage(app: state, initial: film, local: true),
      ),
    );
    final end = DateTime.now().add(const Duration(seconds: 30));
    Player? player;
    while (DateTime.now().isBefore(end)) {
      await tester.pump(const Duration(milliseconds: 300));
      if (find.byType(Video).evaluate().isNotEmpty) {
        player = tester
            .widget<Video>(find.byType(Video).first)
            .controller
            .player;
        if (player.state.position.inSeconds >= 2) break;
      }
    }
    expect(player, isNotNull);
    expect(player!.state.position.inSeconds, greaterThanOrEqualTo(2));
    final before = player.state.position;
    await tester.tap(find.text('小窗'));
    await tester.pump(const Duration(seconds: 2));
    expect(await NativeBridge.invoke<bool>('pipStatus'), true);
    expect(NativeBridge.pictureInPicture.value, true);
    expect(find.byType(AppBar), findsNothing);
    expect(find.text('投屏'), findsNothing);
    debugPrint('PIP_ACCEPTANCE_READY');
    final pipEnd = DateTime.now().add(const Duration(seconds: 12));
    while (DateTime.now().isBefore(pipEnd)) {
      await tester.pump(const Duration(milliseconds: 200));
    }
    await tester.pump();
    expect(
      player.state.position,
      greaterThan(before + const Duration(seconds: 3)),
    );
    if (const bool.fromEnvironment('PIP_VERIFY_RETURN')) {
      expect(await NativeBridge.invoke<bool>('pipStatus'), false);
      expect(NativeBridge.pictureInPicture.value, false);
      expect(find.byType(AppBar), findsOneWidget);
    }
    debugPrint('PIP_ACCEPTANCE_PLAYBACK_OK');
    await tester.pumpWidget(const MaterialApp(home: SizedBox()));
    await tester.pump(const Duration(milliseconds: 500));
  }, timeout: const Timeout(Duration(minutes: 2)));
}
