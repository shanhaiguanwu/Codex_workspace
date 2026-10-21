import 'dart:convert';

import 'package:crypto/crypto.dart';

import '../domain/models.dart';
import '../domain/social.dart';
import 'catalog.dart';
import 'original_catalog.dart';

class SocialApi {
  final OriginalProvider provider;
  const SocialApi(this.provider);
  static String passwordDigest(String password) =>
      md5.convert(utf8.encode(password)).toString();
  static String groupKey(String filmId, int episode) =>
      md5.convert(utf8.encode('$filmId:$episode')).toString().substring(12, 32);
  Future<Map<String, dynamic>> login(
    String account,
    String password, {
    bool register = false,
  }) async {
    final d = await provider.request(register ? 'reg_username' : 'login', {
      register ? 'username' : 'account': account,
      'password': passwordDigest(password),
    });
    if (d['data'] is! Map || (d['data']['token'] ?? '').toString().isEmpty) {
      if (register) return login(account, password);
      throw const FormatException('服务未返回登录凭证');
    }
    return Map<String, dynamic>.from(d['data']);
  }

  Future<Map<String, dynamic>> profile() async {
    final d = await provider.request('current_user_info');
    if (d['data'] is! Map) throw const FormatException('服务未返回用户信息');
    return Map<String, dynamic>.from(d['data']);
  }

  Future<void> updateProfile(String nickname, String portrait) async {
    await provider.request('update_user_info', {
      'user_nick_name': nickname,
      'user_portrait': portrait,
    });
  }

  Future<void> changePassword(String oldPassword, String newPassword) async {
    await provider.request('change_password', {
      'old_password': passwordDigest(oldPassword),
      'new_password': passwordDigest(newPassword),
    });
  }

  Future<CommentPage> comments(
    String filmId, {
    int page = 1,
    String? parent,
  }) async {
    final d = await provider.request(
      parent == null ? 'comment_list' : 'reply_list',
      {parent == null ? 'vid' : 'pid': int.parse(parent ?? filmId), 'pg': page},
    );
    if (d['data'] is! List) throw const FormatException('评论列表格式不正确');
    final rows = (d['data'] as List)
        .whereType<Map>()
        .map((v) => FilmComment.fromJson(Map<String, dynamic>.from(v)))
        .toList();
    final total = int.tryParse(d['total'].toString());
    final limit = int.tryParse(d['limit'].toString()) ?? 20;
    return CommentPage(
      rows,
      page,
      total != null ? page * limit < total : rows.length >= limit,
    );
  }

  Future<void> publishComment(
    String filmId,
    String text, {
    String? parent,
  }) async {
    await provider.request(parent == null ? 'save_comment' : 'save_reply', {
      'vid': int.parse(filmId),
      if (parent != null) 'pid': int.parse(parent),
      'content': text,
    });
  }

  Future<void> deleteComment(String id) async {
    await provider.request('delete_comment', {'comment_id': int.parse(id)});
  }

  Future<void> reportComment(String id) async {
    await provider.request('report_comment', {'comment_id': int.parse(id)});
  }

  Future<List<DanmakuItem>> danmaku(String filmId, int episode) async {
    final d = await provider.request('dm_list', {
      'group_key': groupKey(filmId, episode),
    });
    if (d['data'] is! List) throw const FormatException('弹幕列表格式不正确');
    return (d['data'] as List)
        .whereType<Map>()
        .map((v) => DanmakuItem.fromJson(Map<String, dynamic>.from(v)))
        .where((v) => v.text.isNotEmpty && v.seconds >= 0 && v.seconds.isFinite)
        .take(10000)
        .toList()
      ..sort((a, b) => a.seconds.compareTo(b.seconds));
  }

  Future<void> sendDanmaku(
    String filmId,
    int episode,
    double seconds,
    String text,
    int color,
  ) async {
    await provider.request('send_dm', {
      'vid': int.parse(filmId),
      'sindex': episode,
      'v_time': seconds.toStringAsFixed(3),
      'content': text,
      'group_key': groupKey(filmId, episode),
      'color':
          'rgb(${(color >> 16) & 255},${(color >> 8) & 255},${color & 255})',
    });
  }

  Future<List<Film>> cloudFavorites({int page = 1}) async {
    final d = await provider.request('vod_collection_list', {
      'pg': page,
      'tid': 0,
    });
    return _films(d);
  }

  Future<List<Film>> cloudHistory({int page = 1}) async {
    final d = await provider.request('vod_history_list', {
      'pg': page,
      'limit': 20,
    });
    return _films(d, history: true);
  }

  List<Film> _films(Map<String, dynamic> d, {bool history = false}) {
    if (d['data'] is! List) throw const FormatException('云端片库格式不正确');
    return (d['data'] as List)
        .whereType<Map>()
        .map((v) {
          final f = MacCmsProvider.parseFilm(
            Map<String, dynamic>.from(v['vod_info'] is Map ? v['vod_info'] : v),
            const {},
          );
          return history
              ? Film.fromJson({
                  ...f.toJson(),
                  'metadata': {
                    'cloud_history': {
                      for (final key in [
                        'watch_time',
                        'total_time',
                        'last_play_time',
                        'player_code',
                        'video_section_index',
                      ])
                        key: v[key],
                    },
                  },
                })
              : f;
        })
        .where((f) => f.id.isNotEmpty)
        .toList();
  }

  static List<Map<String, dynamic>> historyPayload(List<WatchEntry> rows) => [
    for (final w in rows)
      if (int.tryParse(w.film.id) != null &&
          w.line >= 0 &&
          w.line < w.film.lines.length &&
          w.episode >= 0 &&
          w.episode < w.film.lines[w.line].episodes.length)
        {
          'vod_id': int.parse(w.film.id),
          'type_id': int.tryParse(w.film.typeId) ?? 0,
          'vod_name': w.film.title,
          'vod_pic': w.film.poster,
          'last_play_time': w.updatedAt,
          'watch_time': w.positionMs,
          'total_time': w.durationMs,
          'video_section_index': w.episode,
          'video_section_name': w.film.lines[w.line].episodes[w.episode].name,
          'player_code': w.film.lines[w.line].metadata['code'] ?? '',
        },
  ];
  Future<void> uploadHistory(List<WatchEntry> rows) async {
    final payload = historyPayload(rows);
    if (payload.isNotEmpty) {
      await provider.request('sync_offline_history', {'history_list': payload});
    }
  }

  static WatchEntry? cloudWatch(Film detailed, Map<String, dynamic> raw) {
    int n(String k) => int.tryParse(raw[k].toString()) ?? 0;
    var l = detailed.lines.indexWhere(
      (v) => v.metadata['code'] == raw['player_code'],
    );
    if (l < 0) l = 0;
    var e = n('video_section_index');
    if (l >= detailed.lines.length || detailed.lines[l].episodes.isEmpty) {
      return null;
    }
    if (e < 0 || e >= detailed.lines[l].episodes.length) e = 0;
    return WatchEntry(
      detailed,
      l,
      e,
      n('watch_time').clamp(0, 1 << 53),
      n('total_time').clamp(0, 1 << 53),
      n('last_play_time'),
    );
  }

  Future<void> collect(String id, bool value) async {
    await provider.request(
      value ? 'vod_collection_save' : 'vod_collection_cancel',
      {'vod_id': int.parse(id)},
    );
  }
}
