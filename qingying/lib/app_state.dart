import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'data/catalog.dart';
import 'data/original_catalog.dart';
import 'data/library_store.dart';
import 'domain/models.dart';
import 'domain/social.dart';
import 'data/social_api.dart';
import 'platform/native_bridge.dart';

const enableOriginalSource = !bool.fromEnvironment('PUBLIC_BUILD');

class AppState extends ChangeNotifier {
  final SharedPreferences prefs;
  final LibraryStore library;
  late CatalogProvider provider;
  SourceConfig? source;
  bool dark = true;
  bool autoNext = true;
  bool danmakuEnabled = false;
  AccountSession? session;
  bool get hasAccount => session != null && session!.sourceId == sourceId;
  SocialApi? get social => enableOriginalSource && provider is OriginalProvider
      ? SocialApi(provider as OriginalProvider)
      : null;
  int skipIntro = 0, skipOutro = 0;
  AppState(this.prefs, this.library) {
    dark = prefs.getBool('dark') ?? true;
    autoNext = prefs.getBool('autoNext') ?? true;
    danmakuEnabled = prefs.getBool('danmaku') ?? false;
    skipIntro = prefs.getInt('skipIntro') ?? 0;
    skipOutro = prefs.getInt('skipOutro') ?? 0;
    final saved = prefs.getString('source');
    if (saved != null) {
      try {
        source = SourceConfig.fromJson(jsonDecode(saved));
      } catch (_) {}
    }
    if (enableOriginalSource) {
      source ??= originalSource;
    } else if (source?.kind == 'original') {
      source = null;
    }
    final configured = source;
    provider = configured == null
        ? EmptyProvider()
        : createProvider(configured);
  }
  CatalogProvider createProvider(SourceConfig value) =>
      enableOriginalSource && value.kind == 'original'
      ? OriginalProvider(
          value,
          null,
          () => session?.sourceId == value.identity ? session!.token : '',
        )
      : MacCmsProvider(value);
  String get sourceId => provider.config.identity;
  bool allowsFilm(Film film) =>
      film.genre != '直播' &&
      !film.lines.any((line) => line.metadata['code'] == 'dsxzb') &&
      (!enableOriginalSource ||
          provider is! OriginalProvider ||
          film.typeId != '58');
  Future<void> setSource(SourceConfig value) async {
    source = value;
    provider = createProvider(value);
    await prefs.setString('source', jsonEncode(value.toJson()));
    notifyListeners();
  }

  Future<void> restoreSession() async {
    final saved = await NativeBridge.readSession();
    if (saved != null) {
      try {
        session = AccountSession.fromJson(jsonDecode(saved));
      } catch (_) {
        await NativeBridge.clearSession();
      }
    }
  }

  Future<void> signIn(
    String account,
    String password, {
    bool register = false,
  }) async {
    final api = social;
    if (api == null) throw const FormatException('当前片源不支持账号');
    final identity = sourceId;
    final profile = await api.login(account, password, register: register);
    if (identity != sourceId) throw const FormatException('片源已切换，请重新登录');
    final value = AccountSession(
      identity,
      profile['token'].toString(),
      profile,
    );
    await NativeBridge.saveSession(value.encode());
    session = value;
    notifyListeners();
  }

  Future<void> refreshProfile() async {
    if (!hasAccount) throw const FormatException('请先登录');
    final current = session!;
    final profile = await social!.profile();
    if (!identical(current, session) || current.sourceId != sourceId) return;
    final value = AccountSession(current.sourceId, current.token, profile);
    await NativeBridge.saveSession(value.encode());
    session = value;
    notifyListeners();
  }

  Future<void> signOut() async {
    await NativeBridge.clearSession();
    session = null;
    notifyListeners();
  }

  Future<void> settings({
    bool? darkMode,
    bool? next,
    bool? danmaku,
    int? intro,
    int? outro,
  }) async {
    dark = darkMode ?? dark;
    autoNext = next ?? autoNext;
    danmakuEnabled = danmaku ?? danmakuEnabled;
    skipIntro = intro ?? skipIntro;
    skipOutro = outro ?? skipOutro;
    await prefs.setBool('dark', dark);
    await prefs.setBool('autoNext', autoNext);
    await prefs.setBool('danmaku', danmakuEnabled);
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
