import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:media_kit_video/media_kit_video.dart';
import 'package:qingying/main.dart' as app;
import 'package:qingying/ui/common.dart';
import 'package:qingying/ui/movie_page.dart';
import 'package:qingying/platform/native_bridge.dart';
import 'package:qingying/domain/models.dart';
import 'package:qingying/data/library_store.dart';
import 'package:qingying/platform/dlna.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  Future<void> until(
    WidgetTester tester,
    bool Function() condition, {
    int seconds = 40,
  }) async {
    final end = DateTime.now().add(Duration(seconds: seconds));
    while (!condition()) {
      if (DateTime.now().isAfter(end)) throw TestFailure('等待条件超时');
      await tester.pump(const Duration(milliseconds: 400));
    }
  }

  testWidgets('真实目录、在线播放、收藏、历史和原生离线缓存', (tester) async {
    final clean = await LibraryStore.open();
    await clean.db.delete(
      'favorites',
      where: 'source=?',
      whereArgs: ['maccms:http://10.0.2.2:18765/api'],
    );
    await clean.db.delete(
      'history',
      where: 'source=?',
      whereArgs: ['maccms:http://10.0.2.2:18765/api'],
    );
    await clean.db.close();
    SharedPreferences.setMockInitialValues({
      'source': jsonEncode({
        'name': '验证片源',
        'endpoint': 'http://10.0.2.2:18765/api',
      }),
    });
    app.main();
    await until(tester, () => find.byType(FilmTile).evaluate().isNotEmpty);
    await tester.tap(find.byType(FilmTile).first);
    await tester.pump();
    await until(tester, () => find.byType(Video).evaluate().isNotEmpty);
    final video = tester.widget<Video>(find.byType(Video).first);
    await until(
      tester,
      () => video.controller.player.state.position.inMilliseconds > 1000,
      seconds: 60,
    );
    expect(video.controller.player.state.duration.inSeconds, greaterThan(1));
    final page = tester.widget<MoviePage>(find.byType(MoviePage));
    await tester.tap(find.byTooltip('收藏'));
    await tester.pump(const Duration(seconds: 1));
    expect(
      await page.app.library.isFavorite(page.app.sourceId, page.initial),
      true,
    );
    await tester.tap(find.byType(BackButton).first);
    await tester.pump(const Duration(seconds: 1));
    expect(
      (await page.app.library.history(page.app.sourceId)).isNotEmpty,
      true,
    );
    await NativeBridge.download('集成验证缓存', 'http://10.0.2.2:18765/bee.mp4', {});
    Map<String, dynamic>? task;
    final end = DateTime.now().add(const Duration(seconds: 40));
    while (DateTime.now().isBefore(end)) {
      final tasks = await NativeBridge.tasks();
      task = tasks.where((t) => t['title'] == '集成验证缓存').firstOrNull;
      if (task?['state'] == 'complete') break;
      if (task?['state'] == 'failed') {
        throw TestFailure(task?['error'].toString() ?? '原生下载失败');
      }
      await tester.pump(const Duration(seconds: 1));
    }
    expect(task?['state'], 'complete');
    expect((task?['bytes'] as num), greaterThan(100000));
    final local = Film(
      id: 'local:${task!['id']}',
      title: '验证离线播放',
      lines: [
        PlayLine('离线', [Episode('正片', task['path'])]),
      ],
    );
    final ctx = tester.element(find.byType(FilmTile).first);
    Navigator.of(ctx).push(
      MaterialPageRoute<void>(
        builder: (_) => MoviePage(app: page.app, initial: local, local: true),
      ),
    );
    await tester.pump();
    await until(tester, () => find.byType(Video).evaluate().isNotEmpty);
    final offline = tester.widget<Video>(find.byType(Video).first);
    await until(
      tester,
      () => offline.controller.player.state.position.inMilliseconds > 1000,
      seconds: 40,
    );
    expect(offline.controller.player.state.duration.inSeconds, greaterThan(1));
    await tester.tap(find.byType(BackButton).first);
    await tester.pump(const Duration(seconds: 1));
    await NativeBridge.taskAction('remove', task['id']);
  }, timeout: const Timeout(Duration(minutes: 4)));

  testWidgets('HLS与AES点播完成离线播放，DLNA请求格式有效', (tester) async {
    SharedPreferences.setMockInitialValues({
      'source': jsonEncode({
        'name': '验证片源',
        'endpoint': 'http://10.0.2.2:18765/api',
      }),
    });
    app.main();
    await until(tester, () => find.byType(FilmTile).evaluate().isNotEmpty);
    await tester.tap(find.byType(FilmTile).first);
    await tester.pump();
    await until(tester, () => find.byType(Video).evaluate().isNotEmpty);
    final page = tester.widget<MoviePage>(find.byType(MoviePage));
    await tester.tap(find.byType(BackButton).first);
    await tester.pump(const Duration(seconds: 1));
    for (final kind in ['plain', 'aes']) {
      final title = 'HLS集成验证-$kind';
      await NativeBridge.download(
        title,
        'http://10.0.2.2:18766/$kind/index.m3u8',
        {},
      );
      Map<String, dynamic>? task;
      final end = DateTime.now().add(const Duration(seconds: 40));
      while (DateTime.now().isBefore(end)) {
        final tasks = await NativeBridge.tasks();
        task = tasks.where((t) => t['title'] == title).firstOrNull;
        if (task?['state'] == 'complete') break;
        if (task?['state'] == 'failed') {
          throw TestFailure(task?['error'].toString() ?? 'HLS缓存失败');
        }
        await tester.pump(const Duration(seconds: 1));
      }
      expect(task?['state'], 'complete');
      expect(task?['segments'], 2);
      final f = Film(
        id: 'local:${task!['id']}',
        title: title,
        lines: [
          PlayLine('离线', [Episode('正片', task['path'])]),
        ],
      );
      final ctx = tester.element(find.byType(FilmTile).first);
      Navigator.of(ctx).push(
        MaterialPageRoute<void>(
          builder: (_) => MoviePage(app: page.app, initial: f, local: true),
        ),
      );
      await tester.pump();
      await until(tester, () => find.byType(Video).evaluate().isNotEmpty);
      final video = tester.widget<Video>(find.byType(Video).first);
      await until(
        tester,
        () => video.controller.player.state.position.inMilliseconds > 1000,
        seconds: 40,
      );
      expect(video.controller.player.state.duration.inSeconds, greaterThan(1));
      await tester.tap(find.byType(BackButton).first);
      await tester.pump(const Duration(seconds: 1));
      await NativeBridge.taskAction('remove', task['id']);
    }
    final client = DlnaClient();
    const device = CastDevice(
      '验证电视',
      'http://10.0.2.2:18766/soap',
      'urn:schemas-upnp-org:service:AVTransport:1',
    );
    await client.play(
      device,
      'https://example.test/video.m3u8?a=1&b=2',
      '测试 & 影片',
    );
    await client.action(device, 'Pause', {});
    await client.action(device, 'Stop', {});
    client.dispose();
  }, timeout: const Timeout(Duration(minutes: 4)));
}
