import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:qingying/app_state.dart';
import 'package:qingying/data/catalog.dart';
import 'package:qingying/data/library_store.dart';
import 'package:qingying/domain/models.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:sqflite/sqflite.dart';

class _UnusedDatabase implements Database {
  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test(
    'public build starts empty and accepts a user-supplied MacCMS source',
    () async {
      expect(enableOriginalSource, isFalse);
      SharedPreferences.setMockInitialValues({
        'source': jsonEncode(
          const SourceConfig(
            name: 'Previous original source',
            endpoint: 'http://127.0.0.1/old',
            kind: 'original',
          ).toJson(),
        ),
      });
      final prefs = await SharedPreferences.getInstance();
      final app = AppState(prefs, LibraryStore(_UnusedDatabase()));
      addTearDown(app.dispose);
      expect(app.source, isNull);
      expect(app.provider, isA<EmptyProvider>());
      expect(app.social, isNull);

      const custom = SourceConfig(
        name: 'Test MacCMS',
        endpoint: 'https://example.invalid/api.php/provide/vod/',
      );
      await app.setSource(custom);
      expect(app.provider, isA<MacCmsProvider>());
      expect(app.source?.endpoint, custom.endpoint);
    },
    skip: enableOriginalSource,
  );
}
