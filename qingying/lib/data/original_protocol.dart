import 'dart:convert';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';
import 'package:pointycastle/asymmetric/api.dart' show RSAPrivateKey;
import 'package:encrypt/encrypt.dart' as crypt;

/// Wire format recovered from the supplied Android client. No login token is embedded.
class OriginalProtocol {
  static const buildTime = '1796658348939';
  static const packageId = 'com.ld.mcy.dk1';
  static const magic = 'eGRkYXBwc2VjcmV0a2V5';
  static final bundled = OriginalProtocol(buildTime, packageId);
  final crypt.Encrypter _aes;
  OriginalProtocol(String time, String package)
    : _aes = crypt.Encrypter(
        crypt.AES(
          crypt.Key(
            Uint8List.fromList(
              md5.convert(utf8.encode('$time^~!@#[-$package')).bytes,
            ),
          ),
          mode: crypt.AESMode.cbc,
        ),
      );

  static String encode(
    String method,
    Map<String, dynamic> data, {
    int? csrf,
    List<int>? iv,
  }) => bundled.encodeRequest(method, data, csrf: csrf, iv: iv);

  String encodeRequest(
    String method,
    Map<String, dynamic> data, {
    int? csrf,
    List<int>? iv,
  }) {
    final vector = iv == null
        ? crypt.IV.fromSecureRandom(16)
        : crypt.IV(Uint8List.fromList(iv));
    if (vector.bytes.length != 16) throw const FormatException('Invalid IV');
    final plain = jsonEncode({
      'method': method,
      'data': data,
      'csrf': csrf ?? DateTime.now().millisecondsSinceEpoch,
    });
    final cipher = _aes.encrypt(plain, iv: vector);
    return base64Url
        .encode([...vector.bytes, ...cipher.bytes])
        .replaceAll('=', '');
  }

  static Map<String, dynamic> decode(String body) =>
      bundled.decodeResponse(body);

  Map<String, dynamic> decodeResponse(String body) {
    body = body.trim();
    dynamic value;
    if (body.startsWith('{')) {
      value = jsonDecode(body);
    } else {
      final at = body.indexOf(magic);
      if (at < 0) throw const FormatException('片源响应格式不正确');
      final length = int.tryParse(
        utf8.decode(
          base64.decode(base64.normalize(body.substring(at + magic.length))),
        ),
      );
      if (length == null || length <= 0 || length > at) {
        throw const FormatException('片源响应头长度不正确');
      }
      final text = utf8.decode(
        base64.decode(base64.normalize(body.substring(0, length))),
      );
      if (!RegExp(r'^(?:0x[0-9]+)+$').hasMatch(text)) {
        throw const FormatException('片源响应头不正确');
      }
      final numbers = RegExp(r'0x([0-9]+?)(?=0x|$)')
          .allMatches(text)
          .map((m) => int.parse(m[1]!))
          .toList()
          .reversed
          .toList();
      final prefix = List<int>.generate(
        numbers.length,
        (i) =>
            (numbers[i] -
                (i % 2 == 0
                    ? 11
                    : i % 3 == 0
                    ? 4
                    : i % 5 == 0
                    ? 2
                    : 3)) &
            255,
      );
      final raw = Uint8List.fromList([
        ...prefix,
        ...base64.decode(base64.normalize(body.substring(length, at))),
      ]);
      if (raw.length < 32 || raw.length % 16 != 0) {
        throw const FormatException('片源响应密文长度不正确');
      }
      value = jsonDecode(
        _aes.decrypt(
          crypt.Encrypted(Uint8List.sublistView(raw, 16)),
          iv: crypt.IV(Uint8List.sublistView(raw, 0, 16)),
        ),
      );
    }
    if (value is! Map) throw const FormatException('片源未返回对象');
    return Map<String, dynamic>.from(value);
  }

  static Map<String, dynamic> decodeParser(String body) {
    body = body.trim();
    if (!body.startsWith('{')) {
      const encodedKey = String.fromEnvironment('ORIGINAL_RSA_KEY_B64');
      final pem = encodedKey.isEmpty
          ? ''
          : utf8.decode(base64.decode(encodedKey));
      if (pem.isEmpty) throw const FormatException('此构建尚未配置播放解析参数');
      final key = crypt.RSAKeyParser().parse(pem) as RSAPrivateKey;
      final rsa = crypt.RSA(privateKey: key);
      final raw = base64.decode(base64.normalize(body));
      final size = (key.modulus!.bitLength + 7) ~/ 8;
      if (raw.isEmpty || raw.length % size != 0) {
        throw const FormatException('播放解析密文格式不正确');
      }
      final plain = BytesBuilder(copy: false);
      try {
        for (var i = 0; i < raw.length; i += size) {
          plain.add(
            rsa.decrypt(
              crypt.Encrypted(Uint8List.sublistView(raw, i, i + size)),
            ),
          );
        }
      } catch (_) {
        throw const FormatException('播放解析解密失败');
      }
      body = utf8.decode(plain.takeBytes());
    }
    final value = jsonDecode(body);
    if (value is! Map) throw const FormatException('播放解析未返回对象');
    return Map<String, dynamic>.from(value);
  }
}
