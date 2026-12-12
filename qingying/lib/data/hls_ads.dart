import 'dart:convert';
import 'dart:io';
import 'dart:math';

/// Only rewrite complete, simple VOD playlists. Changing the segment sequence
/// would otherwise break implicit encryption IVs or byte offsets.
class CleanPlaylist {
  final String text;
  final int removedMs;
  final int originalMs;
  final List<(int, int)> cuts;
  const CleanPlaylist._(this.text, this.removedMs, this.originalMs, this.cuts);

  int fromOriginal(int position) {
    var result = position;
    for (final (start, end) in cuts) {
      result -= (position - start).clamp(0, end - start);
    }
    return result;
  }

  static CleanPlaylist? filter(Uri base, String text) {
    if (!text.startsWith('#EXTM3U') ||
        !text.trimRight().endsWith('#EXT-X-ENDLIST') ||
        text.contains(r'{$') ||
        RegExp(
          r'#EXT-X-(KEY|MAP|BYTERANGE|STREAM-INF|MEDIA:|START|PART|GAP|SKIP|I-FRAMES-ONLY|DEFINE|DATERANGE|SESSION-KEY)',
        ).hasMatch(text)) {
      return null;
    }
    final lines = const LineSplitter()
        .convert(text)
        .map((v) => v.trim())
        .toList();
    final clips = <Uri>[];
    final times = [0];
    final boundaries = <int>[];
    final marked = <(int, int)>[];
    int? cue, duration;
    for (final row in lines) {
      if (row.isEmpty) continue;
      if (row.startsWith('#EXTINF:')) {
        final seconds = double.tryParse(row.substring(8).split(',').first);
        if (duration != null ||
            seconds == null ||
            !seconds.isFinite ||
            seconds <= 0 ||
            seconds > 3600) {
          return null;
        }
        duration = (seconds * 1000).round();
      } else if (row == '#EXT-X-CUE-OUT' || row.startsWith('#EXT-X-CUE-OUT:')) {
        if (cue != null) return null;
        cue = clips.length;
      } else if (row == '#EXT-X-CUE-IN' || row.startsWith('#EXT-X-CUE-IN:')) {
        if (cue == null || cue >= clips.length) return null;
        marked.add((cue, clips.length));
        cue = null;
      } else if (row == '#EXT-X-DISCONTINUITY') {
        boundaries.add(clips.length);
      } else if (!row.startsWith('#')) {
        if (duration == null) return null;
        final raw = Uri.tryParse(row);
        if (raw == null) return null;
        final uri = base.resolveUri(raw);
        if (!['http', 'https'].contains(uri.scheme) ||
            uri.host.isEmpty ||
            uri.userInfo.isNotEmpty) {
          return null;
        }
        clips.add(uri);
        times.add(times.last + duration);
        duration = null;
      }
    }
    if (cue != null || duration != null || clips.isEmpty) return null;
    final skip = <int>{};
    void mark(int a, int b) {
      for (var i = a; i < b; i++) {
        skip.add(i);
      }
    }

    for (final (a, b) in marked) {
      if (times[b] - times[a] <= 180000) mark(a, b);
    }
    // A discontinuity alone can be a codec change. Require a short block
    // outside the main directory, with the same content repeated elsewhere.
    final repeats = <String, List<(int, int)>>{};
    String folder(Uri u) =>
        '${u.authority}${u.path.substring(0, u.path.lastIndexOf('/') + 1)}';
    for (var i = 1; i < boundaries.length; i++) {
      final a = boundaries[i - 1], b = boundaries[i];
      if (a == 0 ||
          b >= clips.length ||
          b <= a ||
          b - a > 48 ||
          times[b] - times[a] > 90000) {
        continue;
      }
      final main = folder(clips[a - 1]);
      if (main != folder(clips[b]) || main == folder(clips[a])) continue;
      final block = clips.sublist(a, b);
      if (block.map((u) => u.path).toSet().length < 2) continue;
      if (block.any((u) => folder(u) != folder(block.first))) continue;
      final key = jsonEncode([
        for (var j = a; j < b; j++)
          [clips[j].authority, clips[j].path, times[j + 1] - times[j]],
      ]);
      (repeats[key] ??= []).add((a, b));
    }
    for (final group in repeats.values) {
      if (group.length < 2 || times.last < 300000) continue;
      for (final (a, b) in group) {
        mark(a, b);
      }
    }
    if (skip.isEmpty || skip.length == clips.length) return null;
    final cuts = <(int, int)>[];
    var removed = 0;
    for (var i = 0; i < clips.length;) {
      if (!skip.contains(i)) {
        i++;
        continue;
      }
      final start = times[i];
      while (skip.contains(i)) {
        i++;
      }
      cuts.add((start, times[i]));
      removed += times[i] - start;
    }
    if (removed * 3 > times.last || removed > 600000) return null;
    final out = StringBuffer();
    var index = 0;
    var boundary = false;
    var wroteClip = false;
    for (final row in lines) {
      if (row.isEmpty ||
          row.startsWith('#EXT-X-CUE-') ||
          row.startsWith('#EXT-OATCLS-SCTE35') ||
          row.startsWith('#EXT-X-ASSET:')) {
        continue;
      }
      if (row == '#EXT-X-DISCONTINUITY') {
        boundary = true;
      } else if (row.startsWith('#EXTINF:') ||
          row.startsWith('#EXT-X-PROGRAM-DATE-TIME:')) {
        if (skip.contains(index)) continue;
        if (boundary && wroteClip) out.writeln('#EXT-X-DISCONTINUITY');
        boundary = false;
        out.writeln(row);
      } else if (row.startsWith('#')) {
        out.writeln(row);
      } else {
        if (!skip.contains(index)) {
          out.writeln(clips[index]);
          wroteClip = true;
        }
        index++;
      }
    }
    return CleanPlaylist._(out.toString(), removed, times.last, cuts);
  }
}

/// The player receives a short-lived playlist. Media requests still go directly
/// to the original CDN with the episode's headers.
class PlaylistServer {
  final HttpServer _server;
  final String url;
  PlaylistServer._(this._server, this.url);

  static Future<PlaylistServer> open(CleanPlaylist playlist) async {
    final random = Random.secure();
    final token = base64Url.encode(
      List.generate(24, (_) => random.nextInt(256)),
    );
    final path = '/$token/index.m3u8';
    final data = utf8.encode(playlist.text);
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    server.listen((request) async {
      final response = request.response;
      try {
        if (request.uri.path != path ||
            !['GET', 'HEAD'].contains(request.method)) {
          response.statusCode = 404;
        } else {
          response.headers.set('Cache-Control', 'no-store');
          response.headers.set('Content-Type', 'application/vnd.apple.mpegurl');
          response.contentLength = data.length;
          if (request.method == 'GET') response.add(data);
        }
        await response.close();
      } on IOException {
        // Player closed the playlist when switching tracks.
      }
    });
    return PlaylistServer._(server, 'http://127.0.0.1:${server.port}$path');
  }

  Future<void> close() async {
    await _server.close(force: true);
  }
}
