import 'package:flutter/services.dart';

class NativeBridge {
  static const channel = MethodChannel('app.qingying/platform');
  static Future<T?> invoke<T>(String method, [Map<String, dynamic>? args]) =>
      channel.invokeMethod<T>(method, args);
  static Future<String?> readSession() => invoke<String>('sessionRead');
  static Future<void> saveSession(String value) =>
      invoke<void>('sessionSave', {'value': value});
  static Future<void> clearSession() => invoke<void>('sessionClear');
  static Future<void> pip() => invoke<void>('pip');
  static Future<String?> pickVideo() => invoke<String>('pickVideo');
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
