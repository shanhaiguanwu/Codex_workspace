import 'package:flutter_test/flutter_test.dart';
import 'package:qingying/platform/playback_health.dart';

void main() {
  late DateTime now;
  late PlaybackHealth health;
  setUp(() {
    now = DateTime(2026, 10, 22);
    health = PlaybackHealth(clock: () => now);
    health.reset(const Duration(seconds: 30));
  });
  tearDown(() => health.dispose());
  test('持续缓冲且无错误日志也能触发换线，暂停和短暂停顿不误判', () {
    const pos = Duration(seconds: 30);
    health.observe(pos, buffering: true);
    now = now.add(const Duration(seconds: 9));
    health.observe(pos, buffering: false);
    now = now.add(const Duration(seconds: 5));
    health.observe(pos, buffering: true);
    expect(health.failure, isNull);
    health.pause(true);
    now = now.add(const Duration(seconds: 20));
    health.observe(pos, buffering: true);
    expect(health.failure, isNull);
    health.pause(false);
    health.observe(pos, buffering: true);
    now = now.add(const Duration(seconds: 12));
    health.observe(pos, buffering: true);
    expect(health.failure, isNotNull);
    health.observe(const Duration(seconds: 31));
    expect(health.failure, isNull);
  });
  test('TCP 告警后仍持续播放，不显示播放失败', () {
    health.report('tcp: ffurl_read returned 0xffffff99');
    for (var i = 1; i <= 8; i++) {
      now = now.add(const Duration(seconds: 1));
      health.observe(Duration(seconds: 30 + i));
      expect(health.failure, isNull);
    }
    expect(health.hasPendingError, false);
  });
  test('真正停滞后显示故障，恢复进度后自动清除', () {
    health.report('connection aborted');
    now = now.add(const Duration(seconds: 6));
    health.observe(const Duration(seconds: 30));
    expect(health.failure, isNotNull);
    health.observe(const Duration(seconds: 31));
    expect(health.failure, isNull);
  });
  test('重复错误不能无限延迟真正故障的提示', () {
    for (var i = 0; i < 8; i++) {
      health.report('tcp read');
      now = now.add(const Duration(seconds: 1));
      health.observe(const Duration(seconds: 30));
    }
    expect(health.failure, isNotNull);
  });
  test('低倍速和高频小步进也属于正常播放', () {
    health.report('tcp read');
    for (var i = 1; i <= 100; i++) {
      now = now.add(const Duration(milliseconds: 100));
      health.observe(Duration(milliseconds: 30000 + i * 50));
    }
    expect(health.failure, isNull);
  });
  test('告警后先播放缓存再停滞，仍能识别真实中断', () {
    health.report('tcp read');
    now = now.add(const Duration(seconds: 2));
    health.observe(const Duration(seconds: 32));
    expect(health.failure, isNull);
    now = now.add(const Duration(seconds: 6));
    health.observe(const Duration(seconds: 32));
    expect(health.failure, isNotNull);
    health.observe(const Duration(seconds: 33));
    expect(health.failure, isNull);
  });
  test('较早的已恢复告警不影响后续播放结束或停留', () {
    health.report('tcp read');
    health.observe(const Duration(seconds: 31));
    now = now.add(const Duration(seconds: 40));
    health.observe(const Duration(seconds: 31));
    expect(health.failure, isNull);
    expect(health.hasRecentError, false);
  });
  test('用户暂停和后台停留不误判为停滞', () {
    health.report('tcp read');
    health.pause(true);
    now = now.add(const Duration(minutes: 1));
    health.observe(const Duration(seconds: 30));
    expect(health.failure, isNull);
    health.pause(false);
    now = now.add(const Duration(minutes: 1));
    health.observe(const Duration(seconds: 30), suspended: true);
    expect(health.failure, isNull);
  });
  test('手动重试与拖动清除旧错误，解析失败仍明确显示', () {
    health.openFailed('无法解析');
    expect(health.failure, '无法解析');
    health.seeking(const Duration(seconds: 80));
    expect(health.failure, isNull);
    health.observe(const Duration(seconds: 81));
    expect(health.failure, isNull);
  });
  test('暂停时拖动进度仍保留用户暂停意图', () {
    health.pause(true);
    health.seeking(const Duration(seconds: 60));
    health.report('seek warning');
    now = now.add(const Duration(seconds: 20));
    health.observe(const Duration(seconds: 60));
    expect(health.failure, isNull);
  });
}
