import 'package:flutter/services.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/scheduler.dart';

import 'dart:io';

import 'desktop_downloads.dart';

class NativeBridge {
  static bool get isWindows => Platform.isWindows;
  static const channel = MethodChannel('app.qingying/platform');
  static final pictureInPicture = ValueNotifier<bool>(false);
  static bool _listening = false;
  static void listenToPictureInPicture() {
    if (_listening) return;
    _listening = true;
    channel.setMethodCallHandler((call) async {
      if (call.method == 'pipChanged') {
        pictureInPicture.value = call.arguments == true;
      }
    });
  }

  static Future<T?> invoke<T>(
    String method, [
    Map<String, dynamic>? args,
  ]) async {
    if (Platform.isWindows && method.startsWith('download')) {
      return await DesktopDownloads.instance.invoke(method, args ?? {}) as T?;
    }
    return channel.invokeMethod<T>(method, args);
  }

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

  static Future<String?> pickVideo() => invoke<String>('pickVideo');
  static Future<List<Map<String, dynamic>>> tasks() async =>
      (await invoke<List>('downloadList') ?? [])
          .map((e) => Map<String, dynamic>.from(e))
          .toList();
  static Future<void> download(
    String title,
    String url,
    Map<String, String> headers, {
    String? playlist,
  }) => invoke<void>('downloadEnqueue', {
    'title': title,
    'url': url,
    'headers': headers,
    'playlist': ?playlist,
  });
  static Future<void> taskAction(String action, String id) =>
      invoke<void>('downloadAction', {'action': action, 'id': id});
}
