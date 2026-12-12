import 'dart:convert';

import 'package:dio/dio.dart';

import '../domain/models.dart';

abstract class CatalogProvider {
  SourceConfig get config;
  Future<List<Category>> categories();
  Future<CatalogPage> browse({
    String category = '',
    String query = '',
    int page = 1,
    Map<String, String> filters = const {},
  });
  Future<Film> detail(Film film);
  Future<Film> refreshForRecovery(Film film) => detail(film);
  Future<Episode> resolveEpisode(
    Film film,
    PlayLine line,
    Episode episode,
  ) async => episode;
}

String cleanHtml(String s) => s
    .replaceAll(RegExp(r'<[^>]*>'), '')
    .replaceAll('&nbsp;', ' ')
    .replaceAll('&amp;', '&')
    .replaceAll('&quot;', '"')
    .trim();

class MacCmsProvider extends CatalogProvider {
  @override
  final SourceConfig config;
  final Dio client;
  MacCmsProvider(this.config, {Dio? client})
    : client =
          client ??
          Dio(
            BaseOptions(
              connectTimeout: const Duration(seconds: 15),
              receiveTimeout: const Duration(seconds: 20),
            ),
          );
  Future<Map<String, dynamic>> _get(Map<String, dynamic> query) async {
    final uri = Uri.tryParse(config.endpoint);
    if (uri == null ||
        !['http', 'https'].contains(uri.scheme) ||
        uri.host.isEmpty) {
      throw const FormatException('片源地址需要是完整 HTTP(S) 接口地址');
    }
    final response = await client.get<String>(
      config.endpoint,
      queryParameters: query,
      options: Options(
        headers: config.headers,
        responseType: ResponseType.plain,
      ),
    );
    final data = jsonDecode(response.data ?? '{}');
    if (data is! Map) throw const FormatException('片源未返回 JSON 对象');
    if (data['code'] != null &&
        !['1', '200'].contains(data['code'].toString())) {
      throw FormatException((data['msg'] ?? '片源请求失败').toString());
    }
    return Map<String, dynamic>.from(data);
  }

  static Film parseFilm(Map<String, dynamic> j, Map<String, String> headers) {
    final names = (j['vod_play_from'] ?? '').toString().split(r'$$$');
    final groups = (j['vod_play_url'] ?? '').toString().split(r'$$$');
    final lines = <PlayLine>[];
    for (var i = 0; i < groups.length; i++) {
      if (i < names.length && names[i].toLowerCase() == 'covip') continue;
      final episodes = <Episode>[];
      for (final row in groups[i].split('#')) {
        if (row.trim().isEmpty) continue;
        final sep = row.indexOf(r'$');
        final name = sep < 0 ? '播放' : row.substring(0, sep);
        final url = sep < 0 ? row : row.substring(sep + 1);
        if (url.isNotEmpty) episodes.add(Episode(name, url, headers));
      }
      if (episodes.isNotEmpty) {
        lines.add(
          PlayLine(
            i < names.length && names[i].isNotEmpty ? names[i] : '线路 ${i + 1}',
            episodes,
          ),
        );
      }
    }
    String t(String k) => j[k]?.toString() ?? '';
    return Film(
      id: t('vod_id').isEmpty ? t('id') : t('vod_id'),
      title: cleanHtml(t('vod_name')),
      poster: t('vod_pic'),
      description: cleanHtml(
        t('vod_content').isEmpty ? t('vod_blurb') : t('vod_content'),
      ),
      genre: t('type_name'),
      typeId: t('type_id'),
      year: t('vod_year'),
      area: t('vod_area'),
      remarks: t('vod_remarks'),
      score: t('vod_score'),
      director: t('vod_director'),
      actors: t('vod_actor'),
      lines: lines,
    );
  }

  @override
  Future<List<Category>> categories() async {
    final d = await _get({'ac': 'list'});
    final classes = d['class'];
    if (classes is! List) {
      throw const FormatException('片源响应缺少分类列表');
    }
    return classes
        .whereType<Map>()
        .where((v) => v['type_name'] != '直播')
        .map(
          (v) => Category(v['type_id'].toString(), v['type_name'].toString()),
        )
        .toList();
  }

  @override
  Future<CatalogPage> browse({
    String category = '',
    String query = '',
    int page = 1,
    Map<String, String> filters = const {},
  }) async {
    final d = await _get({
      'ac': 'detail',
      'pg': page,
      if (category.isNotEmpty) 't': category,
      if (query.isNotEmpty) 'wd': query,
    });
    final list = d['list'];
    if (list is! List) throw const FormatException('片源响应缺少影片列表');
    if (list.isNotEmpty && !list.any((v) => v is Map)) {
      throw const FormatException('影片条目格式异常');
    }
    return CatalogPage(
      list
          .whereType<Map>()
          .where((v) => v['type_name'] != '直播')
          .map((e) => parseFilm(Map<String, dynamic>.from(e), config.headers))
          .toList(),
      page,
      int.tryParse(d['pagecount'].toString()) ?? page,
    );
  }

  @override
  Future<Film> detail(Film f) async {
    final d = await _get({'ac': 'detail', 'ids': f.id});
    final list = d['list'] as List? ?? [];
    if (list.isEmpty) throw const FormatException('影片已下架或不存在');
    return parseFilm(Map<String, dynamic>.from(list.first), config.headers);
  }
}

class EmptyProvider extends CatalogProvider {
  @override
  final SourceConfig config = const SourceConfig(
    name: '尚未接入片源',
    endpoint: '',
    kind: 'empty',
  );
  @override
  Future<List<Category>> categories() async => [];
  @override
  Future<CatalogPage> browse({
    String category = '',
    String query = '',
    int page = 1,
    Map<String, String> filters = const {},
  }) async => const CatalogPage([], 1, 1);
  @override
  Future<Film> detail(Film f) async => f;
}
