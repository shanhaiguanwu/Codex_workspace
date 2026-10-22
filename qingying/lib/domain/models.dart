import 'dart:convert';

class Episode {
  final String name, url;
  final Map<String, String> headers;
  const Episode(this.name, this.url, [this.headers = const {}]);
  factory Episode.fromJson(Map<String, dynamic> j) => Episode(
    j['name'] ?? '播放',
    j['url'] ?? '',
    Map<String, String>.from(j['headers'] ?? {}),
  );
  Map<String, dynamic> toJson() => {
    'name': name,
    'url': url,
    'headers': headers,
  };
}

class PlayLine {
  final String name;
  final List<Episode> episodes;
  final Map<String, dynamic> metadata;
  const PlayLine(this.name, this.episodes, [this.metadata = const {}]);
  factory PlayLine.fromJson(Map<String, dynamic> j) => PlayLine(
    j['name'] ?? '默认',
    (j['episodes'] as List? ?? [])
        .map((e) => Episode.fromJson(Map<String, dynamic>.from(e)))
        .toList(),
    Map<String, dynamic>.from(j['metadata'] ?? {}),
  );
  Map<String, dynamic> toJson() => {
    'name': name,
    'episodes': episodes.map((e) => e.toJson()).toList(),
    'metadata': metadata,
  };
}

class Film {
  final String id,
      title,
      poster,
      description,
      genre,
      year,
      area,
      remarks,
      score,
      director,
      actors;
  final List<PlayLine> lines;
  final String typeId;
  final Map<String, dynamic> metadata;
  const Film({
    required this.id,
    required this.title,
    this.poster = '',
    this.description = '',
    this.genre = '',
    this.year = '',
    this.area = '',
    this.remarks = '',
    this.score = '',
    this.director = '',
    this.actors = '',
    this.lines = const [],
    this.typeId = '',
    this.metadata = const {},
  });
  factory Film.fromJson(Map<String, dynamic> j) => Film(
    id: j['id'].toString(),
    title: j['title'] ?? '',
    poster: j['poster'] ?? '',
    description: j['description'] ?? '',
    genre: j['genre'] ?? '',
    year: j['year'] ?? '',
    area: j['area'] ?? '',
    remarks: j['remarks'] ?? '',
    score: j['score'] ?? '',
    director: j['director'] ?? '',
    actors: j['actors'] ?? '',
    typeId: (j['typeId'] ?? '').toString(),
    metadata: Map<String, dynamic>.from(j['metadata'] ?? {}),
    lines: (j['lines'] as List? ?? [])
        .map((e) => PlayLine.fromJson(Map<String, dynamic>.from(e)))
        .toList(),
  );
  Map<String, dynamic> toJson() => {
    'id': id,
    'title': title,
    'poster': poster,
    'description': description,
    'genre': genre,
    'year': year,
    'area': area,
    'remarks': remarks,
    'score': score,
    'director': director,
    'actors': actors,
    'typeId': typeId,
    'metadata': metadata,
    'lines': lines.map((e) => e.toJson()).toList(),
  };
  Film withLines(List<PlayLine> value) => Film.fromJson({
    ...toJson(),
    'lines': value.map((v) => v.toJson()).toList(),
  });
  String encode() => jsonEncode(toJson());
  bool get playable => lines.any((l) => l.episodes.isNotEmpty);
}

class Category {
  final String id, name;
  final Map<String, List<String>> filters;
  const Category(this.id, this.name, [this.filters = const {}]);
}

class CatalogPage {
  final List<Film> items;
  final int page, pages;
  const CatalogPage(this.items, this.page, this.pages);
  bool get hasMore => page < pages;
}

class WatchEntry {
  final Film film;
  final int line, episode, positionMs, durationMs, updatedAt;
  const WatchEntry(
    this.film,
    this.line,
    this.episode,
    this.positionMs,
    this.durationMs,
    this.updatedAt,
  );
}

/// Resolve saved lines by stable identity because removed/reordered lines shift indices.
int resumeLineIndex(Film film, WatchEntry? watch) {
  final first = film.lines.indexWhere((l) => l.episodes.isNotEmpty);
  if (watch == null) return first;
  if (watch.line >= 0 && watch.line < watch.film.lines.length) {
    final previous = watch.film.lines[watch.line];
    final code = (previous.metadata['code'] ?? '').toString();
    final index = film.lines.indexWhere(
      (l) =>
          l.episodes.isNotEmpty &&
          (code.isNotEmpty
              ? l.metadata['code'] == code
              : l.name == previous.name),
    );
    return index >= 0 ? index : first;
  }
  return first;
}

class SourceConfig {
  final String name, endpoint, kind;
  final Map<String, String> headers;
  const SourceConfig({
    required this.name,
    required this.endpoint,
    this.kind = 'maccms',
    this.headers = const {},
  });
  factory SourceConfig.fromJson(Map<String, dynamic> j) => SourceConfig(
    name: j['name'] ?? '我的片源',
    endpoint: j['endpoint'] ?? '',
    kind: j['kind'] ?? 'maccms',
    headers: Map<String, String>.from(j['headers'] ?? {}),
  );
  Map<String, dynamic> toJson() => {
    'name': name,
    'endpoint': endpoint,
    'kind': kind,
    'headers': headers,
  };
  String get identity => '$kind:$endpoint';
}
