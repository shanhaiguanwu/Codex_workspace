import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:qingying/data/original_catalog.dart';
import 'package:qingying/data/social_api.dart';
import 'package:qingying/domain/models.dart';
import 'package:qingying/domain/social.dart';
import 'package:qingying/ui/danmaku_overlay.dart';

import 'original_catalog_test.dart' show FixtureAdapter, plainRequest;

void main() {
  test('账号密码按原客户端规则摘要，登录失败不生成凭证', () async {
    final dio = Dio()
      ..httpClientAdapter = FixtureAdapter((o) async {
        final p = plainRequest(o);
        expect(p['method'], 'login');
        expect(p['data']['account'], 'fixture-user');
        expect(p['data']['password'], 'e10adc3949ba59abbe56e057f20f883e');
        expect(p['data']['password'], isNot('123456'));
        return {'code': 0, 'msg': '密码错误'};
      });
    expect(
      () =>
          SocialApi(OriginalProvider(originalSource, dio))
              .login('fixture-user', '123456'),
      throwsFormatException,
    );
  });
  test('注册成功未返回会话时再登录，收到有效凭证后才成功', () async {
    final methods = <String>[];
    final dio = Dio()
      ..httpClientAdapter = FixtureAdapter((o) async {
        final p = plainRequest(o);
        methods.add(p['method']);
        return p['method'] == 'reg_username'
            ? {
                'code': 1,
                'data': {'user_id': 7},
              }
            : {
                'code': 1,
                'data': {'token': 'fixture-token', 'user_id': 7},
              };
      });
    final result = await SocialApi(OriginalProvider(originalSource, dio))
        .login('fixture-user', '123456', register: true);
    expect(methods, ['reg_username', 'login']);
    expect(result['token'], 'fixture-token');
  });
  test('会话令牌每次发送时读取，退出后停止发送', () async {
    var token = 'fixture-session';
    final tokens = <String>[];
    final dio = Dio()
      ..httpClientAdapter = FixtureAdapter((o) async {
        tokens.add(plainRequest(o)['data']['token']);
        return {'code': 1, 'data': []};
      });
    final api = SocialApi(OriginalProvider(originalSource, dio, () => token));
    await api.comments('7');
    token = '';
    await api.comments('7');
    expect(tokens, ['fixture-session', '']);
  });
  test('回复按父评论分页且不混入主评论列表', () async {
    final dio = Dio()
      ..httpClientAdapter = FixtureAdapter((o) async {
        final p = plainRequest(o);
        expect(p['method'], 'reply_list');
        expect(p['data'], containsPair('pid', 33));
        expect(p['data'], containsPair('pg', 2));
        return {
          'code': 1,
          'data': [
            {
              'id': 34,
              'user_id': 7,
              'user_name': '影友',
              'comment_content': '回复内容',
            },
          ],
          'total': 21,
          'limit': 20,
        };
      });
    final result = await SocialApi(OriginalProvider(originalSource, dio))
        .comments('7', parent: '33', page: 2);
    expect(result.items.single.content, '回复内容');
    expect(result.hasMore, false);
  });
  test('弹幕分组使用冒号连接与摘要中段，不能跨集复用', () {
    expect(
      SocialApi.groupKey('1147932', 0),
      isNot(SocialApi.groupKey('1147932', 1)),
    );
    expect(SocialApi.groupKey('1147932', 0), 'a7c923175ba7da913ba7');
  });
  test('云历史保留毫秒单位和原线路标识，排除本地文件', () {
    const film = Film(
      id: '7',
      title: '影片',
      typeId: '2',
      lines: [
        PlayLine('高清', [Episode('第1集', 'token')], {'code': 'lineA'}),
      ],
    );
    final rows = SocialApi.historyPayload([
      const WatchEntry(film, 0, 0, 12345, 60000, 1790000000000),
      const WatchEntry(Film(id: 'local:video', title: '私有文件'), 0, 0, 1, 2, 3),
    ]);
    expect(rows.length, 1);
    expect(rows.single['watch_time'], 12345);
    expect(rows.single['total_time'], 60000);
    expect(rows.single['last_play_time'], 1790000000000);
    expect(rows.single['player_code'], 'lineA');
  });
  test('云历史续播按线路代码映射，旧线路或越界集数可回退', () {
    const film = Film(
      id: '7',
      title: '影片',
      lines: [
        PlayLine('线路B', [Episode('第1集', 'b')], {'code': 'B'}),
        PlayLine('线路A', [Episode('第1集', 'a')], {'code': 'A'}),
      ],
    );
    final watch = SocialApi.cloudWatch(film, {
      'player_code': 'A',
      'video_section_index': 9,
      'watch_time': 12000,
      'total_time': 30000,
      'last_play_time': 1790000000000,
    });
    expect(watch!.line, 1);
    expect(watch.episode, 0);
    expect(watch.positionMs, 12000);
  });
  test('弹幕兼容原 RGB 格式，并以秒字符串发送准确时间', () async {
    expect(
      DanmakuItem.fromJson({
        'color': 'rgb(12,34,56)',
        'v_time': '1.005',
        'content': '测试',
      }).color,
      0xff0c2238,
    );
    final dio = Dio()
      ..httpClientAdapter = FixtureAdapter((o) async {
        final d = plainRequest(o)['data'];
        expect(d['v_time'], '1.005');
        expect(d['color'], 'rgb(12,34,56)');
        return {'code': 1};
      });
    await SocialApi(OriginalProvider(originalSource, dio))
        .sendDanmaku('7', 0, 1.005, '测试', 0x0c2238);
  });
  testWidgets('弹幕随播放时间出现、暂停保留、跳转后清除且不阻挡控制', (tester) async {
    final time = StreamController<Duration>(sync: true);
    var tapped = false;
    await tester.pumpWidget(
      MaterialApp(
        home: SizedBox(
          width: 400,
          height: 240,
          child: Stack(
            children: [
              GestureDetector(
                onTap: () => tapped = true,
                child: Container(color: Colors.black),
              ),
              DanmakuOverlay(
                items: const [DanmakuItem('1', '测试弹幕', 2, 0xffffffff)],
                position: time.stream,
              ),
            ],
          ),
        ),
      ),
    );
    expect(find.text('测试弹幕'), findsNothing);
    time.add(const Duration(seconds: 3));
    await tester.pump();
    expect(find.text('测试弹幕'), findsOneWidget);
    await tester.tapAt(const Offset(30, 30));
    expect(tapped, true);
    time.add(const Duration(seconds: 20));
    await tester.pump();
    expect(find.text('测试弹幕'), findsNothing);
    await tester.pumpWidget(const SizedBox());
    await tester.runAsync(() async {
      await time.close();
    });
  });
}
