import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:media_kit/media_kit.dart';
import 'package:media_kit_video/media_kit_video.dart';
import 'package:qingying/data/original_catalog.dart';
import 'package:qingying/domain/models.dart';
import 'package:qingying/platform/video_output.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  const enabled = bool.fromEnvironment('LIVE_ORIGINAL_TEST');
  const selected = String.fromEnvironment('ORIGINAL_TEST_CATEGORIES');
  const cases = [
    ('电影基准', '1147932', '你好倾城', 'NBY'),
    ('电影', '1182802', '给我一个拥抱', 'Dong'),
    ('剧集', '1136337', '与狼共眠', 'xiguam3u8'),
    ('综艺', '1123571', '爱之乡第三季', 'bytedance'),
    ('动漫', '1126836', '极恶老大第三季', 'bytedance'),
    ('短剧', '1182670', '十年恩，一生还', 'BBA'),
    ('AI漫剧', '1182775', '职场小福星', 'BBA'),
    ('少儿', '1182816', '跟着哆哆养成好习惯', 'covip'),
  ];
  for (final sample in cases) {
    testWidgets(
      '原片源多类型解码：${sample.$1}/${sample.$4}',
      (tester) async {
        MediaKit.ensureInitialized();
        final provider = OriginalProvider();
        final player = Player();
        final controller = VideoController(
          player,
          configuration: await VideoOutput.configuration(),
        );
        try {
          final film = await provider.detail(
            Film(id: sample.$2, title: sample.$3),
          );
          final line = film.lines.firstWhere(
            (v) => v.metadata['code'] == sample.$4,
          );
          expect(line.episodes, isNotEmpty);
          final media = await provider.resolveEpisode(
            film,
            line,
            line.episodes.first,
          );
          await tester.pumpWidget(
            MaterialApp(
              home: Scaffold(body: Video(controller: controller)),
            ),
          );
          await player
              .open(Media(media.url, httpHeaders: media.headers))
              .timeout(const Duration(seconds: 25));
          final end = DateTime.now().add(const Duration(seconds: 30));
          while (DateTime.now().isBefore(end) &&
              player.state.position.inMilliseconds < 2500) {
            await tester.pump(const Duration(milliseconds: 500));
          }
          debugPrint(
            'ACCEPT_DECODE category=${sample.$1} id=${sample.$2} line=${sample.$4} positionMs=${player.state.position.inMilliseconds} durationMs=${player.state.duration.inMilliseconds} width=${player.state.width} height=${player.state.height}',
          );
          // Leave a short observation window for the host screenshot driver.
          await tester.pump(const Duration(seconds: 2));
          expect(
            player.state.position.inMilliseconds,
            greaterThan(2000),
            reason: '需实际解码，不能仅通过解析 URL',
          );
          expect(player.state.width ?? 0, greaterThan(0));
          expect(player.state.duration.inSeconds, greaterThan(3));
          const observation = int.fromEnvironment('ORIGINAL_OBSERVE_SECONDS');
          if (observation > 0) {
            var previous = player.state.position;
            for (var elapsed = 0; elapsed < observation; elapsed += 5) {
              await tester.pump(const Duration(seconds: 5));
              expect(
                player.state.position,
                greaterThan(previous),
                reason: '持续播放期间不能停滞',
              );
              previous = player.state.position;
            }
            await player.pause();
            final paused = player.state.position;
            await tester.pump(const Duration(seconds: 1));
            expect(
              (player.state.position - paused).inMilliseconds.abs(),
              lessThan(500),
            );
            final target = Duration(
              seconds: (player.state.duration.inSeconds ~/ 3).clamp(2, 60),
            );
            await player.seek(target);
            await player.play();
            final seekEnd = DateTime.now().add(const Duration(seconds: 20));
            while (DateTime.now().isBefore(seekEnd) &&
                player.state.position < target + const Duration(seconds: 1)) {
              await tester.pump(const Duration(milliseconds: 500));
            }
            expect(
              player.state.position,
              greaterThanOrEqualTo(target + const Duration(seconds: 1)),
              reason: '拖动后必须实际恢复播放',
            );
            debugPrint(
              'ACCEPT_CONTINUOUS category=${sample.$1} observation=$observation pause=true seek=true',
            );
          }
        } finally {
          await tester.pumpWidget(const MaterialApp(home: SizedBox()));
          await player.dispose();
        }
      },
      skip:
          !enabled ||
          (selected.isNotEmpty && !selected.split(',').contains(sample.$1)),
      timeout: const Timeout(Duration(minutes: 2)),
    );
  }
}
