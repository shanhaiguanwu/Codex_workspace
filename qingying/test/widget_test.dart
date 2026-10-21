import 'package:flutter_test/flutter_test.dart';
import 'package:qingying/data/catalog.dart';
import 'package:qingying/domain/models.dart';

void main() {
  test('解析多线路、中文集名和含美元符号的签名地址', () {
    final f = MacCmsProvider.parseFilm({
      'vod_id': 7,
      'vod_name': '测试影片',
      'vod_play_from': r'线路A$$$线路B',
      'vod_play_url': r'第1集$https://example.test/a.mp4?token=a$b#第2集$https://example.test/b.m3u8$$$正片$https://example.test/c.mp4',
    }, {});
    expect(f.id, '7');
    expect(f.lines.length, 2);
    expect(f.lines[0].episodes.length, 2);
    expect(
      f.lines[0].episodes.first.url,
      r'https://example.test/a.mp4?token=a$b',
    );
    expect(f.lines[1].episodes.first.name, '正片');
  });
  test('空播放地址不生成虚假剧集', () {
    final f = MacCmsProvider.parseFilm({
      'vod_id': 8,
      'vod_name': '下架影片',
      'vod_play_url': '',
    }, {});
    expect(f.playable, false);
  });
  test('收藏/历史序列化保留每集请求头和播放线路', () {
    const f = Film(
      id: '1',
      title: '影片',
      lines: [
        PlayLine('高清', [
          Episode('正片', 'https://example.test/a.m3u8', {
            'Referer': 'https://example.test/',
          }),
        ]),
      ],
    );
    final restored = Film.fromJson(f.toJson());
    expect(
      restored.lines.first.episodes.first.headers['Referer'],
      'https://example.test/',
    );
    expect(restored.title, f.title);
  });
  test('剧情简介不会显示服务端HTML标签', () {
    expect(cleanHtml('<p>春天&nbsp;来了</p>'), '春天 来了');
  });
}
