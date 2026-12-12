import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:path/path.dart' as p;
import 'package:qingying/data/library_store.dart';
import 'package:qingying/data/direct_catalog.dart';
import 'package:qingying/data/original_catalog.dart';
import 'package:qingying/domain/models.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

void main() {
  test(
    'upgrade restores old watch history and favorites alongside newer data',
    () async {
      sqfliteFfiInit();
      databaseFactory = databaseFactoryFfi;
      final directory = await Directory.systemTemp.createTemp(
        'qingying-library',
      );
      addTearDown(() => directory.delete(recursive: true));
      final path = p.join(directory.path, 'qingying.db');
      final db = await openDatabase(
        path,
        version: 1,
        onCreate: (db, _) async {
          await db.execute(
            'CREATE TABLE favorites (key TEXT PRIMARY KEY, source TEXT NOT NULL, film TEXT NOT NULL, updated INTEGER NOT NULL)',
          );
          await db.execute(
            'CREATE TABLE history (key TEXT PRIMARY KEY, source TEXT NOT NULL, film TEXT NOT NULL, line INTEGER NOT NULL, episode INTEGER NOT NULL, position INTEGER NOT NULL, duration INTEGER NOT NULL, updated INTEGER NOT NULL)',
          );
        },
      );
      const old = 'original:http://app2.dsx.ac/ndsx.php/v7/logs';
      final current = originalSource.identity;
      const other = 'maccms:https://example.test';
      const saved = Film(
        id: '1',
        title: 'Existing history',
        year: '2026',
        lines: [
          PlayLine(
            '旧线路',
            [
              Episode('第三集', 'https://old.test/a', {'token': 'old'}),
            ],
            {'parse_api': 'old'},
          ),
        ],
      );
      const rewatched = Film(id: '2', title: 'Watched after the update');
      Future<void> record(String source, Film film, int updated) =>
          db.insert('history', {
            'key': '$source::${film.id}',
            'source': source,
            'film': film.encode(),
            'line': 1,
            'episode': 2,
            'position': updated * 1000,
            'duration': 90000,
            'updated': updated,
          });

      await record(old, saved, 10);
      await record(old, rewatched, 10);
      await record(current, rewatched, 20);
      await record(other, saved, 30);
      await db.insert('favorites', {
        'key': '$old::1',
        'source': old,
        'film': saved.encode(),
        'updated': 10,
      });
      await db.close();

      final store = await LibraryStore.open(databasePath: path);
      addTearDown(store.db.close);
      expect((await store.history(current)).map((entry) => entry.film.id), [
        '2',
        '1',
      ]);
      final resume = await store.lastWatch(current, saved);
      expect(resume?.positionMs, 10000);
      expect(resume?.episode, 2);
      expect((await store.lastWatch(current, rewatched))?.positionMs, 20000);
      expect(await store.isFavorite(current, saved), isTrue);
      expect((await store.lastWatch(other, saved))?.positionMs, 30000);
      expect(await store.history(old), isEmpty);
      final direct = directSource.identity;
      final migrated = (await store.favorites(direct)).single;
      expect(migrated.id, 'vod:existinghistory:2026');
      expect(migrated.lines.single.episodes.single.name, '第三集');
      expect(migrated.encode(), isNot(contains('old')));
      expect((await store.lastWatch(direct, migrated))?.positionMs, 10000);
      expect((await store.lastWatch(direct, rewatched))?.positionMs, 20000);
    },
  );
}
