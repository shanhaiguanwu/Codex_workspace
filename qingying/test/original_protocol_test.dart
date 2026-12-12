import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:qingying/data/original_protocol.dart';

void main() {
  final f = jsonDecode(
    File('test/fixtures/original_wire.json').readAsStringSync(),
  );
  test('4.0.0 和 4.5.1 共用 V7 编解码，分别匹配历史请求及三组响应', () {
    final old = jsonDecode(
      File('test/fixtures/original_wire_4000.json').readAsStringSync(),
    );
    final legacy = OriginalProtocol('1786613938967', 'com.qdsj.zxt.hzjc');
    expect(
      legacy.encodeRequest(
        f['method'],
        Map<String, dynamic>.from(f['data']),
        csrf: f['csrf'],
        iv: List<int>.from(f['iv']),
      ),
      old['request'],
    );
    expect(old['request'], isNot(f['request']));
    for (final body in old['wrapped']) {
      expect(legacy.decodeResponse(body), f['response']);
      expect(
        () => OriginalProtocol.decode(body),
        throwsA(anyOf(isA<ArgumentError>(), isA<FormatException>())),
      );
    }
  });
  test('请求加密与独立 Node 实现的固定向量一致', () {
    expect(
      OriginalProtocol.encode(
        f['method'],
        Map<String, dynamic>.from(f['data']),
        csrf: f['csrf'],
        iv: List<int>.from(f['iv']),
      ),
      f['request'],
    );
  });
  test('随机 IV 不复用', () {
    expect(
      OriginalProtocol.encode('nav', {}),
      isNot(OriginalProtocol.encode('nav', {})),
    );
  });
  for (var i = 0; i < 3; i++) {
    test('解密独立实现的响应前缀长度变体 $i', () {
      expect(OriginalProtocol.decode(f['wrapped'][i]), f['response']);
    });
  }
  test('明文错误响应可识别', () {
    expect(OriginalProtocol.decode('{"code":666,"msg":"校验失败"}')['code'], 666);
  });
  test('畸形响应在解密前拒绝', () {
    for (final body in [
      '',
      'oops',
      'eGRkYXBwc2VjcmV0a2V5MQ==',
      'bm9wZQ==eGRkYXBwc2VjcmV0a2V5OA==',
    ]) {
      expect(() => OriginalProtocol.decode(body), throwsFormatException);
    }
  });
  test('解析器兼容 JSON 且拒绝非对象', () {
    expect(
      OriginalProtocol.decodeParser(
        '{"code":200,"url":"https://example.test/video.m3u8"}',
      )['code'],
      200,
    );
    expect(() => OriginalProtocol.decodeParser('[]'), throwsFormatException);
  });
}
