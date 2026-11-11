import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:media_kit/media_kit.dart';
import 'package:media_kit_video/media_kit_video.dart';

import '../app_state.dart';
import '../domain/models.dart';
import '../domain/social.dart';
import '../data/social_api.dart';
import '../data/media_probe.dart';
import '../data/source_recovery.dart';
import 'comments_page.dart';
import 'account_page.dart';
import 'danmaku_overlay.dart';
import '../platform/native_bridge.dart';
import '../platform/video_output.dart';
import '../platform/playback_health.dart';
import 'player_controls.dart';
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

class _MoviePageState extends State<MoviePage> with WidgetsBindingObserver {
  late Film film;
  late final Player player;
  late final VideoController video;
  final subscriptions = <StreamSubscription>[];
  Timer? saveTimer, sleepTimer, healthTimer;
  final health = PlaybackHealth();
  final presentation = PlaybackPresentation();
  bool suspended = false;
  Episode? currentMedia;
  List<DanmakuItem> danmaku = [];
  int danmakuRequest = 0;
  double brightness = 0.5;
  bool loading = true,
      favorite = false,
      reversed = false,
      changing = false,
      fullscreen = false;
  String? error, playError;
  int line = 0, episode = 0;
  String? openedUrl;
  bool findingSource = false;
  String? recoveryStatus;
  final recoveryAttempts = <String>{};
  Duration lastPlaybackPosition = Duration.zero;
  double get rate => presentation.rate;
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    health.addListener(_healthChanged);
    NativeBridge.listenToPictureInPicture();
    NativeBridge.pictureInPicture.addListener(_pipChanged);
    film = widget.initial;
    player = Player(configuration: const PlayerConfiguration(title: '清影'));
    subscriptions.add(
      player.stream.error.listen((value) {
        health.report(value);
      }),
    );
    subscriptions.add(
      player.stream.completed.listen((completed) {
        final duration = player.state.duration;
        final atEnd =
            duration > Duration.zero &&
            (player.state.position > Duration.zero
                    ? player.state.position
                    : lastPlaybackPosition) >=
                duration - const Duration(seconds: 2);
        if (completed &&
            (!(health.hasPendingError || health.hasRecentError) || atEnd)) {
          health.observe(player.state.position, completed: true);
          if (widget.app.autoNext && !changing && !findingSource) _next();
        }
      }),
    );
    subscriptions.add(
      player.stream.position.listen((position) {
        if (!changing && position > Duration.zero) {
          lastPlaybackPosition = position;
        }
        health.observe(position, suspended: suspended);
        final duration = player.state.duration;
        final skip = widget.app.skipOutro;
        if (skip > 0 &&
            duration.inSeconds > skip + 30 &&
            position.inSeconds >= duration.inSeconds - skip &&
            widget.app.autoNext &&
            !changing &&
            !findingSource) {
          _next();
        }
      }),
    );
    saveTimer = Timer.periodic(const Duration(seconds: 10), (_) => _save());
    healthTimer = Timer.periodic(
      const Duration(seconds: 1),
      (_) => health.observe(player.state.position, suspended: suspended),
    );
    _initializeVideo();
  }

  void _healthChanged() {
    if (!mounted) return;
    setState(() => playError = health.failure);
    if (health.failure != null && !changing && !findingSource) {
      unawaited(_recoverPlayback());
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    suspended =
        !NativeBridge.pictureInPicture.value &&
        (state == AppLifecycleState.paused ||
            state == AppLifecycleState.detached ||
            state == AppLifecycleState.hidden);
  }

  void _seek(Duration position) {
    health.seeking(position);
    player.seek(position);
  }

  Future<void> _retry() async {
    if (findingSource) return;
    recoveryAttempts.remove(_recoveryKey);
    setState(() => recoveryStatus = null);
    if (!film.playable) return _recoverPlayback(manual: true);
    await _open(
      line,
      episode,
      resume: player.state.position > Duration.zero
          ? player.state.position.inMilliseconds
          : lastPlaybackPosition.inMilliseconds,
    );
  }

  String get _recoveryKey => film.playable
      ? '${film.id}:${film.lines[line].episodes[episode].name}'
      : '${film.id}:no-lines';

  Future<void> _recoverPlayback({bool manual = false, int? resumeFrom}) async {
    if (widget.local || changing || findingSource || !mounted) return;
    final key = _recoveryKey;
    if (!manual && !recoveryAttempts.add(key)) return;
    recoveryAttempts.add(key);
    final base = film;
    final originalLine = line, originalEpisode = episode;
    final resume =
        resumeFrom ??
        (player.state.position > Duration.zero
            ? player.state.position.inMilliseconds
            : lastPlaybackPosition.inMilliseconds);
    final provider = widget.app.provider;
    var accepting = true;
    bool active() =>
        accepting && mounted && identical(widget.app.provider, provider);
    setState(() {
      findingSource = true;
      recoveryStatus = '正在检查其他线路…';
    });
    RecoveryMedia? recovered;
    try {
      recovered = await SourceRecovery(provider).run(
        film: base,
        line: originalLine,
        episode: originalEpisode,
        active: active,
        progress: (status) {
          if (active()) setState(() => recoveryStatus = status);
        },
        tryPlay: (candidate) async {
          if (!active()) return false;
          final added = PlayLine(
            '自动找源 · ${candidate.line.name}',
            candidate.line.episodes,
            {
              ...candidate.line.metadata,
              'search_film_id':
                  candidate.line.metadata['search_film_id'] ??
                  candidate.film.id,
            },
          );
          setState(() {
            film = base.withLines([...base.lines, added]);
            line = base.lines.length;
            episode = candidate.episode;
          });
          await _open(
            base.lines.length,
            candidate.episode,
            resume: resume,
            allowFallback: false,
            resolved: candidate.media,
            stillCurrent: active,
          );
          if (!active() || openedUrl != candidate.media.url) return false;
          final start = player.state.position;
          final end = DateTime.now().add(const Duration(seconds: 7));
          while (active() && DateTime.now().isBefore(end)) {
            if (health.failure != null) return false;
            if (player.state.playing &&
                (player.state.width ?? 0) > 0 &&
                player.state.duration > Duration.zero &&
                player.state.position >
                    start + const Duration(milliseconds: 500)) {
              return true;
            }
            await Future<void>.delayed(const Duration(milliseconds: 200));
          }
          return false;
        },
      );
    } catch (_) {
      // Leave an explicit failure state if a provider unexpectedly aborts recovery.
    } finally {
      accepting = false;
      if (mounted) {
        if (recovered == null) {
          await player.stop();
          if (mounted) {
            setState(() {
              film = base;
              line = originalLine;
              episode = originalEpisode;
              currentMedia = null;
              openedUrl = null;
              lastPlaybackPosition = Duration(milliseconds: resume);
              recoveryStatus = '未找到可播放的同片同集资源，可稍后重试或手动搜索';
            });
            health.openFailed('同片资源暂时均无法播放');
          }
        }
        if (mounted) {
          setState(() {
            findingSource = false;
            if (recovered != null) recoveryStatus = '已找到可播同片资源，已保留集数和进度';
          });
          if (recovered != null) await _save();
        }
      }
    }
  }

  Future<void> _selectLine(int value) async {
    if (findingSource) return;
    if (value < 0 ||
        value >= film.lines.length ||
        film.lines[value].episodes.isEmpty) {
      return;
    }
    await _open(
      value,
      episode.clamp(0, film.lines[value].episodes.length - 1),
      resume: player.state.position.inMilliseconds,
    );
  }

  Future<void> _initializeVideo() async {
    final configuration = await VideoOutput.configuration();
    if (!mounted) return;
    video = VideoController(player, configuration: configuration);
    await _load();
  }

  Future<void> _load() async {
    setState(() {
      loading = true;
      error = null;
    });
    try {
      if (!widget.app.allowsFilm(film)) {
        throw const FormatException('直播已移除，请选择点播影片');
      }
      final detailed = widget.local
          ? film
          : await widget.app.provider.detail(film);
      var watch = await widget.app.library.lastWatch(
        widget.app.sourceId,
        detailed,
      );
      final cloud = film.metadata['cloud_history'];
      if (cloud is Map) {
        final remote = SocialApi.cloudWatch(
          detailed,
          Map<String, dynamic>.from(cloud),
        );
        if (remote != null &&
            (watch == null || remote.updatedAt >= watch.updatedAt)) {
          watch = remote;
        }
      }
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
        var l = resumeLineIndex(film, watch);
        var e = watch?.episode ?? 0;
        if (l < 0 || l >= film.lines.length || film.lines[l].episodes.isEmpty) {
          l = film.lines.indexWhere((v) => v.episodes.isNotEmpty);
        }
        if (watch != null &&
            watch.line >= 0 &&
            watch.line < watch.film.lines.length) {
          final matched = recoveryEpisode(
            watch.film.lines[watch.line],
            watch.episode,
            film.lines[l],
          );
          e = matched >= 0 ? matched : 0;
        }
        if (e < 0 || e >= film.lines[l].episodes.length) e = 0;
        await _open(l, e, resume: watch?.positionMs ?? 0);
      } else if (!widget.local) {
        await _recoverPlayback(resumeFrom: watch?.positionMs ?? 0);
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

  void _pipChanged() {
    if (mounted) setState(() {});
  }

  Future<void> _save() async {
    if (openedUrl == null || findingSource) return;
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

  Future<void> _open(
    int l,
    int e, {
    int resume = 0,
    bool allowFallback = true,
    Episode? resolved,
    bool Function()? stillCurrent,
  }) async {
    if ((findingSource && allowFallback) ||
        changing ||
        l < 0 ||
        l >= film.lines.length ||
        e < 0 ||
        e >= film.lines[l].episodes.length) {
      return;
    }
    final previous = (line, episode, currentMedia, openedUrl, health.failure);
    var handedToPlayer = false;
    var needsRecovery = false;
    changing = true;
    await _save();
    if (!mounted || (stillCurrent != null && !stillCurrent())) {
      changing = false;
      return;
    }
    setState(() {
      line = l;
      episode = e;
      playError = null;
      if (allowFallback) recoveryStatus = null;
      currentMedia = null;
      danmaku = [];
      danmakuRequest++;
      openedUrl = null;
    });
    health.reset(Duration(milliseconds: resume));
    presentation.refresh();
    final ep = film.lines[l].episodes[e];
    try {
      final media =
          resolved ??
          (widget.local
              ? ep
              : await widget.app.provider.resolveEpisode(
                  recoveryFilmForLine(film, film.lines[l]),
                  film.lines[l],
                  ep,
                ));
      if (!mounted || (stillCurrent != null && !stillCurrent())) return;
      currentMedia = media;
      openedUrl = media.url;
      final start = resume > 0 ? resume : widget.app.skipIntro * 1000;
      lastPlaybackPosition = Duration(milliseconds: start);
      handedToPlayer = true;
      await player.open(
        Media(
          media.url,
          httpHeaders: media.headers,
          start: start > 0 ? Duration(milliseconds: start) : null,
        ),
        play: resolved == null,
      );
      if (!mounted || (stillCurrent != null && !stillCurrent())) return;
      await player.setRate(rate);
      await player.play();
      if (widget.app.danmakuEnabled) unawaited(_loadDanmaku());
    } catch (err) {
      if (mounted) {
        if (!handedToPlayer && previous.$4 != null) {
          setState(() {
            line = previous.$1;
            episode = previous.$2;
            currentMedia = previous.$3;
            openedUrl = previous.$4;
          });
          if (previous.$5 == null) {
            health.reset(player.state.position);
            health.pause(!player.state.playing);
          } else {
            health.openFailed(previous.$5!);
          }
          message(
            context,
            err is MediaAccessException && err.regionRestricted
                ? '此线路限制当前地区，已保留原线路'
                : '切换失败，已保留原线路',
          );
        } else {
          health.openFailed(readableError(err));
          needsRecovery = allowFallback;
        }
      }
    } finally {
      changing = false;
      if (mounted) presentation.refresh();
    }
    if (allowFallback && mounted && (needsRecovery || health.failure != null)) {
      await _recoverPlayback(resumeFrom: resume);
    }
  }

  Future<void> _next() async {
    if (!film.playable || findingSource) return;
    if (episode + 1 < film.lines[line].episodes.length) {
      await _open(line, episode + 1);
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    NativeBridge.pictureInPicture.removeListener(_pipChanged);
    saveTimer?.cancel();
    sleepTimer?.cancel();
    healthTimer?.cancel();
    _save();
    for (final s in subscriptions) {
      s.cancel();
    }
    player.dispose();
    health.dispose();
    presentation.dispose();
    if (!NativeBridge.isWindows) {
      NativeBridge.invoke<void>('brightnessReset').catchError((Object _) {});
      SystemChrome.setPreferredOrientations([DeviceOrientation.portraitUp]);
      SystemChrome.setEnabledSystemUIMode(SystemUiMode.edgeToEdge);
    }
    super.dispose();
  }

  Future<void> _full() async {
    if (presentation.locked) return;
    setState(() => fullscreen = true);
    if (NativeBridge.isWindows) {
      await defaultEnterNativeFullscreen();
    } else {
      await SystemChrome.setPreferredOrientations([
        DeviceOrientation.landscapeLeft,
        DeviceOrientation.landscapeRight,
      ]);
      await SystemChrome.setEnabledSystemUIMode(SystemUiMode.immersiveSticky);
    }
    try {
      if (!mounted) return;
      await Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (context) => AnimatedBuilder(
            animation: presentation,
            builder: (_, _) => PopScope(
              canPop: !presentation.locked,
              child: Scaffold(
                backgroundColor: Colors.black,
                body: SafeArea(child: _videoView()),
              ),
            ),
          ),
        ),
      );
    } finally {
      if (NativeBridge.isWindows) {
        await defaultExitNativeFullscreen();
      } else {
        await SystemChrome.setPreferredOrientations([
          DeviceOrientation.portraitUp,
        ]);
        await SystemChrome.setEnabledSystemUIMode(SystemUiMode.edgeToEdge);
      }
      if (mounted) setState(() => fullscreen = false);
    }
  }

  Future<void> _choosePlayback() async {
    if (findingSource) return;
    if (presentation.locked || changing || !film.playable) return;
    var selectedLine = line;
    var reverse = false;
    final selected = await showModalBottomSheet<(int, int, bool)>(
      context: context,
      isScrollControlled: true,
      builder: (context) => StatefulBuilder(
        builder: (context, update) {
          final episodes = film.lines[selectedLine].episodes;
          final indices = List.generate(episodes.length, (i) => i);
          if (reverse) indices.setAll(0, indices.reversed.toList());
          return SafeArea(
            child: SizedBox(
              height: MediaQuery.sizeOf(context).height * .78,
              child: Column(
                children: [
                  ListTile(
                    title: const Text('选集 / 切换线路'),
                    trailing: TextButton(
                      onPressed: () => update(() => reverse = !reverse),
                      child: Text(reverse ? '倒序' : '正序'),
                    ),
                  ),
                  SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    padding: const EdgeInsets.symmetric(horizontal: 16),
                    child: Row(
                      children: List.generate(
                        film.lines.length,
                        (i) => Padding(
                          padding: const EdgeInsets.only(right: 8),
                          child: ChoiceChip(
                            label: Text(film.lines[i].name),
                            selected: selectedLine == i,
                            onSelected: film.lines[i].episodes.isEmpty
                                ? null
                                : (_) => update(() => selectedLine = i),
                          ),
                        ),
                      ),
                    ),
                  ),
                  Padding(
                    padding: const EdgeInsets.all(8),
                    child: FilledButton(
                      onPressed: episodes.isEmpty
                          ? null
                          : () => Navigator.pop(context, (
                              selectedLine,
                              episode.clamp(0, episodes.length - 1),
                              true,
                            )),
                      child: const Text('切换线路并续播'),
                    ),
                  ),
                  Expanded(
                    child: SingleChildScrollView(
                      padding: const EdgeInsets.all(16),
                      child: Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: indices
                            .map(
                              (i) => ChoiceChip(
                                label: Text(episodes[i].name),
                                selected: selectedLine == line && i == episode,
                                onSelected: (_) => Navigator.pop(context, (
                                  selectedLine,
                                  i,
                                  false,
                                )),
                              ),
                            )
                            .toList(),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          );
        },
      ),
    );
    if (selected != null && mounted) {
      await _open(
        selected.$1,
        selected.$2,
        resume: selected.$3 ? player.state.position.inMilliseconds : 0,
      );
    }
  }

  bool get supportsSocial => !widget.local && widget.app.social != null;
  Widget _videoView() => AnimatedBuilder(
    animation: Listenable.merge([presentation, health]),
    builder: (context, _) => Stack(
      fit: StackFit.expand,
      children: [
        Video(
          controller: video,
          controls: NoVideoControls,
          fit: presentation.fit.fit,
          aspectRatio: presentation.fit.aspectRatio,
          pauseUponEnteringBackgroundMode: !NativeBridge.pictureInPicture.value,
        ),
        if (supportsSocial && widget.app.danmakuEnabled)
          DanmakuOverlay(
            items: danmaku,
            position: player.stream.position,
            initial: player.state.position,
          ),
        if (changing && openedUrl == null)
          const Center(
            child: IgnorePointer(
              child: CircularProgressIndicator(color: Colors.white),
            ),
          ),
        if (!NativeBridge.pictureInPicture.value)
          PlayerControls(
            player: player,
            presentation: presentation,
            title: film.playable
                ? '${film.title} · ${film.lines[line].episodes[episode].name}'
                : film.title,
            fullscreen: fullscreen,
            onFullscreen: () {
              if (fullscreen) {
                Navigator.of(this.context).pop();
              } else {
                _full();
              }
            },
            onChoose: _choosePlayback,
            onPrevious: episode > 0 ? () => _open(line, episode - 1) : null,
            onNext:
                film.playable && episode + 1 < film.lines[line].episodes.length
                ? _next
                : null,
            onSeek: _seek,
            onPlaying: (value) => health.pause(!value),
          ),
        if (fullscreen && recoveryStatus != null && !presentation.locked)
          Positioned(
            left: 16,
            right: 16,
            top: 16,
            child: Card(
              child: Padding(
                padding: const EdgeInsets.all(8),
                child: Text(recoveryStatus!),
              ),
            ),
          ),
        if (fullscreen &&
            health.failure != null &&
            !presentation.locked &&
            !findingSource)
          Positioned(
            left: 16,
            right: 16,
            top: recoveryStatus == null ? 40 : 100,
            child: Card(
              color: Colors.black87,
              child: Padding(
                padding: const EdgeInsets.all(8),
                child: Row(
                  children: [
                    const Expanded(
                      child: Text(
                        '视频连接中断',
                        style: TextStyle(color: Colors.white),
                      ),
                    ),
                    TextButton(onPressed: _retry, child: const Text('重试续播')),
                    TextButton(
                      onPressed: _choosePlayback,
                      child: const Text('切换线路'),
                    ),
                  ],
                ),
              ),
            ),
          ),
      ],
    ),
  );
  Future<void> _loadDanmaku({bool notify = false}) async {
    if (!supportsSocial) return;
    final current = ++danmakuRequest;
    final e = episode;
    try {
      final rows = await widget.app.social!.danmaku(film.id, e);
      if (mounted && current == danmakuRequest && e == episode) {
        setState(() => danmaku = rows);
      }
    } catch (_) {
      if (mounted && notify) message(context, '弹幕暂不可用，视频可继续播放');
    }
  }

  Future<void> _toggleDanmaku() async {
    await widget.app.settings(danmaku: !widget.app.danmakuEnabled);
    if (!mounted) return;
    setState(() {});
    if (widget.app.danmakuEnabled) await _loadDanmaku(notify: true);
  }

  Future<void> _sendDanmaku() async {
    if (!widget.app.hasAccount) {
      await Navigator.push(
        context,
        MaterialPageRoute<void>(builder: (_) => AccountPage(app: widget.app)),
      );
      return;
    }
    final input = TextEditingController();
    final text = await showSettledDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('发送弹幕'),
        content: TextField(
          controller: input,
          autofocus: true,
          maxLength: 100,
          decoration: const InputDecoration(hintText: '此刻，想说些什么…'),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () {
              final value = input.text.trim();
              if (value.isNotEmpty) Navigator.pop(context, value);
            },
            child: const Text('发送'),
          ),
        ],
      ),
    );
    input.dispose();
    if (text == null) return;
    final e = episode;
    final at = player.state.position.inMilliseconds / 1000;
    try {
      await widget.app.social!.sendDanmaku(film.id, e, at, text, 0xffffff);
      if (!mounted) return;
      message(context, '弹幕已发送');
      if (e == episode) {
        await widget.app.settings(danmaku: true);
        await _loadDanmaku();
      }
    } catch (err) {
      if (mounted) message(context, readableError(err));
    }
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
      builder: (context) => _CastSheet(
        client: dlna,
        url: openedUrl!,
        title: film.title,
        start: player.state.position,
        onStarted: () async {
          health.pause(true);
          await player.pause();
        },
      ),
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
              recoveryFilmForLine(film, film.lines[line]),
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
      sleepTimer = Timer(Duration(minutes: minutes), () {
        health.pause(true);
        player.pause();
      });
    }
    if (mounted) {
      message(context, minutes == 0 ? '已关闭定时' : '将在 $minutes 分钟后停止播放');
    }
  }

  Future<void> _brightness() async {
    try {
      final levels = await NativeBridge.invoke<Map>('mediaLevels');
      if (levels?['brightness'] is num) {
        brightness = (levels!['brightness'] as num).toDouble().clamp(.05, 1);
      }
    } catch (_) {}
    if (!mounted) return;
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
  Widget build(BuildContext context) => AnimatedBuilder(
    animation: presentation,
    builder: (context, _) =>
        PopScope(canPop: !presentation.locked, child: _buildPage(context)),
  );

  Widget _buildPage(BuildContext context) {
    if (NativeBridge.pictureInPicture.value) {
      return Scaffold(
        backgroundColor: Colors.black,
        body: SizedBox.expand(child: _videoView()),
      );
    }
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
            itemBuilder: (_) => [
              const PopupMenuItem(value: 'sleep', child: Text('定时停止')),
              if (!NativeBridge.isWindows)
                const PopupMenuItem(value: 'brightness', child: Text('屏幕亮度')),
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
                        : _videoView(),
                  ),
                ),
                if (recoveryStatus != null)
                  Padding(
                    padding: const EdgeInsets.all(16),
                    child: Text(
                      recoveryStatus!,
                      key: const ValueKey('source-recovery-status'),
                    ),
                  ),
                if (playError != null && !findingSource)
                  Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          playError!.startsWith('媒体') ||
                                  playError!.startsWith('当前版本')
                              ? playError!
                              : '视频暂时无法继续播放，请重试续播或切换线路。',
                          style: TextStyle(
                            color: Theme.of(context).colorScheme.error,
                          ),
                        ),
                        TextButton(
                          onPressed: _retry,
                          child: const Text('重新连接并续播'),
                        ),
                        if (!widget.local)
                          TextButton(
                            onPressed: changing
                                ? null
                                : () => _recoverPlayback(manual: true),
                            child: const Text('自动搜索同片资源'),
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
                        if (!NativeBridge.isWindows)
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
                        if (!NativeBridge.isWindows)
                          TextButton.icon(
                            onPressed: _download,
                            icon: const Icon(Icons.download_outlined),
                            label: const Text('缓存'),
                          ),
                        PopupMenuButton<double>(
                          tooltip: '播放速度',
                          initialValue: rate,
                          onSelected: (v) {
                            presentation.speed(v);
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
                if (supportsSocial)
                  Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 12),
                    child: Wrap(
                      spacing: 8,
                      children: [
                        TextButton.icon(
                          onPressed: () => Navigator.push(
                            context,
                            MaterialPageRoute<void>(
                              builder: (_) => CommentsPage(
                                app: widget.app,
                                filmId: film.id,
                                title: film.title,
                              ),
                            ),
                          ),
                          icon: const Icon(Icons.forum_outlined),
                          label: const Text('影友讨论'),
                        ),
                        TextButton.icon(
                          onPressed: _toggleDanmaku,
                          icon: Icon(
                            widget.app.danmakuEnabled
                                ? Icons.subtitles
                                : Icons.subtitles_off_outlined,
                          ),
                          label: Text(
                            widget.app.danmakuEnabled ? '关闭弹幕' : '开启弹幕',
                          ),
                        ),
                        TextButton.icon(
                          onPressed: canPlay ? _sendDanmaku : null,
                          icon: const Icon(Icons.edit_note),
                          label: const Text('发弹幕'),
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
                            onSelected: film.lines[i].episodes.isEmpty
                                ? null
                                : (_) => _selectLine(i),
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
  final Duration start;
  final Future<void> Function() onStarted;
  const _CastSheet({
    required this.client,
    required this.url,
    required this.title,
    required this.start,
    required this.onStarted,
  });
  @override
  State<_CastSheet> createState() => _CastSheetState();
}

class _CastSheetState extends State<_CastSheet> {
  late Future<List<CastDevice>> future;
  CastDevice? selected;
  String status = '';
  bool busy = false;
  bool polling = false;
  Timer? pollTimer;
  Duration position = Duration.zero, duration = Duration.zero;
  @override
  void initState() {
    super.initState();
    future = widget.client.discover();
    pollTimer = Timer.periodic(const Duration(seconds: 2), (_) => refresh());
  }

  @override
  void dispose() {
    pollTimer?.cancel();
    super.dispose();
  }

  Future<void> refresh() async {
    final device = selected;
    if (device == null || polling || busy) return;
    polling = true;
    try {
      final info = await widget.client.position(device);
      final transport = await widget.client.transport(device);
      if (!mounted || selected != device) return;
      setState(() {
        position = DlnaClient.parseTime(info['RelTime']);
        duration = DlnaClient.parseTime(info['TrackDuration']);
        status = switch (transport['CurrentTransportState']) {
          'PLAYING' => '电视正在播放',
          'PAUSED_PLAYBACK' => '电视已暂停',
          'STOPPED' => '电视已停止',
          'TRANSITIONING' => '电视正在加载',
          _ => '已连接电视',
        };
      });
    } catch (e) {
      if (mounted) setState(() => status = '无法读取电视状态：${readableError(e)}');
    } finally {
      polling = false;
    }
  }

  Future<bool> run(Future<void> Function() action) async {
    setState(() => busy = true);
    try {
      await action();
      if (mounted) setState(() => status = '操作已发送');
      return true;
    } catch (e) {
      if (mounted) setState(() => status = readableError(e));
      return false;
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
                                      start: widget.start,
                                    ),
                                  ).then((success) async {
                                    if (!success) return;
                                    await refresh();
                                    if (mounted && status == '电视正在播放') {
                                      await widget.onStarted();
                                    }
                                  });
                                },
                        ),
                      )
                      .toList(),
                ),
              );
            },
          ),
          if (selected != null)
            if (duration > Duration.zero) ...[
              Text('${clock(position)} / ${clock(duration)}'),
              Slider(
                key: const ValueKey('cast-progress'),
                value: position.inMilliseconds
                    .clamp(0, duration.inMilliseconds)
                    .toDouble(),
                max: duration.inMilliseconds.toDouble(),
                onChanged: busy
                    ? null
                    : (v) => setState(
                        () => position = Duration(milliseconds: v.round()),
                      ),
                onChangeEnd: busy
                    ? null
                    : (v) => run(
                        () => widget.client.seek(
                          selected!,
                          Duration(milliseconds: v.round()),
                        ),
                      ),
              ),
            ],
          if (selected != null)
            Wrap(
              children: [
                IconButton(
                  tooltip: '电视播放',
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
                  tooltip: '电视暂停',
                  onPressed: busy
                      ? null
                      : () => run(
                          () => widget.client.action(selected!, 'Pause', {}),
                        ),
                  icon: const Icon(Icons.pause),
                ),
                IconButton(
                  tooltip: '电视停止',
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
