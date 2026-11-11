import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:media_kit/media_kit.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'app_state.dart';
import 'data/library_store.dart';
import 'platform/native_bridge.dart';
import 'ui/shell.dart';
import 'ui/common.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  if (!NativeBridge.isWindows) {
    SystemChrome.setPreferredOrientations([DeviceOrientation.portraitUp]);
  }
  runApp(const Bootstrap());
}

class Bootstrap extends StatefulWidget {
  const Bootstrap({super.key});
  @override
  State<Bootstrap> createState() => _BootstrapState();
}

class _BootstrapState extends State<Bootstrap> {
  late Future<AppState> future;
  @override
  void initState() {
    super.initState();
    future = load();
  }

  Future<AppState> load() async {
    MediaKit.ensureInitialized();
    final state = AppState(
      await SharedPreferences.getInstance(),
      await LibraryStore.open(),
    );
    if (enableOriginalSource && !NativeBridge.isWindows) {
      await state.restoreSession();
    }
    return state;
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<AppState>(
    future: future,
    builder: (context, s) {
      if (s.hasData) return QingyingApp(state: s.data!);
      return MaterialApp(
        debugShowCheckedModeBanner: false,
        theme: ThemeData.dark(useMaterial3: true),
        home: Scaffold(
          body: s.hasError
              ? EmptyView(
                  title: '启动未完成',
                  description: readableError(s.error!),
                  action: FilledButton(
                    onPressed: () => setState(() => future = load()),
                    child: const Text('重试'),
                  ),
                )
              : const Center(child: CircularProgressIndicator()),
        ),
      );
    },
  );
}

class QingyingApp extends StatelessWidget {
  final AppState state;
  const QingyingApp({super.key, required this.state});
  ThemeData theme(Brightness brightness) {
    final colors = ColorScheme.fromSeed(
      seedColor: accent,
      brightness: brightness,
    );
    return ThemeData(
      useMaterial3: true,
      brightness: brightness,
      colorScheme: colors.copyWith(
        primary: brightness == Brightness.dark
            ? accent
            : const Color(0xFF176B51),
      ),
      scaffoldBackgroundColor: brightness == Brightness.dark
          ? const Color(0xFF101615)
          : const Color(0xFFF7F9F6),
      appBarTheme: const AppBarTheme(
        centerTitle: false,
        scrolledUnderElevation: 0,
      ),
      navigationBarTheme: NavigationBarThemeData(
        height: 72,
        indicatorColor: accent.withValues(alpha: 0.18),
      ),
      inputDecorationTheme: InputDecorationTheme(
        border: OutlineInputBorder(borderRadius: BorderRadius.circular(14)),
      ),
      snackBarTheme: const SnackBarThemeData(
        behavior: SnackBarBehavior.floating,
      ),
    );
  }

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
    animation: state,
    builder: (context, _) => AppScope(
      state: state,
      child: MaterialApp(
        debugShowCheckedModeBanner: false,
        title: '清影',
        theme: theme(Brightness.light),
        darkTheme: theme(Brightness.dark),
        themeMode: state.dark ? ThemeMode.dark : ThemeMode.light,
        home: const HomeShell(),
      ),
    ),
  );
}
