import 'dart:convert';

class AccountSession {
  final String sourceId, token;
  final Map<String, dynamic> profile;
  const AccountSession(this.sourceId, this.token, this.profile);
  factory AccountSession.fromJson(Map<String, dynamic> j) => AccountSession(
    j['sourceId'] as String,
    j['token'] as String,
    Map<String, dynamic>.from(j['profile'] ?? {}),
  );
  Map<String, dynamic> toJson() => {
    'sourceId': sourceId,
    'token': token,
    'profile': {
      for (final key in [
        'user_id',
        'id',
        'user_name',
        'user_nick_name',
        'user_portrait',
      ])
        if (profile.containsKey(key)) key: profile[key],
    },
  };
  String get userId => (profile['user_id'] ?? profile['id'] ?? '').toString();
  String get name =>
      (profile['user_nick_name'] ?? profile['user_name'] ?? '我的账号').toString();
  String encode() => jsonEncode(toJson());
}

class FilmComment {
  final String id, userId, name, avatar, content, time;
  final int replies;
  const FilmComment({
    required this.id,
    required this.userId,
    required this.name,
    required this.avatar,
    required this.content,
    required this.time,
    this.replies = 0,
  });
  factory FilmComment.fromJson(Map<String, dynamic> j) => FilmComment(
    id: (j['comment_id'] ?? j['id'] ?? '').toString(),
    userId: (j['user_id'] ?? '').toString(),
    name: (j['user_nick_name'] ?? j['user_name'] ?? '影友').toString(),
    avatar: (j['user_portrait'] ?? '').toString(),
    content: (j['comment_content'] ?? j['content'] ?? '').toString(),
    time: (j['comment_time'] ?? '').toString(),
    replies: int.tryParse((j['reply_count'] ?? 0).toString()) ?? 0,
  );
}

class CommentPage {
  final List<FilmComment> items;
  final int page;
  final bool hasMore;
  const CommentPage(this.items, this.page, this.hasMore);
}

class DanmakuItem {
  final String id, text;
  final double seconds;
  final int color;
  const DanmakuItem(this.id, this.text, this.seconds, this.color);
  factory DanmakuItem.fromJson(Map<String, dynamic> j) {
    final raw = (j['color'] ?? '16777215').toString();
    final rgb = RegExp(r'^rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)$')
        .firstMatch(raw);
    final color = rgb != null
        ? ((int.parse(rgb[1]!).clamp(0, 255) << 16) |
              (int.parse(rgb[2]!).clamp(0, 255) << 8) |
              int.parse(rgb[3]!).clamp(0, 255))
        : raw.startsWith('#')
        ? int.tryParse(raw.substring(1), radix: 16)
        : raw.startsWith('0x')
        ? int.tryParse(raw.substring(2), radix: 16)
        : int.tryParse(raw);
    return DanmakuItem(
      (j['id'] ?? j['dm_id'] ?? '').toString(),
      (j['content'] ?? '').toString(),
      double.tryParse((j['v_time'] ?? 0).toString()) ?? 0,
      0xff000000 | ((color ?? 0xffffff) & 0xffffff),
    );
  }
}
