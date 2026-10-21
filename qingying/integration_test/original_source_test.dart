import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:media_kit/media_kit.dart';
import 'package:media_kit_video/media_kit_video.dart';
import 'package:qingying/app_state.dart';
import 'package:qingying/data/original_catalog.dart';
import 'package:qingying/data/library_store.dart';
import 'package:qingying/ui/movie_page.dart';
import 'package:qingying/domain/models.dart';

class SelectedOriginalProvider extends OriginalProvider {

  @override
  Future<Film> detail(Film film) async {
    final value = await super.detail(film);
    const code = String.fromEnvironment('ORIGINAL_TEST_LINE_CODE');
    if (code.isEmpty) return value;
    final lines = value.lines.where((l) => l.metadata['code'] == code).toList();
    if (lines.isEmpty) throw TestFailure('指定原线路不存在');
    return value.withLines(lines);
  }
}

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('原片源真实搜索、详情、RSA 解析及视频解码', (tester) async {
    // Explicit opt-in: this test talks to the original catalog, parser and media CDN.
    MediaKit.ensureInitialized();
    SharedPreferences.setMockInitialValues({});
    final state = AppState(
      await SharedPreferences.getInstance(),
      await LibraryStore.open(),
    );
    state.provider = SelectedOriginalProvider();
    final provider = state.provider as OriginalProvider;
    final categories = await provider.categories();
    expect(categories.any((c) => c.name == '电影'), true);
    final search = await provider.browse(query: '你好倾城');
    expect(search.items.any((v) => v.id == '1147932'), true);
    await tester.pumpWidget(
      MaterialApp(
        home: MoviePage(
          app: state,
          initial: const Film(id: '1147932', title: '你好倾城'),
        ),
      ),
    );
    final end = DateTime.now().add(const Duration(seconds: 35));
    Video? video;
    while (DateTime.now().isBefore(end)) {
      await tester.pump(const Duration(milliseconds: 500));
      final found = find.byType(Video);
      if (found.evaluate().isNotEmpty) {
        video = tester.widget<Video>(found.first);
        if (video.controller.player.state.position.inMilliseconds > 2000) break;
      }
    }
    final errors=find.byWidgetPredicate((w)=>w is Text && (w.data??'').startsWith('播放失败'));
    if(errors.evaluate().isNotEmpty)debugPrint((tester.widget<Text>(errors.first).data??'').replaceAll(RegExp(r'https?://[^ ]+'),'[media URL]'));
    expect(video, isNotNull, reason: '详情未建立播放页面');
    expect(video!.controller.player.state.duration.inSeconds, greaterThan(10));
    expect(
      video.controller.player.state.position.inMilliseconds,
      greaterThan(2000),
      reason: '必须实际解码播放，不能仅验证 URL',
    );
    await video.controller.player.pause();
    await tester.pumpWidget(const MaterialApp(home: SizedBox()));
    await tester.pump(const Duration(milliseconds: 500));
  }, skip: !const bool.fromEnvironment('LIVE_ORIGINAL_TEST'));
}
