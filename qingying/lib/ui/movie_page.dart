import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:media_kit/media_kit.dart';
import 'package:media_kit_video/media_kit_video.dart';

import '../app_state.dart';
import '../domain/models.dart';
import '../platform/native_bridge.dart';
import '../platform/dlna.dart';
import 'common.dart';

class MoviePage extends StatefulWidget {
  final AppState app;
  final Film initial;
  final bool local;
  const MoviePage({
    super.key,
    required this.app,
    required this.initial,
    this.local = false,
  });
  @override
  State<MoviePage> createState() => _MoviePageState();
}

class _MoviePageState extends State<MoviePage> {
  late Film film;
  late final Player player;
  late final VideoController video;
  final subscriptions = <StreamSubscription>[];
  Timer? saveTimer, sleepTimer;
  Episode? currentMedia;
  double brightness = 0.5;
  bool loading = true,
      favorite = false,
      reversed = false,
      changing = false,
      fullscreen = false;
  String? error, playError;
  int line = 0, episode = 0;
  String? openedUrl;
  double rate = 1;
  @override
  void initState() {
    super.initState();
    film = widget.initial;
    player = Player(configuration: const PlayerConfiguration(title: '清影'));
    video = VideoController(player);
    subscriptions.add(
      player.stream.error.listen((value) {
        if (mounted) setState(() => playError = value);
      }),
    );
    subscriptions.add(
      player.stream.completed.listen((completed) {
        if (completed && widget.app.autoNext && !changing) _next();
      }),
    );
    subscriptions.add(
      player.stream.position.listen((position) {
        final duration = player.state.duration;
        final skip = widget.app.skipOutro;
        if (skip > 0 &&
            duration.inSeconds > skip + 30 &&
            position.inSeconds >= duration.inSeconds - skip &&
            widget.app.autoNext &&
            !changing) {
          _next();
        }
      }),
    );
    saveTimer = Timer.periodic(const Duration(seconds: 10), (_) => _save());
    _load();
  }

  Future<void> _load() async {
    setState(() {
      loading = true;
      error = null;
    });
    try {
      final detailed = widget.local
          ? film
          : await widget.app.provider.detail(film);
      final watch = await widget.app.library.lastWatch(
        widget.app.sourceId,
        detailed,
      );
      final fav = await widget.app.library.isFavorite(
        widget.app.sourceId,
        detailed,
      );
      if (!mounted) return;
      setState(() {
        film = detailed;
        favorite = fav;
        loading = false;
      });
      if (film.playable) {
        var l = watch?.line ?? 0;
        var e = watch?.episode ?? 0;
        if (l >= film.lines.length) l = 0;
        if (e >= film.lines[l].episodes.length) e = 0;
        await _open(l, e, resume: watch?.positionMs ?? 0);
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          loading = false;
          error = readableError(e);
        });
      }
    }
  }

  Future<void> _save() async {
    if (openedUrl == null) return;
    try {
      await widget.app.library.remember(
        widget.app.sourceId,
        film,
        line,
        episode,
        player.state.position.inMilliseconds,
        player.state.duration.inMilliseconds,
      );
    } catch (_) {}
  }

  Future<void> _open(int l, int e, {int resume = 0}) async {
    if (changing) return;
    changing = true;
    await _save();
    if (!mounted) {
      changing = false;
      return;
    }
    setState(() {
      line = l;
      episode = e;
      playError = null;
      currentMedia = null;
      openedUrl = null;
    });
    final ep = film.lines[l].episodes[e];
    try {
      final media = widget.local
          ? ep
          : await widget.app.provider.resolveEpisode(film, film.lines[l], ep);
      if (!mounted) return;
      currentMedia = media;
      openedUrl = media.url;
      await player.open(Media(media.url, httpHeaders: media.headers));
      final start = resume > 0 ? resume : widget.app.skipIntro * 1000;
      if (start > 0) {
        await player.seek(Duration(milliseconds: start));
      }
      await player.setRate(rate);
    } catch (err) {
      if (mounted) setState(() => playError = readableError(err));
    } finally {
      changing = false;
    }
  }

  Future<void> _next() async {
    if (!film.playable) return;
    if (episode + 1 < film.lines[line].episodes.length) {
      await _open(line, episode + 1);
    }
  }

  @override
  void dispose() {
    saveTimer?.cancel();
    sleepTimer?.cancel();
    _save();
    for (final s in subscriptions) {
      s.cancel();
    }
    player.dispose();
    SystemChrome.setPreferredOrientations([DeviceOrientation.portraitUp]);
    SystemChrome.setEnabledSystemUIMode(SystemUiMode.edgeToEdge);
    super.dispose();
  }

  Future<void> _full() async {
    setState(() => fullscreen = true);
    await SystemChrome.setPreferredOrientations([
      DeviceOrientation.landscapeLeft,
      DeviceOrientation.landscapeRight,
    ]);
    await SystemChrome.setEnabledSystemUIMode(SystemUiMode.immersiveSticky);
    if (!mounted) return;
    await Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (context) => Scaffold(
          backgroundColor: Colors.black,
          body: SafeArea(
            child: Stack(
              children: [
                Positioned.fill(child: Video(controller: video)),
                Positioned(
                  top: 8,
                  left: 8,
                  child: IconButton(
                    onPressed: () => Navigator.pop(context),
                    icon: const Icon(Icons.close, color: Colors.white),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
    await SystemChrome.setPreferredOrientations([DeviceOrientation.portraitUp]);
    await SystemChrome.setEnabledSystemUIMode(SystemUiMode.edgeToEdge);
    if (mounted) setState(() => fullscreen = false);
  }

  Future<void> _cast() async {
    if (openedUrl == null) return;
    if (!openedUrl!.startsWith('http')) {
      message(context, '当前为本地文件，请使用电视支持的共享方式播放');
      return;
    }
    final dlna = DlnaClient();
    if (!mounted) return;
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (context) =>
          _CastSheet(client: dlna, url: openedUrl!, title: film.title),
    );
    dlna.dispose();
  }

  Future<void> _download() async {
    if (!film.playable) return;
    try {
      final original = film.lines[line].episodes[episode];
      final ep = widget.local
          ? original
          : await widget.app.provider.resolveEpisode(
              film,
              film.lines[line],
              original,
            );
      await NativeBridge.download(
        '${film.title} · ${ep.name}',
        ep.url,
        ep.headers,
      );
      if (mounted) message(context, '已加入缓存，在“缓存”页面查看进度');
    } catch (e) {
      if (mounted) message(context, readableError(e));
    }
  }

  Future<void> _sleep() async {
    final minutes = await showModalBottomSheet<int>(
      context: context,
      builder: (context) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const ListTile(title: Text('定时停止播放')),
            ...[0, 15, 30, 45, 60, 90].map(
              (n) => ListTile(
                title: Text(n == 0 ? '关闭定时' : '$n 分钟后停止'),
                onTap: () => Navigator.pop(context, n),
              ),
            ),
          ],
        ),
      ),
    );
    if (minutes == null) return;
    sleepTimer?.cancel();
    if (minutes > 0) {
      sleepTimer = Timer(Duration(minutes: minutes), () => player.pause());
    }
    if (mounted) {
      message(context, minutes == 0 ? '已关闭定时' : '将在 $minutes 分钟后停止播放');
    }
  }

  Future<void> _brightness() async {
    await showModalBottomSheet<void>(
      context: context,
      builder: (context) => StatefulBuilder(
        builder: (context, setLocal) => SafeArea(
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Text('屏幕亮度'),
                Slider(
                  value: brightness,
                  min: 0.05,
                  max: 1,
                  onChanged: (v) {
                    setLocal(() => brightness = v);
                    NativeBridge.invoke<void>('brightness', {'value': v});
                  },
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final canPlay = film.playable;
    final eps = canPlay ? film.lines[line].episodes : <Episode>[];
    final indices = List.generate(eps.length, (i) => i);
    if (reversed) indices.setAll(0, indices.reversed.toList());
    return Scaffold(
      appBar: AppBar(
        title: Text(film.title, maxLines: 1, overflow: TextOverflow.ellipsis),
        actions: [
          PopupMenuButton<String>(
            tooltip: '播放设置',
            onSelected: (v) {
              if (v == 'sleep') {
                _sleep();
              } else {
                _brightness();
              }
            },
            itemBuilder: (_) => const [
              PopupMenuItem(value: 'sleep', child: Text('定时停止')),
              PopupMenuItem(value: 'brightness', child: Text('屏幕亮度')),
            ],
          ),
          IconButton(
            tooltip: '收藏',
            onPressed: () async {
              await widget.app.library.toggleFavorite(
                widget.app.sourceId,
                film,
              );
              if (mounted) setState(() => favorite = !favorite);
            },
            icon: Icon(
              favorite ? Icons.favorite : Icons.favorite_border,
              color: favorite ? accent : null,
            ),
          ),
        ],
      ),
      body: loading
          ? const Center(child: CircularProgressIndicator())
          : error != null
          ? EmptyView(
              title: '暂时无法加载',
              description: error!,
              action: FilledButton(
                onPressed: () {
                  setState(() {
                    loading = true;
                    error = null;
                  });
                  _load();
                },
                child: const Text('重试'),
              ),
            )
          : ListView(
              padding: const EdgeInsets.only(bottom: 32),
              children: [
                AspectRatio(
                  aspectRatio: 16 / 9,
                  child: ColoredBox(
                    color: Colors.black,
                    child: !canPlay
                        ? const Center(
                            child: Text(
                              '该影片暂无播放线路',
                              style: TextStyle(color: Colors.white70),
                            ),
                          )
                        : fullscreen
                        ? const SizedBox.shrink()
                        : Video(controller: video),
                  ),
                ),
                if (playError != null)
                  Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          '播放失败：${playError!}',
                          style: TextStyle(
                            color: Theme.of(context).colorScheme.error,
                          ),
                        ),
                        TextButton(
                          onPressed: () => _open(line, episode),
                          child: const Text('重新播放 / 可尝试其他线路'),
                        ),
                      ],
                    ),
                  ),
                if (canPlay)
                  Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 8),
                    child: Wrap(
                      alignment: WrapAlignment.spaceBetween,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        TextButton.icon(
                          onPressed: _full,
                          icon: const Icon(Icons.fullscreen),
                          label: const Text('全屏'),
                        ),
                        TextButton.icon(
                          onPressed: () async {
                            try {
                              await NativeBridge.pip();
                            } catch (e) {
                              if (context.mounted) {
                                message(context, readableError(e));
                              }
                            }
                          },
                          icon: const Icon(Icons.picture_in_picture_alt),
                          label: const Text('小窗'),
                        ),
                        TextButton.icon(
                          onPressed: _cast,
                          icon: const Icon(Icons.cast),
                          label: const Text('投屏'),
                        ),
                        TextButton.icon(
                          onPressed: _download,
                          icon: const Icon(Icons.download_outlined),
                          label: const Text('缓存'),
                        ),
                        PopupMenuButton<double>(
                          tooltip: '播放速度',
                          initialValue: rate,
                          onSelected: (v) {
                            setState(() => rate = v);
                            player.setRate(v);
                          },
                          itemBuilder: (_) =>
                              [0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 3.0]
                                  .map(
                                    (v) => PopupMenuItem(
                                      value: v,
                                      child: Text('$v×'),
                                    ),
                                  )
                                  .toList(),
                          child: Padding(
                            padding: const EdgeInsets.all(12),
                            child: Text('$rate×'),
                          ),
                        ),
                      ],
                    ),
                  ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(20, 16, 20, 8),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        film.title,
                        style: Theme.of(context).textTheme.headlineSmall
                            ?.copyWith(fontWeight: FontWeight.bold),
                      ),
                      const SizedBox(height: 8),
                      Text(
                        [
                          film.year,
                          film.area,
                          film.genre,
                          film.remarks,
                        ].where((s) => s.isNotEmpty).join(' · '),
                        style: TextStyle(
                          color: Theme.of(context).colorScheme.onSurfaceVariant,
                        ),
                      ),
                      if (film.actors.isNotEmpty)
                        Padding(
                          padding: const EdgeInsets.only(top: 8),
                          child: Text(
                            '主演：${film.actors}',
                            maxLines: 2,
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                      if (film.director.isNotEmpty) Text('导演：${film.director}'),
                      if (film.description.isNotEmpty)
                        ExpansionTile(
                          tilePadding: EdgeInsets.zero,
                          title: const Text('剧情简介'),
                          children: [
                            Align(
                              alignment: Alignment.centerLeft,
                              child: Padding(
                                padding: const EdgeInsets.only(bottom: 16),
                                child: Text(
                                  film.description,
                                  style: const TextStyle(height: 1.6),
                                ),
                              ),
                            ),
                          ],
                        ),
                    ],
                  ),
                ),
                if (canPlay) ...[
                  Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 20),
                    child: Row(
                      children: [
                        Text(
                          '选集',
                          style: Theme.of(context).textTheme.titleLarge,
                        ),
                        const Spacer(),
                        TextButton.icon(
                          onPressed: () => setState(() => reversed = !reversed),
                          icon: const Icon(Icons.sort),
                          label: Text(reversed ? '倒序' : '正序'),
                        ),
                      ],
                    ),
                  ),
                  SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    padding: const EdgeInsets.symmetric(horizontal: 20),
                    child: Row(
                      children: List.generate(
                        film.lines.length,
                        (i) => Padding(
                          padding: const EdgeInsets.only(right: 8),
                          child: ChoiceChip(
                            label: Text(film.lines[i].name),
                            selected: line == i,
                            onSelected: (_) => _open(
                              i,
                              episode.clamp(
                                0,
                                film.lines[i].episodes.length - 1,
                              ),
                            ),
                          ),
                        ),
                      ),
                    ),
                  ),
                  Padding(
                    padding: const EdgeInsets.all(20),
                    child: Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: indices
                          .map(
                            (i) => ChoiceChip(
                              label: Text(eps[i].name),
                              selected: i == episode,
                              onSelected: (_) => _open(line, i),
                            ),
                          )
                          .toList(),
                    ),
                  ),
                ],
              ],
            ),
    );
  }
}

class _CastSheet extends StatefulWidget {
  final DlnaClient client;
  final String url, title;
  const _CastSheet({
    required this.client,
    required this.url,
    required this.title,
  });
  @override
  State<_CastSheet> createState() => _CastSheetState();
}

class _CastSheetState extends State<_CastSheet> {
  late Future<List<CastDevice>> future;
  CastDevice? selected;
  String status = '';
  bool busy = false;
  @override
  void initState() {
    super.initState();
    future = widget.client.discover();
  }

  Future<void> run(Future<void> Function() action) async {
    setState(() => busy = true);
    try {
      await action();
      if (mounted) setState(() => status = '操作已发送');
    } catch (e) {
      if (mounted) setState(() => status = readableError(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => SafeArea(
    child: Padding(
      padding: const EdgeInsets.all(24),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('投屏到电视', style: Theme.of(context).textTheme.titleLarge),
          const SizedBox(height: 8),
          const Text('手机与电视需要连接同一 Wi-Fi，电视端开启 DLNA。'),
          const SizedBox(height: 20),
          FutureBuilder<List<CastDevice>>(
            future: future,
            builder: (context, s) {
              if (s.connectionState != ConnectionState.done) {
                return const Padding(
                  padding: EdgeInsets.all(24),
                  child: Center(child: CircularProgressIndicator()),
                );
              }
              if (s.hasError) return Text(readableError(s.error!));
              final devices = s.data ?? [];
              if (devices.isEmpty) return const Text('未发现设备。请确认网络和电视设置后重试。');
              return ConstrainedBox(
                constraints: const BoxConstraints(maxHeight: 260),
                child: ListView(
                  shrinkWrap: true,
                  children: devices
                      .map(
                        (d) => ListTile(
                          leading: const Icon(Icons.tv),
                          title: Text(d.name),
                          selected: selected == d,
                          onTap: busy
                              ? null
                              : () {
                                  setState(() => selected = d);
                                  run(
                                    () => widget.client.play(
                                      d,
                                      widget.url,
                                      widget.title,
                                    ),
                                  );
                                },
                        ),
                      )
                      .toList(),
                ),
              );
            },
          ),
          if (selected != null)
            Wrap(
              children: [
                IconButton(
                  onPressed: busy
                      ? null
                      : () => run(
                          () => widget.client.action(selected!, 'Play', {
                            'Speed': '1',
                          }),
                        ),
                  icon: const Icon(Icons.play_arrow),
                ),
                IconButton(
                  onPressed: busy
                      ? null
                      : () => run(
                          () => widget.client.action(selected!, 'Pause', {}),
                        ),
                  icon: const Icon(Icons.pause),
                ),
                IconButton(
                  onPressed: busy
                      ? null
                      : () => run(
                          () => widget.client.action(selected!, 'Stop', {}),
                        ),
                  icon: const Icon(Icons.stop),
                ),
              ],
            ),
          if (status.isNotEmpty)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 10),
              child: Text(status),
            ),
          TextButton.icon(
            onPressed: busy
                ? null
                : () => setState(() => future = widget.client.discover()),
            icon: const Icon(Icons.refresh),
            label: const Text('重新搜索'),
          ),
        ],
      ),
    ),
  );
}
