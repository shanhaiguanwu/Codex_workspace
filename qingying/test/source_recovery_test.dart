import 'package:flutter_test/flutter_test.dart';
import 'package:qingying/data/catalog.dart';
import 'package:qingying/data/source_recovery.dart';
import 'package:qingying/domain/models.dart';

const original = Film(
  id: '1',
  title: '同片 第二季',
  year: '2025',
  actors: '甲,乙',
  director: '丙',
  lines: [
    PlayLine('失效', [Episode('第01集', 'old1'), Episode('第02集', 'old2')]),
  ],
);
const good = Film(
  id: '2',
  title: '同片 第二季',
  year: '2025',
  actors: '乙、甲',
  director: '丙',
  lines: [
    PlayLine('可用', [
      Episode('特辑', 'extra'),
      Episode('第2集', 'good2'),
      Episode('第1集', 'good1'),
    ]),
  ],
);

class RecoveryProvider extends EmptyProvider {
  final List<Film> items;
  int searches = 0, details = 0, resolutions = 0;
  RecoveryProvider(this.items);
  @override
  Future<Film> detail(Film film) async {
    details++;
    return film;
  }

  @override
  Future<CatalogPage> browse({
    String category = '',
    String query = '',
    int page = 1,
    Map<String, String> filters = const {},
  }) async {
    searches++;
    expect(query, original.title);
    return CatalogPage(items, page, 99);
  }

  @override
  Future<Episode> resolveEpisode(
    Film film,
    PlayLine line,
    Episode episode,
  ) async {
    resolutions++;
    return episode;
  }
}

class SlowRecoveryProvider extends RecoveryProvider {
  SlowRecoveryProvider() : super([]);
  @override
  Future<Episode> resolveEpisode(
    Film film,
    PlayLine line,
    Episode episode,
  ) async {
    throw const FormatException('unavailable');
  }

  @override
  Future<CatalogPage> browse({
    String category = '',
    String query = '',
    int page = 1,
    Map<String, String> filters = const {},
  }) async {
    searches++;
    await Future<void>.delayed(const Duration(milliseconds: 100));
    return CatalogPage([good], 1, 1);
  }
}

void main() {
  test('单次搜索超时后不因迟到结果启动播放', () async {
    final p = SlowRecoveryProvider();
    var opens = 0;
    final result =
        await SourceRecovery(
          p,
          requestTimeout: const Duration(milliseconds: 5),
          budget: const Duration(milliseconds: 40),
          mediaCheck: (e) async => e,
        ).run(
          film: original,
          line: 0,
          episode: 1,
          active: () => true,
          progress: (_) {},
          tryPlay: (_) async {
            opens++;
            return true;
          },
        );
    expect(result, isNull);
    await Future<void>.delayed(const Duration(milliseconds: 120));
    expect(opens, 0);
    expect(p.searches, 1);
  });

  test('候选线路最多验证十二条，不无限重试', () async {
    final p = RecoveryProvider([]);
    final film = original.withLines([
      for (var i = 0; i < 20; i++)
        PlayLine('line$i', [Episode('第1集', 'url$i')]),
    ]);
    var opens = 0;
    final result = await SourceRecovery(p, mediaCheck: (e) async => e).run(
      film: film,
      line: 0,
      episode: 0,
      active: () => true,
      progress: (_) {},
      tryPlay: (_) async {
        opens++;
        return false;
      },
    );
    expect(result, isNull);
    expect(opens, 12);
    expect(p.searches, 0);
  });

  test('同片匹配拒绝续季、不同年份、同名重拍与元数据不足', () {
    Film variant(Map<String, dynamic> values) =>
        Film.fromJson({...good.toJson(), ...values});
    expect(sameRecoveryFilm(original, good), isTrue);
    for (final change in [
      {'title': '同片 第三季'},
      {'year': '2024'},
      {'actors': '别人'},
      {'director': '别人'},
      {'year': '', 'actors': '', 'director': ''},
    ]) {
      expect(sameRecoveryFilm(original, variant(change)), isFalse);
    }
    expect(recoveryEpisode(original.lines.first, 1, good.lines.first), 1);
    expect(
      recoveryEpisode(
        original.lines.first,
        0,
        const PlayLine('缺集', [Episode('第2集', 'x')]),
      ),
      -1,
    );
  });

  test('原线路失败后搜索同片，匹配集数并要求实际播放确认', () async {
    final p = RecoveryProvider([good]);
    final attempts = <String>[];
    final result = await SourceRecovery(p, mediaCheck: (e) async => e).run(
      film: original,
      line: 0,
      episode: 1,
      active: () => true,
      progress: (_) {},
      tryPlay: (candidate) async {
        attempts.add(candidate.media.url);
        return candidate.media.url == 'good2';
      },
    );
    expect(result?.film.id, '2');
    expect(result?.episode, 1);
    expect(attempts, ['old2', 'good2']);
    expect(p.searches, 1);
  });

  test('坏媒体、不匹配影片和缺集不会替换；搜索分页有界', () async {
    final p = RecoveryProvider([good]);
    var opens = 0;
    final result =
        await SourceRecovery(
          p,
          mediaCheck: (e) async {
            throw const FormatException('HTTP 403');
          },
        ).run(
          film: original,
          line: 0,
          episode: 1,
          active: () => true,
          progress: (_) {},
          tryPlay: (_) async {
            opens++;
            return true;
          },
        );
    expect(result, isNull);
    expect(opens, 0);
    expect(p.searches, 2);
    expect(p.details, 2); // refresh + one deduplicated search result
  });

  test('离开页面或超时不再回调播放器；covip 和直播不尝试', () async {
    final p = RecoveryProvider([good]);
    var opens = 0;
    final result = await SourceRecovery(p, mediaCheck: (e) async => e).run(
      film: original,
      line: 0,
      episode: 1,
      active: () => false,
      progress: (_) {},
      tryPlay: (_) async {
        opens++;
        return true;
      },
    );
    expect(result, isNull);
    expect(p.searches, 0);
    expect(opens, 0);
    final disabled = original.withLines([
      original.lines.first,
      const PlayLine('独家5', [Episode('第2集', 'disabled')], {'code': 'covip'}),
      const PlayLine('直播', [Episode('第2集', 'live')], {'code': 'dsxzb'}),
    ]);
    await SourceRecovery(
      p,
      budget: const Duration(milliseconds: 25),
      requestTimeout: const Duration(milliseconds: 5),
      mediaCheck: (e) async => e,
    ).run(
      film: disabled,
      line: 0,
      episode: 1,
      active: () => true,
      progress: (_) {},
      tryPlay: (_) async => false,
    );
    expect(
      p.resolutions,
      2,
    ); // one refreshed original + one same-film candidate
  });
}
