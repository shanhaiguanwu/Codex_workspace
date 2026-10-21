import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:qingying/platform/native_bridge.dart';
import 'package:qingying/platform/video_output.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  test('真机保留默认视频输出，不套用模拟器兼容参数', () async {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(NativeBridge.channel, (_) async => false);
    final config = await VideoOutput.configuration();
    expect(config.vo, isNull);
    expect(config.hwdec, isNull);
  });
  test('模拟器绕过无法创建的 EGL 上下文', () async {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(NativeBridge.channel, (_) async => true);
    final config = await VideoOutput.configuration();
    expect(config.vo, 'mediacodec_embed');
    expect(config.hwdec, 'mediacodec');
  });
  tearDown(() {
    NativeBridge.pictureInPicture.value = false;
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(NativeBridge.channel, null);
  });
  testWidgets('系统拒绝画中画时恢复普通布局，错误交由页面显示', (tester) async {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(NativeBridge.channel, (call) async {
          throw PlatformException(code: 'unavailable', message: '系统未允许进入画中画');
        });
    final result = expectLater(
      NativeBridge.pip(),
      throwsA(isA<PlatformException>()),
    );
    expect(NativeBridge.pictureInPicture.value, true);
    await tester.pump();
    await result;
    expect(NativeBridge.pictureInPicture.value, false);
  });
  testWidgets('系统画中画进入与退出事件同步布局状态', (tester) async {
    NativeBridge.listenToPictureInPicture();
    for (final active in [true, false]) {
      await TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .handlePlatformMessage(
            NativeBridge.channel.name,
            const StandardMethodCodec().encodeMethodCall(
              MethodCall('pipChanged', active),
            ),
            (_) {},
          );
      expect(NativeBridge.pictureInPicture.value, active);
    }
  });
}
