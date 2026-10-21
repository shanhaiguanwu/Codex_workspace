import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'data/catalog.dart';
import 'data/original_catalog.dart';
import 'data/library_store.dart';
import 'domain/models.dart';

class AppState extends ChangeNotifier {
  final SharedPreferences prefs;
  final LibraryStore library;
  late CatalogProvider provider;
  SourceConfig? source;
  bool dark = true;
  bool autoNext = true;
  int skipIntro = 0, skipOutro = 0;
  AppState(this.prefs, this.library) {
    dark = prefs.getBool('dark') ?? true;
    autoNext = prefs.getBool('autoNext') ?? true;
    skipIntro = prefs.getInt('skipIntro') ?? 0;
    skipOutro = prefs.getInt('skipOutro') ?? 0;
    final saved = prefs.getString('source');
    if (saved != null) {
      try {
        source = SourceConfig.fromJson(jsonDecode(saved));
      } catch (_) {}
    }
    source ??= originalSource;
    provider = createProvider(source!);
  }
  CatalogProvider createProvider(SourceConfig value) => value.kind == 'original'
      ? OriginalProvider(value)
      : MacCmsProvider(value);
  String get sourceId => provider.config.identity;
  Future<void> setSource(SourceConfig value) async {
    source = value;
    provider = createProvider(value);
    await prefs.setString('source', jsonEncode(value.toJson()));
    notifyListeners();
  }

  Future<void> settings({
    bool? darkMode,
    bool? next,
    int? intro,
    int? outro,
  }) async {
    dark = darkMode ?? dark;
    autoNext = next ?? autoNext;
    skipIntro = intro ?? skipIntro;
    skipOutro = outro ?? skipOutro;
    await prefs.setBool('dark', dark);
    await prefs.setBool('autoNext', autoNext);
    await prefs.setInt('skipIntro', skipIntro);
    await prefs.setInt('skipOutro', skipOutro);
    notifyListeners();
  }
}

class AppScope extends InheritedNotifier<AppState> {
  const AppScope({super.key, required AppState state, required super.child})
    : super(notifier: state);
  static AppState of(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<AppScope>()!.notifier!;
}
