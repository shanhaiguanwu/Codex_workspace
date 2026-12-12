import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:dio/dio.dart';

import '../domain/models.dart';
import 'catalog.dart';
import 'original_protocol.dart';
import 'original_update.dart';
import 'media_probe.dart';

const legacyOriginalSourceEndpoint = 'http://app2.dsx.ac/ndsx.php/v7/logs';
const originalSource = SourceConfig(
  name: '原 APK 片源',
  endpoint: OriginalRoute.endpoint,
  kind: 'original',
);

class _RouteFailure extends FormatException {
  const _RouteFailure(super.message);
}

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
  static const _apkPath = '/data/app/app.qingying.qingying/base.apk';
  static const _catalogMethods = {
    'nav',
    'index_recommend',
    'search',
    'rank_video_list',
    'video_list',
    'video_detail',
    'secret_parse_api_url',
  };
  OriginalRoute _route = OriginalRoute.bundled;
  Future<bool>? _checking;
  DateTime? _lastCheck;
  void Function(String?)? _saveRoute;
  bool get updated => _route != OriginalRoute.bundled;
  String get version => _route.version;
  int _manualRevision = 0;
  int get manualRevision => _manualRevision;
  String? updateStatus;
  String? lastRecoveryError;
  bool get checking => _checking != null;

  void enableUpdates(String? cached, void Function(String?) save) {
    if (config.identity != originalSource.identity) return;
    _saveRoute = save;
    _route = OriginalRoute.restore(cached) ?? OriginalRoute.bundled;
  }

  static bool _recoverable(Object error) {
    if (error is _RouteFailure) return true;
    if (error is! DioException) return false;
    final status = error.response?.statusCode;
    return error.error is IOException ||
        error.type == DioExceptionType.connectionError ||
        error.type == DioExceptionType.connectionTimeout ||
        error.type == DioExceptionType.receiveTimeout ||
        error.type == DioExceptionType.sendTimeout ||
        status == 404 ||
        status == 410 ||
        (status != null && status >= 500);
  }

  Future<bool> checkUpdate({String? json}) {
    if (_saveRoute == null || checking) return Future.value(false);
    return _recover(_route, manual: true, json: json);
  }

  Future<bool> _recover(
    OriginalRoute failed, {
    bool manual = false,
    String? json,
  }) {
    if (_route != failed) return Future.value(true);
    if (_checking != null) return _checking!;
    final now = DateTime.now();
    if (!manual &&
        _lastCheck != null &&
        now.difference(_lastCheck!) < const Duration(minutes: 5)) {
      return Future.value(false);
    }
    if (!manual) _lastCheck = now;
    lastRecoveryError = null;
    updateStatus = null;
    return _checking = _check(failed, manual: manual, json: json)
        .then((ok) {
          if (!ok && !manual) lastRecoveryError = updateStatus;
          return ok;
        })
        .whenComplete(() => _checking = null);
  }

  Future<bool> _probe(OriginalRoute next, CancelToken cancel) async {
    try {
      final nav = (await _post(next, 'nav', const {}, cancel: cancel))['data'];
      if (nav is! List ||
          !nav.whereType<Map>().any(
            (v) =>
                v['type_name'] is String &&
                v['type_name'] != '直播' &&
                v['type_id'].toString() != '58' &&
                int.tryParse('${v['type_id']}') != null,
          )) {
        return false;
      }
      final home = await _post(
        next,
        'index_recommend',
        const {},
        cancel: cancel,
      );
      final groups = home['data']['videos'] as List;
      final ids = groups
          .whereType<Map>()
          .where((g) => g['vlist'] is List && g['type_id'].toString() != '58')
          .expand((g) => (g['vlist'] as List).whereType<Map>())
          .where(
            (v) =>
                !_live(v) &&
                v['vod_name'] is String &&
                int.tryParse('${v['vod_id']}') != null,
          )
          .map((v) => int.parse('${v['vod_id']}'))
          .where((id) => id > 0)
          .toSet()
          .take(3);
      for (final id in ids) {
        if (cancel.isCancelled) return false;
        try {
          final detail = await _post(next, 'video_detail', {
            'id': id,
          }, cancel: cancel);
          final info = detail['data']?['vod_info'];
          if (info is Map<String, dynamic> &&
              info['vod_id'].toString() == '$id' &&
              !_live(info) &&
              parseDetail(info).playable &&
              !cancel.isCancelled) {
            return true;
          }
        } on _RouteFailure {
          return false;
        } on FormatException {
          continue;
        }
      }
      return false;
    } catch (_) {
      return false;
    }
  }

  Future<bool> _check(
    OriginalRoute failed, {
    required bool manual,
    String? json,
  }) async {
    final cancel = CancelToken();
    final timer = Timer(const Duration(seconds: 12), () => cancel.cancel());
    try {
      // A cached endpoint may be gone while the bundled one has recovered.
      if (!manual && updated && await _probe(OriginalRoute.bundled, cancel)) {
        _route = OriginalRoute.bundled;
        updateStatus = '已恢复内置片源 $version';
        _saveRoute!(null);
        return true;
      }
      final routes = json == null
          ? await failed.discover(client, cancel)
          : failed.candidates(json);
      if (routes.isEmpty) {
        updateStatus = '没有比当前 $version 更新的兼容 V7 配置';
        return false;
      }
      for (final next in routes) {
        if (cancel.isCancelled) break;
        if (!await _probe(next, cancel)) continue;
        _route = next;
        if (manual) _manualRevision++;
        updateStatus = '已验证并切换至 $version';
        _saveRoute!(next.encoded);
        return true;
      }
      updateStatus = cancel.isCancelled
          ? '验证超时，已保留原配置'
          : '候选接口未通过分类、首页或详情验证，已保留原配置';
      return false;
    } on FormatException {
      updateStatus = '配置格式不正确，请检查 V7 JSON';
      return false;
    } catch (_) {
      // Preserve the original error if discovery fails.
      updateStatus = '无法读取更新目录，已保留原配置';
      return false;
    } finally {
      timer.cancel();
    }
  }

  Future<Map<String, dynamic>> request(
    String method, [
    Map<String, dynamic> data = const {},
  ]) async {
    // Login, account, social and sync requests always stay on the configured host.
    if (_saveRoute == null || !_catalogMethods.contains(method)) {
      return _post(OriginalRoute.bundled, method, data);
    }
    final current = _route;
    try {
      final result = await _post(current, method, data);
      if (method == 'index_recommend') lastRecoveryError = null;
      return result;
    } catch (error) {
      if (!_recoverable(error) || !await _recover(current)) rethrow;
      return _post(_route, method, data);
    }
  }

  Future<Map<String, dynamic>> _post(
    OriginalRoute route,
    String method,
    Map<String, dynamic> data, {
    CancelToken? cancel,
  }) async {
    final bundled = route == OriginalRoute.bundled;
    final r = await client.post<String>(
      bundled ? config.endpoint : route.url,
      cancelToken: cancel,
      data: route.protocol.encodeRequest(method, {
        ...data,
        if (method == 'video_detail') ...{
          'sign_md5': route.sign,
          'apk_path': _apkPath,
          'apk_length': route.length,
        },
        'token': bundled && cancel == null ? tokenLookup?.call() ?? '' : '',
      }),
      options: Options(
        followRedirects: false,
        connectTimeout: cancel == null ? null : const Duration(seconds: 3),
        receiveTimeout: cancel == null ? null : const Duration(seconds: 4),
        responseType: ResponseType.plain,
        contentType: 'text/plain',
        headers: {
          ...route.headers,
          if (bundled && cancel == null) ...config.headers,
        },
      ),
    );
    final Map<String, dynamic> d;
    try {
      d = route.protocol.decodeResponse(r.data ?? '');
    } on FormatException catch (e) {
      throw _RouteFailure(e.message);
    } on ArgumentError {
      throw const _RouteFailure('片源响应解密失败');
    }
    if (d['code'].toString() != '1') {
      if (['666', '999'].contains(d['code'].toString())) {
        throw const _RouteFailure('原片源客户端校验失败，请检查适配配置');
      }
      throw FormatException(cleanHtml((d['msg'] ?? '片源请求失败').toString()));
    }
    if (method == 'nav' && d['data'] is! List ||
        method == 'index_recommend' &&
            (d['data'] is! Map || d['data']['videos'] is! List)) {
      throw const _RouteFailure('片源返回的目录格式已变化');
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
    if (_route.sign.isEmpty || _route.length <= 0) {
      throw const FormatException('此构建尚未配置原 APK 适配参数');
    }
    final d = await request('video_detail', {'id': int.parse(f.id)});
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
            headers: {'user-agent': _route.userAgent},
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
