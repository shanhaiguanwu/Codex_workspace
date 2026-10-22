import 'dart:convert';

import 'package:dio/dio.dart';

import '../domain/models.dart';
import 'catalog.dart';
import 'original_protocol.dart';
import 'media_probe.dart';

const originalSource = SourceConfig(
  name: '原 APK 片源',
  endpoint: 'http://app2.dsx.ac/ndsx.php/v7/logs',
  kind: 'original',
);

class OriginalProvider extends CatalogProvider {
  @override
  final SourceConfig config;
  final Dio client;
  final String Function()? tokenLookup;
  final Future<Episode> Function(Episode) mediaCheck;
  OriginalProvider([
    this.config = originalSource,
    Dio? client,
    this.tokenLookup,
    this.mediaCheck = MediaProbe.check,
  ]) : client =
           client ??
           Dio(
             BaseOptions(
               connectTimeout: const Duration(seconds: 15),
               receiveTimeout: const Duration(seconds: 25),
             ),
           );
  static const _sign = String.fromEnvironment('ORIGINAL_SIGN_MD5');
  static const _length = int.fromEnvironment('ORIGINAL_APK_LENGTH');
  static const _apkPath = '/data/app/app.qingying.qingying/base.apk';

  Future<Map<String, dynamic>> request(
    String method, [
    Map<String, dynamic> data = const {},
  ]) async {
    final r = await client.post<String>(
      config.endpoint,
      data: OriginalProtocol.encode(method, {
        ...data,
        'token': tokenLookup?.call() ?? '',
      }),
      options: Options(
        responseType: ResponseType.plain,
        contentType: 'text/plain',
        headers: {
          'user-agent': 'Dart/3.11 (dart:io)',
          'version': '4.0.0',
          'version-number': '4000',
          'pk-id': OriginalProtocol.packageId,
          'build-time': OriginalProtocol.buildTime,
          'platform': 'android',
          'platform-version': 'CP21.260306.017.A1 dev-keys',
          ...config.headers,
        },
      ),
    );
    final d = OriginalProtocol.decode(r.data ?? '');
    if (d['code'].toString() != '1') {
      if (['666', '999'].contains(d['code'].toString())) {
        throw const FormatException('原片源客户端校验失败，请检查适配配置');
      }
      throw FormatException(cleanHtml((d['msg'] ?? '片源请求失败').toString()));
    }
    return d;
  }

  @override
  Future<List<Category>> categories() async {
    final d = await request('nav');
    return [
      for (final v in d['data'] as List? ?? [])
        if (v['type_id'].toString() != '58' && v['type_name'] != '直播')
          Category(v['type_id'].toString(), v['type_name'].toString(), {
            for (final k in ['class', 'area', 'lang', 'year'])
              if ((v['type_extend']?[k] ?? '').toString().isNotEmpty)
                k: (v['type_extend'][k] as String).split(',').toSet().toList(),
          }),
      const Category('@rank:1', '日榜'),
      const Category('@rank:2', '周榜'),
      const Category('@rank:3', '月榜'),
      const Category('@rank:4', '总榜'),
      const Category('@rank:5', '短剧热榜'),
    ];
  }

  @override
  Future<CatalogPage> browse({
    String category = '',
    String query = '',
    int page = 1,
    Map<String, String> filters = const {},
  }) async {
    if (category == '58') return CatalogPage(const [], page, page);
    if (query.isEmpty && category.isEmpty) {
      final d = await request('index_recommend');
      final seen = <String>{};
      // Only actual video groups are consumed. Banners and advertising configuration are ignored.
      final films = [
        for (final g in d['data']?['videos'] as List? ?? [])
          if (g['type_id'].toString() != '58')
            for (final v in g['vlist'] as List? ?? [])
              if (!_live(v))
                MacCmsProvider.parseFilm(
                  Map<String, dynamic>.from(v),
                  const {},
                ),
      ].where((v) => seen.add(v.id)).toList();
      return CatalogPage(films, 1, 1);
    }
    final Map<String, dynamic> d;
    if (query.isNotEmpty) {
      d = await request('search', {
        'pg': page,
        'tid': int.tryParse(category) ?? 0,
        'text': query,
      });
    } else if (category.startsWith('@rank:')) {
      d = await request('rank_video_list', {
        'id': int.parse(category.substring(6)),
      });
    } else {
      d = await request('video_list', {
        'pg': page,
        'tid': int.tryParse(category) ?? 1,
        'class': '',
        'area': '',
        'lang': '',
        'year': '',
        'order': '',
        ...filters,
      });
    }
    if (d['data'] is! List) throw const FormatException('片源响应缺少影片列表');
    return CatalogPage(
      (d['data'] as List)
          .where((v) => !_live(v))
          .map(
            (v) => MacCmsProvider.parseFilm(
              Map<String, dynamic>.from(v),
              const {},
            ),
          )
          .toList(),
      int.tryParse(d['page'].toString()) ?? page,
      int.tryParse(d['pagecount'].toString()) ?? page,
    );
  }

  static Film parseDetail(Map<String, dynamic> v) {
    final raw = [
      for (final p in v['vod_url_with_player'] as List? ?? [])
        if (![
          'dsxzb',
          'covip',
        ].contains((p['code'] ?? '').toString().toLowerCase()))
          PlayLine(
            (p['name'] ?? p['code'] ?? '线路').toString(),
            MacCmsProvider.parseFilm(
              {'vod_play_url': p['url']},
              parseHeaders(p['headers']),
            ).lines.expand((l) => l.episodes).toList(),
            {
              'code': p['code'] ?? '',
              'parse_api': p['parse_api'] ?? '',
              'parse_secret': p['parse_secret'] == true,
              'extra_parse_api': p['extra_parse_api'] ?? '',
              'link_features': p['link_features'] ?? '',
              'un_link_features': p['un_link_features'] ?? '',
            },
          ),
    ];
    return MacCmsProvider.parseFilm({
      ...v,
      'type_name': v['vod_class'],
    }, const {}).withLines(raw);
  }

  @override
  Future<Film> detail(Film f) async {
    if (f.typeId == '58') throw const FormatException('直播已移除，请选择点播影片');
    if (_sign.isEmpty || _length <= 0) {
      throw const FormatException('此构建尚未配置原 APK 适配参数');
    }
    final d = await request('video_detail', {
      'id': int.parse(f.id),
      'sign_md5': _sign,
      'apk_path': _apkPath,
      'apk_length': _length,
    });
    final v = d['data']?['vod_info'];
    if (v is! Map) throw const FormatException('影片详情不存在');
    if (_live(v)) throw const FormatException('直播已移除，请选择点播影片');
    return parseDetail(Map<String, dynamic>.from(v));
  }

  static bool _live(Map v) =>
      v['type_id'].toString() == '58' ||
      v['type_name'] == '直播' ||
      (v['vod_url_with_player'] as List? ?? []).any(
        (p) => p['code'] == 'dsxzb',
      );

  static Map<String, String> parseHeaders(dynamic value) {
    if (value == null || value == '') return {};
    if (value is Map) {
      return value.map((k, v) => MapEntry(k.toString(), v.toString()));
    }
    final text = value.toString().trim();
    if (text.startsWith('{')) {
      final v = jsonDecode(text);
      if (v is Map) return parseHeaders(v);
    }
    final result = <String, String>{};
    for (final line in text.split(RegExp(r'[\r\n]+'))) {
      final at = line.indexOf(':');
      if (at > 0) {
        result[line.substring(0, at).trim()] = line.substring(at + 1).trim();
      }
    }
    return result;
  }

  static bool directUrl(String value, PlayLine line) {
    final uri = Uri.tryParse(value);
    if (uri == null ||
        !['http', 'https'].contains(uri.scheme) ||
        uri.host.isEmpty) {
      return false;
    }
    final excluded = (line.metadata['un_link_features'] ?? '')
        .toString()
        .split('#')
        .where((s) => s.isNotEmpty);
    if (excluded.any(value.contains)) return false;
    final patterns = [
      ...['.m3u8', '.mp4', '.flv', '.mkv', '.mpd'],
      ...(line.metadata['link_features'] ?? '')
          .toString()
          .split('#')
          .where((s) => s.isNotEmpty),
    ];
    return patterns.any(value.contains);
  }

  @override
  Future<Episode> resolveEpisode(
    Film film,
    PlayLine line,
    Episode episode,
  ) async {
    if (line.metadata['code'] == 'dsxzb') {
      throw const FormatException('直播已移除，请选择点播影片');
    }
    if ((line.metadata['code'] ?? '').toString().toLowerCase() == 'covip') {
      throw const FormatException('covip 线路已停用，请选择其他线路');
    }
    if (directUrl(episode.url, line)) return mediaCheck(episode);
    var raw = episode.url;
    if (line.metadata['parse_secret'] == true) {
      final d = await request('secret_parse_api_url', {
        'url': raw,
        'player_code': line.metadata['code'],
      });
      if (d['data'] is String && (d['data'] as String).isNotEmpty) {
        raw = d['data'];
      }
    }
    final endpoints = [
      (line.metadata['parse_api'] ?? '').toString(),
      ...(line.metadata['extra_parse_api'] ?? '').toString().split('\n'),
    ].where((s) => s.trim().isNotEmpty);
    FormatException? mediaFailure;
    final checked = <String>{};
    for (final endpoint in endpoints.toSet()) {
      try {
        final r = await client.get<String>(
          endpoint.trim() + Uri.encodeComponent(raw),
          options: Options(
            responseType: ResponseType.plain,
            headers: {'user-agent': 'Dart/3.11 (dart:io)'},
          ),
        );
        final d = OriginalProtocol.decodeParser(r.data ?? '');
        final url = (d['url'] ?? '').toString();
        final uri = Uri.tryParse(url);
        if (!['200', '1'].contains(d['code'].toString()) ||
            uri == null ||
            !['http', 'https'].contains(uri.scheme) ||
            uri.host.isEmpty) {
          continue;
        }
        final headers = {...episode.headers, ...parseHeaders(d['headers'])};
        final ua = d['ua'] ?? d['UA'];
        if (ua is String && ua.isNotEmpty) headers['User-Agent'] = ua;
        if (!checked.add(url)) continue;
        try {
          return await mediaCheck(Episode(episode.name, url, headers));
        } on FormatException catch (e) {
          mediaFailure = e;
        }
      } on DioException {
        continue;
      } on FormatException {
        continue;
      }
    }
    throw mediaFailure ?? const FormatException('此线路暂时解析失败，请切换线路重试');
  }
}
