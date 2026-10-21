import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:path/path.dart' as p;
import 'package:sqflite/sqflite.dart';

import '../domain/models.dart';

class LibraryStore extends ChangeNotifier {
  final Database db;
  LibraryStore(this.db);
  static Future<LibraryStore> open() async {
    final db = await openDatabase(
      p.join(await getDatabasesPath(), 'qingying.db'),
      version: 1,
      onCreate: (db, v) async {
        await db.execute(
          'CREATE TABLE favorites (key TEXT PRIMARY KEY, source TEXT NOT NULL, film TEXT NOT NULL, updated INTEGER NOT NULL)',
        );
        await db.execute(
          'CREATE TABLE history (key TEXT PRIMARY KEY, source TEXT NOT NULL, film TEXT NOT NULL, line INTEGER NOT NULL, episode INTEGER NOT NULL, position INTEGER NOT NULL, duration INTEGER NOT NULL, updated INTEGER NOT NULL)',
        );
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
