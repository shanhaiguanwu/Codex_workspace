import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:media_kit/media_kit.dart';
import 'package:media_kit_video/media_kit_video.dart';
// This is the interface of the app's existing path_provider dependency.
// ignore: depend_on_referenced_packages
import 'package:path_provider_platform_interface/path_provider_platform_interface.dart';
import 'package:qingying/data/catalog.dart';
import 'package:qingying/domain/models.dart';
import 'package:qingying/main.dart' as app;
import 'package:qingying/ui/movie_page.dart';
import 'package:qingying/ui/shell.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _TestPaths extends PathProviderPlatform {
  final String path;
  _TestPaths(this.path);

  @override
  Future<String?> getApplicationSupportPath() async => path;
}

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  const videoPath = String.fromEnvironment('SMOKE_VIDEO');
  const publicBuild = bool.fromEnvironment('PUBLIC_BUILD');
  testWidgets('Windows public app opens its library and plays a local file', (
    tester,
  ) async {
    final dir = await Directory.systemTemp.createTemp('qingying-windows-test-');
    final previousPaths = PathProviderPlatform.instance;
    PathProviderPlatform.instance = _TestPaths(dir.path);
    addTearDown(() => PathProviderPlatform.instance = previousPaths);
    SharedPreferences.setMockInitialValues({});
    app.main();
    for (var i = 0; i < 150; i++) {
      await tester.pump(const Duration(milliseconds: 100));
      if (find.byType(app.QingyingApp).evaluate().isNotEmpty) break;
    }
    final state = tester
        .widget<app.QingyingApp>(find.byType(app.QingyingApp))
        .state;
    expect(state.provider, isA<EmptyProvider>());
    expect(find.byTooltip('播放链接或本地视频'), findsOneWidget);
    expect(find.text('缓存'), findsNothing);
    await tester.pumpAndSettle();

    expect(File(videoPath).existsSync(), isTrue);
    final uri = Uri.file(videoPath, windows: true).toString();
    final film = Film(
      id: 'test-video',
      title: '测试视频',
      lines: [
        PlayLine('本地文件', [Episode('播放', uri)]),
      ],
    );
    final browse = tester.element(find.byType(BrowsePage));
    expect(state.allowsFilm(film), isTrue);
    openFilm(browse, state, film, local: true);
    for (var i = 0; i < 50; i++) {
      await tester.pump(const Duration(milliseconds: 100));
      if (find.byType(MoviePage).evaluate().isNotEmpty) break;
    }
    expect(find.byType(MoviePage), findsOneWidget);
    final dynamic movie = tester.state(find.byType(MoviePage));
    final Player player = movie.player as Player;
    for (var i = 0; i < 150; i++) {
      await tester.pump(const Duration(milliseconds: 100));
      if (player.state.position > const Duration(seconds: 1)) break;
    }
    expect(player.state.duration, greaterThan(const Duration(seconds: 20)));
    expect(player.state.position, greaterThan(const Duration(seconds: 1)));
    expect(find.byType(Video), findsOneWidget);
    await state.library.toggleFavorite(state.sourceId, film);
    expect((await state.library.favorites(state.sourceId)).single.id, film.id);
  }, skip: !Platform.isWindows || !publicBuild || videoPath.isEmpty);
}
