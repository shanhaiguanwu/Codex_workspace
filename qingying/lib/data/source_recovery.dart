import '../domain/models.dart';
import 'catalog.dart';
import 'media_probe.dart';

String normalizedTitle(String value) => value.toLowerCase().replaceAll(
  RegExp(r'[\s·•:：,，。.!！?？\-—_（）()《》「」【】\[\]]'),
  '',
);

Set<String> _people(String value) => value
    .split(RegExp(r'[,，、/|;；]'))
    .map(normalizedTitle)
    .where((v) => v.isNotEmpty && !['未知', '不详', '暂无'].contains(v))
    .toSet();

/// Deliberately conservative: never drop season numbers or use fuzzy titles.
bool sameRecoveryFilm(Film original, Film candidate) {
  if (normalizedTitle(original.title).isEmpty ||
      normalizedTitle(original.title) != normalizedTitle(candidate.title)) {
    return false;
  }
  final yearsKnown =
      RegExp(r'^\d{4}$').hasMatch(original.year) &&
      RegExp(r'^\d{4}$').hasMatch(candidate.year);
  if (yearsKnown && original.year != candidate.year) return false;
  if (original.id == candidate.id && !original.id.startsWith('vod:')) {
    return true;
  }
  bool overlaps(String a, String b) =>
      _people(a).intersection(_people(b)).isNotEmpty;
  for (final pair in [
    (original.director, candidate.director),
    (original.actors, candidate.actors),
  ]) {
    if (_people(pair.$1).isNotEmpty &&
        _people(pair.$2).isNotEmpty &&
        !overlaps(pair.$1, pair.$2)) {
      return false;
    }
  }
  return yearsKnown ||
      (overlaps(original.director, candidate.director) &&
          overlaps(original.actors, candidate.actors));
}

String _episodeKey(String value) {
  final normalized = normalizedTitle(value);
  final number = RegExp(
    r'^(?:第|ep)?0*(\d+)(?:集|话|期)?$',
    caseSensitive: false,
  ).firstMatch(normalized);
  return number == null ? normalized : 'episode:${number[1]}';
}

final _featureLabel = RegExp(
  r'^(?:正片|播放|高清|超清|蓝光|hd|bd|4k|1080p|720p|hd中字|hd国语|hd高清)$',
);

int recoveryEpisode(PlayLine original, int index, PlayLine candidate) {
  if (index < 0 || index >= original.episodes.length) return -1;
  final key = _episodeKey(original.episodes[index].name);
  if (original.episodes.length == 1 &&
      candidate.episodes.length == 1 &&
      _featureLabel.hasMatch(key) &&
      _featureLabel.hasMatch(_episodeKey(candidate.episodes.single.name))) {
    return 0;
  }
  if (key.isEmpty) return -1;
  final matches = [
    for (var i = 0; i < candidate.episodes.length; i++)
      if (_episodeKey(candidate.episodes[i].name) == key) i,
  ];
  return matches.length == 1 ? matches.single : -1;
}

class RecoveryMedia {
  final Film film;
  final PlayLine line;
  final int episode;
  final Episode media;
  const RecoveryMedia(this.film, this.line, this.episode, this.media);
}

Film recoveryFilmForLine(Film film, PlayLine line) {
  final id = line.metadata['search_film_id'];
  return id is String && id.isNotEmpty
      ? Film.fromJson({...film.toJson(), 'id': id})
      : film;
}

class SourceRecovery {
  final CatalogProvider provider;
  final Future<Episode> Function(Episode) mediaCheck;
  final Duration budget, requestTimeout;
  SourceRecovery(
    this.provider, {
    this.mediaCheck = MediaProbe.check,
    this.budget = const Duration(seconds: 90),
    this.requestTimeout = const Duration(seconds: 10),
  });

  Future<RecoveryMedia?> run({
    required Film film,
    required int line,
    required int episode,
    required bool Function() active,
    required void Function(String) progress,
    required Future<bool> Function(RecoveryMedia) tryPlay,
  }) async {
    final end = DateTime.now().add(budget);
    bool alive() => active() && DateTime.now().isBefore(end);
    Future<T> limited<T>(Future<T> value) {
      final remaining = end.difference(DateTime.now());
      return value.timeout(
        remaining < requestTimeout ? remaining : requestTimeout,
      );
    }

    final origin = line >= 0 && line < film.lines.length
        ? film.lines[line]
        : const PlayLine('', [Episode('正片', '')]);
    final visited = <String>{};
    String key(PlayLine l, int e) =>
        '${l.metadata['code'] ?? l.name}|${l.metadata['parse_api']}|${l.episodes[e].url}';
    if (line >= 0 &&
        line < film.lines.length &&
        episode >= 0 &&
        episode < origin.episodes.length) {
      visited.add(key(origin, episode));
    }
    var attempts = 0;
    Future<RecoveryMedia?> check(Film candidate) async {
      if (!alive() || candidate.genre == '直播') return null;
      for (final l in candidate.lines) {
        final code = (l.metadata['code'] ?? l.name).toString().toLowerCase();
        if (['covip', 'dsxzb'].contains(code)) continue;
        final e = recoveryEpisode(origin, episode, l);
        if (e < 0 || !visited.add(key(l, e))) continue;
        if (!alive() || attempts >= 12) return null;
        attempts++;
        progress('正在验证同片资源（$attempts/12）');
        try {
          final resolved = await limited(
            provider.resolveEpisode(
              recoveryFilmForLine(candidate, l),
              l,
              l.episodes[e],
            ),
          );
          if (!alive()) return null;
          final checked = await limited(mediaCheck(resolved));
          if (!alive()) return null;
          final result = RecoveryMedia(candidate, l, e, checked);
          if (await limited(tryPlay(result)) && alive()) return result;
        } catch (_) {
          // Each failure advances the bounded search; no alternate film is substituted.
        }
      }
      return null;
    }

    final existing = await check(film);
    if (existing != null || !alive()) return existing;
    progress('现有线路不可用，正在搜索同片资源…');
    try {
      final refreshed = await limited(provider.refreshForRecovery(film));
      if (sameRecoveryFilm(film, refreshed)) {
        // A fresh parser request can renew an expired media URL even when the
        // catalog token is unchanged. Retry each identity once after refresh.
        visited.clear();
        final result = await check(refreshed);
        if (result != null) return result;
      }
    } catch (_) {}
    final seen = <String>{film.id};
    var details = 0;
    for (var page = 1; page <= 2 && alive() && attempts < 12; page++) {
      try {
        final found = await limited(
          provider.browse(query: film.title, page: page),
        );
        for (final item in found.items.take(20)) {
          if (!alive() || attempts >= 12 || details >= 4) return null;
          if (!seen.add(item.id) ||
              normalizedTitle(item.title) != normalizedTitle(film.title)) {
            continue;
          }
          // Reject known metadata conflicts before requesting detail.
          if (film.year.isNotEmpty &&
              item.year.isNotEmpty &&
              film.year != item.year) {
            continue;
          }
          details++;
          try {
            final candidate = await limited(provider.detail(item));
            if (!sameRecoveryFilm(film, candidate)) continue;
            final result = await check(candidate);
            if (result != null) return result;
          } catch (_) {}
        }
        if (!found.hasMore) break;
      } catch (_) {
        break;
      }
    }
    return null;
  }
}
