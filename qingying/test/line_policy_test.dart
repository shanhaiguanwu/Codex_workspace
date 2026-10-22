import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:qingying/data/original_catalog.dart';
import 'package:qingying/data/catalog.dart';
import 'package:qingying/domain/models.dart';

void main() {
  test('原片源和兼容目录不再生成 covip，只有 covip 时没有虚假可用线路', () {
    final f = OriginalProvider.parseDetail({
      'vod_id': 1,
      'vod_url_with_player': [
        {'code': 'covip', 'name': '独家5', 'url': r'正片$blocked'},
        {'code': 'NBY', 'name': '独家3', 'url': r'正片$available'},
      ],
    });
    expect(f.lines.map((l) => l.metadata['code']), ['NBY']);
    expect(
      OriginalProvider.parseDetail({
        'vod_id': 2,
        'vod_url_with_player': [
          {'code': 'COVIP', 'url': r'正片$blocked'},
        ],
      }).playable,
      false,
    );
    expect(
      MacCmsProvider.parseFilm({
        'vod_play_from': r'covip$$$NBY',
        'vod_play_url': r'正片$blocked$$$正片$available',
      }, {}).lines.map((l) => l.name),
      ['NBY'],
    );
  });
  test('旧记录中的 covip 即使带直链也不能再解析或请求媒体', () async {
    var checks = 0;
    final p = OriginalProvider(originalSource, Dio(), null, (e) async {
      checks++;
      return e;
    });
    const line = PlayLine(
      '独家5',
      [Episode('正片', 'https://example.test/blocked.mp4')],
      {'code': 'covip'},
    );
    await expectLater(
      p.resolveEpisode(
        const Film(id: '1', title: '影片'),
        line,
        line.episodes.first,
      ),
      throwsA(
        isA<FormatException>().having(
          (e) => e.message,
          'message',
          contains('已停用'),
        ),
      ),
    );
    expect(checks, 0);
  });
  test('移除或重排线路后，按代码恢复健康线路；已移除的线路回退到首条可用线路', () {
    const old = Film(
      id: '1',
      title: '影片',
      lines: [
        PlayLine('独家5', [Episode('正片', 'blocked')], {'code': 'covip'}),
        PlayLine('独家3', [Episode('正片', 'a')], {'code': 'NBY'}),
        PlayLine('其他', [Episode('正片', 'b')], {'code': 'Dong'}),
      ],
    );
    final current = old.withLines(old.lines.skip(1).toList());
    expect(
      resumeLineIndex(current, const WatchEntry(old, 1, 0, 12000, 60000, 1)),
      0,
    );
    expect(
      resumeLineIndex(current, const WatchEntry(old, 2, 0, 12000, 60000, 1)),
      1,
    );
    expect(
      resumeLineIndex(current, const WatchEntry(old, 0, 0, 12000, 60000, 1)),
      0,
    );
  });
}
