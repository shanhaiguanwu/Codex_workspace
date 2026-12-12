import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:path/path.dart' as p;
import 'package:sqflite/sqflite.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart' as ffi;
import 'package:path_provider/path_provider.dart';

import '../domain/models.dart';
import 'direct_catalog.dart';
import 'original_catalog.dart';

class LibraryStore extends ChangeNotifier {
  final Database db;
  LibraryStore(this.db);
  static Future<LibraryStore> open({String? databasePath}) async {
    if (Platform.isWindows) {
      ffi.sqfliteFfiInit();
      databaseFactory = ffi.databaseFactoryFfi;
    }
    final db = await openDatabase(
      databasePath ??
          p.join(
            Platform.isWindows
                ? (await getApplicationSupportDirectory()).path
                : await getDatabasesPath(),
            'qingying.db',
          ),
      version: 3,
      onCreate: (db, v) async {
        await db.execute(
          'CREATE TABLE favorites (key TEXT PRIMARY KEY, source TEXT NOT NULL, film TEXT NOT NULL, updated INTEGER NOT NULL)',
        );
        await db.execute(
          'CREATE TABLE history (key TEXT PRIMARY KEY, source TEXT NOT NULL, film TEXT NOT NULL, line INTEGER NOT NULL, episode INTEGER NOT NULL, position INTEGER NOT NULL, duration INTEGER NOT NULL, updated INTEGER NOT NULL)',
        );
      },
      onUpgrade: (db, from, _) async {
        if (from < 2) {
          final oldSource =
              '${originalSource.kind}:$legacyOriginalSourceEndpoint';
          final newSource = originalSource.identity;
          final suffixStart = oldSource.length + 1;
          for (final table in ['history', 'favorites']) {
            // When both versions have a record, keep the most recently updated one.
            await db.execute(
              '''
              UPDATE OR REPLACE $table
              SET key = ? || substr(key, ?), source = ?
              WHERE source = ? AND NOT EXISTS (
                SELECT 1 FROM $table AS current
                WHERE current.key = ? || substr($table.key, ?)
                  AND current.updated >= $table.updated
              )
              ''',
              [
                newSource,
                suffixStart,
                newSource,
                oldSource,
                newSource,
                suffixStart,
              ],
            );
            await db.delete(table, where: 'source = ?', whereArgs: [oldSource]);
          }
        }
        if (from < 3) {
          // Keep the original records intact. Copy only episode labels for
          // matching, never old playback URLs, parser settings or headers.
          final source = directSource.identity;
          for (final table in ['history', 'favorites']) {
            final rows = await db.query(
              table,
              where: 'source = ?',
              whereArgs: [originalSource.identity],
              orderBy: 'updated DESC',
            );
            for (final row in rows) {
              Film film;
              try {
                film = Film.fromJson(jsonDecode(row['film'] as String));
              } on FormatException {
                continue;
              } on TypeError {
                continue;
              }
              if (!film.id.startsWith('local:')) {
                film = Film.fromJson({
                  ...film.toJson(),
                  'id': directId(film),
                  'metadata': {},
                  'lines': [
                    for (final line in film.lines)
                      PlayLine(line.name, [
                        for (final e in line.episodes) Episode(e.name, ''),
                      ]).toJson(),
                  ],
                });
              }
              await db.insert(table, {
                ...row,
                'source': source,
                'key': '$source::${film.id}',
                'film': film.encode(),
              }, conflictAlgorithm: ConflictAlgorithm.ignore);
            }
          }
        }
      },
    );
    return LibraryStore(db);
  }

  String key(String source, Film f) => '$source::${f.id}';
  Future<bool> isFavorite(String source, Film f) async => (await db.query(
    'favorites',
    where: 'key=?',
    whereArgs: [key(source, f)],
    limit: 1,
  )).isNotEmpty;
  Future<void> toggleFavorite(String source, Film f) async {
    final k = key(source, f);
    if (await isFavorite(source, f)) {
      await db.delete('favorites', where: 'key=?', whereArgs: [k]);
    } else {
      await db.insert('favorites', {
        'key': k,
        'source': source,
        'film': f.encode(),
        'updated': DateTime.now().millisecondsSinceEpoch,
      }, conflictAlgorithm: ConflictAlgorithm.replace);
    }
    notifyListeners();
  }

  Future<List<Film>> favorites(String source) async => (await db.query(
    'favorites',
    where: 'source=?',
    whereArgs: [source],
    orderBy: 'updated DESC',
  )).map((r) => Film.fromJson(jsonDecode(r['film'] as String))).toList();
  Future<void> remember(
    String source,
    Film f,
    int line,
    int episode,
    int position,
    int duration,
  ) async {
    await db.insert('history', {
      'key': key(source, f),
      'source': source,
      'film': f.encode(),
      'line': line,
      'episode': episode,
      'position': position,
      'duration': duration,
      'updated': DateTime.now().millisecondsSinceEpoch,
    }, conflictAlgorithm: ConflictAlgorithm.replace);
    notifyListeners();
  }

  WatchEntry _watch(Map<String, Object?> r) => WatchEntry(
    Film.fromJson(jsonDecode(r['film'] as String)),
    r['line'] as int,
    r['episode'] as int,
    r['position'] as int,
    r['duration'] as int,
    r['updated'] as int,
  );
  Future<List<WatchEntry>> history(String source) async => (await db.query(
    'history',
    where: 'source=?',
    whereArgs: [source],
    orderBy: 'updated DESC',
    limit: 200,
  )).map(_watch).toList();
  Future<WatchEntry?> lastWatch(String source, Film f) async {
    final rows = await db.query(
      'history',
      where: 'key=?',
      whereArgs: [key(source, f)],
      limit: 1,
    );
    return rows.isEmpty ? null : _watch(rows.first);
  }

  Future<void> clearHistory() async {
    await db.delete('history');
    notifyListeners();
  }

  Future<void> deleteHistory(String source, Film f) async {
    await db.delete('history', where: 'key=?', whereArgs: [key(source, f)]);
    notifyListeners();
  }
}
