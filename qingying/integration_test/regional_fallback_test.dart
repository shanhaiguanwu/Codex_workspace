import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:media_kit/media_kit.dart';
import 'package:media_kit_video/media_kit_video.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:qingying/app_state.dart';
import 'package:qingying/data/library_store.dart';
import 'package:qingying/data/original_catalog.dart';
import 'package:qingying/domain/models.dart';
import 'package:qingying/ui/movie_page.dart';

class RegionalFixtureProvider extends OriginalProvider {
  @override
  Future<Film> detail(Film film) async => film;
}

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  Future<void> until(WidgetTester tester, bool Function() ready) async {
    final end = DateTime.now().add(const Duration(seconds: 30));
    while (!ready()) {
      if (DateTime.now().isAfter(end)) throw TestFailure('地区限制恢复等待超时');
      await tester.pump(const Duration(milliseconds: 250));
    }
  }

  testWidgets('真实 HTTP 地区拒绝后，同影片自动换线并保留 12 秒进度；手动切回保留播放', (tester) async {
    MediaKit.ensureInitialized();
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    final base = 'http://127.0.0.1:${server.port}';
    var blockedRequests = 0;
    final subscription = server.listen((r) async {
      if (r.uri.path == '/denied.ts') {
        blockedRequests++;
        r.response.statusCode = 403;
        r.response.write(
          '<!DOCTYPE html><html><p>The region has been denied.</p></html>',
        );
      } else if (r.uri.path == '/denied.m3u8') {
        r.response.write('#EXTM3U\n#EXTINF:60,\ndenied.ts\n#EXT-X-ENDLIST\n');
      } else {
        r.response.write(
          jsonEncode({
            'code': 200,
            'url': r.uri.path == '/blocked'
                ? '$base/denied.m3u8'
                : 'http://10.0.2.2:18765/bee.mp4',
          }),
        );
      }
      await r.response.close();
    });
    SharedPreferences.setMockInitialValues({});
    final app = AppState(
      await SharedPreferences.getInstance(),
      await LibraryStore.open(),
    );
    app.provider = RegionalFixtureProvider();
    app.autoNext = false;
    final film = Film(
      id: 'regional-fallback',
      title: '同影片地区限制恢复验收',
      lines: [
        PlayLine(
          '受限线路',
          const [Episode('正片', 'same-film-id')],
          {'parse_api': '$base/blocked?url='},
        ),
        PlayLine(
          '可用 NBY',
          const [Episode('正片', 'same-film-id')],
          {'parse_api': '$base/available?url='},
        ),
      ],
    );
    await app.library.remember(app.sourceId, film, 0, 0, 12000, 60000);
    try {
      await tester.pumpWidget(
        MaterialApp(
          home: MoviePage(app: app, initial: film),
        ),
      );
      await until(tester, () => find.byType(Video).evaluate().isNotEmpty);
      final player = tester
          .widget<Video>(find.byType(Video).first)
          .controller
          .player;
      await until(
        tester,
        () => player.state.position.inSeconds >= 12 && player.state.playing,
      );
      expect(
        tester
            .widget<ChoiceChip>(
              find.widgetWithText(ChoiceChip, '自动找源 · 可用 NBY'),
            )
            .selected,
        true,
      );
      await until(
        tester,
        () => find.text('已找到可播同片资源，已保留集数和进度').evaluate().isNotEmpty,
      );
      expect(blockedRequests, 1, reason: '不应递归重试受限线路');
      final before = player.state.position;
      final blockedChip = find.widgetWithText(ChoiceChip, '受限线路');
      await tester.ensureVisible(blockedChip);
      await tester.tap(blockedChip);
      await tester.pump(const Duration(milliseconds: 500));
      await until(
        tester,
        () => find.text('此线路限制当前地区，已保留原线路').evaluate().isNotEmpty,
      );
      expect(
        tester
            .widget<ChoiceChip>(
              find.widgetWithText(ChoiceChip, '自动找源 · 可用 NBY'),
            )
            .selected,
        true,
      );
      await until(
        tester,
        () => player.state.position > before + const Duration(seconds: 1),
      );
      expect(blockedRequests, 2);
    } finally {
      await tester.pumpWidget(const MaterialApp(home: SizedBox()));
      await tester.pump(const Duration(milliseconds: 500));
      await subscription.cancel();
      await server.close(force: true);
    }
  }, timeout: const Timeout(Duration(minutes: 2)));
}
