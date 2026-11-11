import 'package:file_selector/file_selector.dart';
import 'package:flutter/services.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/scheduler.dart';

class NativeBridge {
  static const channel = MethodChannel('app.qingying/platform');
  static bool get isWindows => defaultTargetPlatform == TargetPlatform.windows;
  static final pictureInPicture = ValueNotifier<bool>(false);
  static bool _listening = false;
  static void listenToPictureInPicture() {
    if (_listening || isWindows) return;
    _listening = true;
    channel.setMethodCallHandler((call) async {
      if (call.method == 'pipChanged') {
        pictureInPicture.value = call.arguments == true;
      }
    });
  }

  static Future<T?> invoke<T>(String method, [Map<String, dynamic>? args]) =>
      channel.invokeMethod<T>(method, args);
  static Future<String?> readSession() => invoke<String>('sessionRead');
  static Future<void> saveSession(String value) =>
      invoke<void>('sessionSave', {'value': value});
  static Future<void> clearSession() => invoke<void>('sessionClear');
  static Future<void> pip() async {
    listenToPictureInPicture();
    pictureInPicture.value = true;
    try {
      await SchedulerBinding.instance.endOfFrame;
      await invoke<void>('pip');
    } catch (_) {
      pictureInPicture.value = false;
      rethrow;
    }
  }

  static Future<String?> pickVideo() async {
    if (!isWindows) return invoke<String>('pickVideo');
    final file = await openFile(
      acceptedTypeGroups: const [
        XTypeGroup(
          label: '视频文件',
          extensions: ['mp4', 'mkv', 'mov', 'avi', 'webm', 'm4v', 'wmv', 'ts'],
        ),
      ],
    );
    return file == null ? null : Uri.file(file.path, windows: true).toString();
  }

  static Future<List<Map<String, dynamic>>> tasks() async =>
      (await invoke<List>('downloadList') ?? [])
          .map((e) => Map<String, dynamic>.from(e))
          .toList();
  static Future<void> download(
    String title,
    String url,
    Map<String, String> headers,
  ) => invoke<void>('downloadEnqueue', {
    'title': title,
    'url': url,
    'headers': headers,
  });
  static Future<void> taskAction(String action, String id) =>
      invoke<void>('downloadAction', {'action': action, 'id': id});
}
