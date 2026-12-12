import 'dart:convert';
import 'dart:io';

import 'package:encrypt/encrypt.dart' as crypto;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:media_kit/media_kit.dart';
import 'package:media_kit_video/media_kit_video.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:qingying/app_state.dart';
import 'package:qingying/data/library_store.dart';
import 'package:qingying/domain/models.dart';
import 'package:qingying/main.dart';
import 'package:qingying/platform/native_bridge.dart';
import 'package:qingying/ui/shell.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('Windows MP4, HLS and AES-128 downloads decode offline', (
    tester,
  ) async {
    MediaKit.ensureInitialized();
    final fixture = File(const String.fromEnvironment('WINDOWS_TEST_VIDEO'))
        .parent;
    final key = crypto.Key(Uint8List.fromList(List.generate(16, (i) => i)));
    final iv = crypto.IV(Uint8List(16));
    final cipher = crypto.Encrypter(crypto.AES(key, mode: crypto.AESMode.cbc));
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    server.listen((request) async {
      final path = request.uri.path;
      if (path.endsWith('index.m3u8')) {
        var text = await File('${fixture.path}/index.m3u8').readAsString();
        if (path.startsWith('/aes/')) {
          text = text.replaceFirst(
            '#EXTINF:',
            '#EXT-X-KEY:METHOD=AES-128,URI="key.bin",IV=0x00000000000000000000000000000000\n#EXTINF:',
          );
        }
        request.response.headers.contentType = ContentType(
          'application',
          'vnd.apple.mpegurl',
        );
        request.response.write(text);
      } else if (path.endsWith('key.bin')) {
        request.response.add(key.bytes);
      } else {
        final name = path.split('/').last;
        if (!['test.mp4', 'segment0.ts', 'segment1.ts'].contains(name)) {
          request.response.statusCode = 404;
        } else {
          final data = await File('${fixture.path}/$name').readAsBytes();
          request.response.add(
            path.startsWith('/aes/')
                ? cipher.encryptBytes(data, iv: iv).bytes
                : data,
          );
        }
      }
      await request.response.close();
    });
    try {
      for (final media in ['test.mp4', 'plain/index.m3u8', 'aes/index.m3u8']) {
        final title = 'Windows smoke ${DateTime.now().microsecondsSinceEpoch}';
        await NativeBridge.download(
          title,
          'http://127.0.0.1:${server.port}/$media',
          {},
        );
        Map<String, dynamic>? task;
        final end = DateTime.now().add(const Duration(seconds: 40));
        while (DateTime.now().isBefore(end)) {
          task = (await NativeBridge.tasks())
              .where((j) => j['title'] == title)
              .firstOrNull;
          if (task?['state'] == 'complete' || task?['state'] == 'failed') break;
          await tester.pump(const Duration(milliseconds: 250));
        }
        expect(task?['state'], 'complete', reason: '$media: ${task?['error']}');
        final player = Player();
        final controller = VideoController(player);
        try {
          await tester.pumpWidget(
            MaterialApp(
              home: Scaffold(body: Video(controller: controller)),
            ),
          );
          await player.open(Media(task!['path']));
          final deadline = DateTime.now().add(const Duration(seconds: 30));
          while (player.state.position.inMilliseconds < 1500 &&
              DateTime.now().isBefore(deadline)) {
            await tester.pump(const Duration(milliseconds: 250));
          }
          expect(
            player.state.position.inMilliseconds,
            greaterThan(1000),
            reason: media,
          );
          expect(player.state.width, greaterThan(0), reason: media);
          await tester.pumpWidget(const SizedBox.shrink());
        } finally {
          await player.dispose();
          await NativeBridge.taskAction('remove', task!['id']);
        }
      }
    } finally {
      await server.close(force: true);
    }
  }, timeout: const Timeout(Duration(minutes: 4)));
  testWidgets(
    'Windows SQLite, DPAPI, desktop layout, decoding and window modes',
    (tester) async {
      expect(Platform.isWindows, true);
      MediaKit.ensureInitialized();
      const videoPath = String.fromEnvironment('WINDOWS_TEST_VIDEO');
      expect(
        await File(videoPath).exists(),
        true,
        reason: 'Pass --dart-define=WINDOWS_TEST_VIDEO=<local mp4>',
      );
      final previous = await NativeBridge.readSession();
      const marker = 'qingying-windows-dpapi-test-secret';
      try {
        await NativeBridge.saveSession(marker);
        expect(await NativeBridge.readSession(), marker);
        final stored = await File(
          '${Platform.environment['LOCALAPPDATA']}/Qingying/session.bin',
        ).readAsBytes();
        expect(latin1.decode(stored), isNot(contains(marker)));
        await NativeBridge.clearSession();
        expect(await NativeBridge.readSession(), isNull);
      } finally {
        if (previous != null) await NativeBridge.saveSession(previous);
      }
      final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
      server.listen((request) async {
        request.response.headers.contentType = ContentType.json;
        request.response.write(
          jsonEncode({'code': 1, 'page': 1, 'pagecount': 1, 'list': []}),
        );
        await request.response.close();
      });
      final store = await LibraryStore.open();
      final film = Film(
        id: 'windows-integration-fixture',
        title: 'Windows 本地播放验收',
        lines: [
          PlayLine('本地', [Episode('正片', videoPath)]),
        ],
      );
      const source = 'windows-integration-test';
      try {
        if (await store.isFavorite(source, film)) {
          await store.toggleFavorite(source, film);
        }
        await store.toggleFavorite(source, film);
        expect(await store.isFavorite(source, film), true);
        await store.remember(source, film, 0, 0, 1234, 60000);
        expect((await store.lastWatch(source, film))!.positionMs, 1234);
        SharedPreferences.setMockInitialValues({
          'source': jsonEncode({
            'name': '本机验证',
            'endpoint': 'http://127.0.0.1:${server.port}/api',
          }),
        });
        final state = AppState(await SharedPreferences.getInstance(), store);
        await tester.pumpWidget(QingyingApp(state: state));
        await tester.pump(const Duration(seconds: 1));
        expect(find.byType(NavigationRail), findsOneWidget);
        final context = tester.element(find.byType(HomeShell));
        openFilm(context, state, film, local: true);
        final end = DateTime.now().add(const Duration(seconds: 45));
        Player? player;
        while (DateTime.now().isBefore(end)) {
          await tester.pump(const Duration(milliseconds: 250));
          if (find.byType(Video).evaluate().isNotEmpty) {
            player = tester
                .widget<Video>(find.byType(Video).first)
                .controller
                .player;
            if (player.state.position.inMilliseconds > 2000) break;
          }
        }
        expect(player, isNotNull);
        expect(player!.state.position.inMilliseconds, greaterThan(2000));
        expect(player.state.width, greaterThan(0));
        await tester.sendKeyEvent(LogicalKeyboardKey.space);
        await tester.pump(const Duration(milliseconds: 300));
        expect(player.state.playing, false);
        await tester.sendKeyEvent(LogicalKeyboardKey.keyF);
        final fullDeadline = DateTime.now().add(const Duration(seconds: 10));
        while (find.byTooltip('小窗播放').evaluate().isEmpty &&
            DateTime.now().isBefore(fullDeadline)) {
          await tester.pump(const Duration(milliseconds: 100));
        }
        expect(find.byTooltip('小窗播放'), findsOneWidget);
        await tester.tap(find.byTooltip('小窗播放'));
        final pipDeadline = DateTime.now().add(const Duration(seconds: 10));
        while (find.byTooltip('退出小窗').evaluate().isEmpty &&
            DateTime.now().isBefore(pipDeadline)) {
          await tester.pump(const Duration(milliseconds: 100));
        }
        expect(find.byTooltip('退出小窗'), findsOneWidget);
        await tester.tap(find.byTooltip('退出小窗'));
        await tester.pump(const Duration(milliseconds: 300));
        expect(NativeBridge.pictureInPicture.value, false);
        expect(tester.takeException(), isNull);
        await tester.pumpWidget(const SizedBox.shrink());
        await tester.pump(const Duration(milliseconds: 500));
        await store.deleteHistory(state.sourceId, film);
      } finally {
        if (await store.isFavorite(source, film)) {
          await store.toggleFavorite(source, film);
        }
        await store.deleteHistory(source, film);
        await store.db.close();
        await server.close(force: true);
      }
    },
    timeout: const Timeout(Duration(minutes: 3)),
  );
}
