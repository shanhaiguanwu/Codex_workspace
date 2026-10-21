// Manual emulator acceptance entry point. Never used by the production build.
import 'package:flutter/material.dart';
import 'package:media_kit/media_kit.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:qingying/app_state.dart';
import 'package:qingying/data/library_store.dart';
import 'package:qingying/domain/models.dart';
import 'package:qingying/ui/movie_page.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  MediaKit.ensureInitialized();
  final state = AppState(
    await SharedPreferences.getInstance(),
    await LibraryStore.open(),
  );
  state.autoNext = false;
  runApp(
    MaterialApp(
      debugShowCheckedModeBanner: false,
      home: MoviePage(
        app: state,
        local: true,
        initial: const Film(
          id: 'manual-pip',
          title: '小窗实际画面验收',
          lines: [
            PlayLine('本地媒体', [Episode('正片', 'http://10.0.2.2:18765/bee.mp4')]),
          ],
        ),
      ),
    ),
  );
}
