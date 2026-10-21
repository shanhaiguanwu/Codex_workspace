import 'package:media_kit_video/media_kit_video.dart';

import 'native_bridge.dart';

class VideoOutput {
  static Future<VideoControllerConfiguration> configuration() async {
    var emulator = false;
    try {
      emulator = await NativeBridge.invoke<bool>('isEmulator') ?? false;
    } catch (_) {
      // Other platforms keep the player's default output.
    }
    // Recent Android emulator images reject mpv's EGL context attributes.
    // MediaCodec can render to the same Surface without that GL context.
    return emulator
        ? const VideoControllerConfiguration(
            vo: 'mediacodec_embed',
            hwdec: 'mediacodec',
          )
        : const VideoControllerConfiguration();
  }
}
