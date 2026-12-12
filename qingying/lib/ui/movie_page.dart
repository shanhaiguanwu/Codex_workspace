import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:media_kit/media_kit.dart';
import 'package:media_kit_video/media_kit_video.dart';

import '../app_state.dart';
import '../domain/models.dart';
import '../domain/social.dart';
import '../data/social_api.dart';
import '../data/media_probe.dart';
import '../data/hls_ads.dart';
import '../data/source_recovery.dart';
import 'comments_page.dart';
import 'account_page.dart';
import 'danmaku_overlay.dart';
import '../platform/native_bridge.dart';
import '../platform/video_output.dart';
import '../platform/playback_health.dart';
import 'player_controls.dart';
import 'playback_panels.dart';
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
  Timer? saveTimer, sleepTimer, healthTimer, recoveryNoticeTimer;
  final health = PlaybackHealth();
  final presentation = PlaybackPresentation();
  bool suspended = false;
  Episode? currentMedia;
  PlaylistServer? _playlistServer;
  CleanPlaylist? get _clean =>
      currentMedia is CheckedEpisode && _playlistServer != null
      ? (currentMedia as CheckedEpisode).playlist
      : null;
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
    player = Player(
      configuration: const PlayerConfiguration(
        title: '清影',
        bufferSize: 64 * 1024 * 1024,
      ),
    );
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
        _observePlayback(position);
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
      (_) => _observePlayback(player.state.position),
    );
    _initializeVideo();
  }

  void _observePlayback(Duration position) {
    health.observe(
      position,
      suspended: suspended,
      buffering: !widget.local &&
          !changing &&
          !findingSource &&
          openedUrl != null &&
          player.state.playing &&
          player.state.buffering &&
          _hasAlternatives,
    );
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
    recoveryNoticeTimer?.cancel();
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
      recovered =
          await SourceRecovery(
            provider,
            requestTimeout: provider.config.kind == 'direct'
                ? const Duration(seconds: 16)
                : const Duration(seconds: 10),
            mediaCheck: (ep) =>
                MediaProbe.check(ep, filterAds: widget.app.filterAds),
          ).run(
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
              final lines = [...base.lines];
              final existing = provider.config.kind == 'direct'
                  ? lines.indexWhere(
                      (l) =>
                          l.metadata['code'] == candidate.line.metadata['code'],
                    )
                  : lines.indexOf(candidate.line);
              if (existing >= 0) {
                lines[existing] = candidate.line;
              } else {
                lines.add(
                  provider.config.kind == 'direct' ? candidate.line : added,
                );
              }
              final nextLine = existing >= 0 ? existing : lines.length - 1;
              setState(() {
                film = base.withLines(lines);
                line = nextLine;
                episode = candidate.episode;
              });
              await _open(
                nextLine,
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
          unawaited(_playlistServer?.close());
          _playlistServer = null;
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
            if (recovered != null) {
              recoveryStatus = '已切换至 ${recovered.line.name}，已保留集数和进度';
            }
          });
          // Fullscreen has its own route. Notify it when the search ends and
          // when the success notice expires, even if the controls are hidden.
          presentation.refresh();
          if (recovered != null) {
            recoveryNoticeTimer = Timer(const Duration(seconds: 3), () {
              if (!mounted) return;
              setState(() => recoveryStatus = null);
              presentation.refresh();
            });
            await _save();
          }
        }
      }
    }
  }

  // Player controls rebuild often. Match long episode lists once per selection.
  (Film, int, int)? _checkedSelection;
  bool _canSwitch = false;
  bool get _hasAlternatives {
    final selection = (film, line, episode);
    if (_checkedSelection != selection) {
      _checkedSelection = selection;
      _canSwitch =
          film.lines.length > 1 &&
          playbackSources(film, line, episode).length > 1;
    }
    return _canSwitch;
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
          final previous = watch.film.lines[watch.line];
          e = recoveryEpisode(previous, watch.episode, film.lines[l]);
          if (e < 0) {
            for (var i = 0; i < film.lines.length; i++) {
              e = recoveryEpisode(previous, watch.episode, film.lines[i]);
              if (e >= 0) {
                l = i;
                break;
              }
            }
          }
          if (e < 0) {
            setState(() => recoveryStatus = '未找到上次观看的集数，请手动选集');
            return;
          }
        }
        if (e < 0 || e >= film.lines[l].episodes.length) e = 0;
        await _open(
          l,
          e,
          resume: watch?.positionMs ?? 0,
          savedDuration: watch?.durationMs,
        );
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
    int? savedDuration,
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
      final source =
          resolved ??
          (widget.local
              ? ep
              : await widget.app.provider.resolveEpisode(
                  recoveryFilmForLine(film, film.lines[l]),
                  film.lines[l],
                  ep,
                ));
      if (!mounted || (stillCurrent != null && !stillCurrent())) return;
      final media = await MediaProbe.prepare(
        source,
        filterAds: widget.app.filterAds,
      );
      if (!mounted || (stillCurrent != null && !stillCurrent())) return;
      final clean = media is CheckedEpisode && widget.app.filterAds
          ? media.playlist
          : null;
      PlaylistServer? nextServer;
      if (clean != null) {
        try {
          nextServer = await PlaylistServer.open(clean);
        } on IOException {
          // If loopback is unavailable, keep the original remote playback path.
        }
      }
      if (!mounted || (stillCurrent != null && !stillCurrent())) {
        await nextServer?.close();
        return;
      }
      final previousServer = _playlistServer;
      _playlistServer = nextServer;
      currentMedia = media;
      openedUrl = media.url;
      var start = resume > 0 ? resume : widget.app.skipIntro * 1000;
      if (clean != null &&
          nextServer != null &&
          resume > 0 &&
          savedDuration != null &&
          (savedDuration - clean.originalMs).abs() <
              (clean.removedMs ~/ 2).clamp(0, 2000)) {
        start = clean.fromOriginal(resume);
      }
      lastPlaybackPosition = Duration(milliseconds: start);
      handedToPlayer = true;
      try {
        await player.open(
          Media(
            nextServer?.url ?? media.url,
            httpHeaders: media.headers,
            start: start > 0 ? Duration(milliseconds: start) : null,
          ),
          play: resolved == null,
        );
      } finally {
        unawaited(previousServer?.close());
      }
      if (!mounted || (stillCurrent != null && !stillCurrent())) return;
      await player.setRate(rate);
      await player.play();
      if (widget.app.danmakuEnabled) unawaited(_loadDanmaku());
    } catch (err) {
      if (mounted) {
        if (!handedToPlayer && previous.$4 != null && l != previous.$1) {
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
      if (mounted) {
        setState(() {});
        presentation.refresh();
      }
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
    recoveryNoticeTimer?.cancel();
    _save();
    for (final s in subscriptions) {
      s.cancel();
    }
    player.dispose();
    unawaited(_playlistServer?.close());
    health.dispose();
    presentation.dispose();
    NativeBridge.invoke<void>('brightnessReset').catchError((Object _) {});
    SystemChrome.setPreferredOrientations([DeviceOrientation.portraitUp]);
    SystemChrome.setEnabledSystemUIMode(SystemUiMode.edgeToEdge);
    super.dispose();
  }

  Future<void> _full() async {
    if (presentation.locked || fullscreen) return;
    final closed = Completer<void>();
    _fullscreenClosed = closed;
    setState(() => fullscreen = true);
    try {
      if (Platform.isWindows) {
        await NativeBridge.invoke<void>('fullscreen', {'value': true});
      }
      await SystemChrome.setPreferredOrientations([
        DeviceOrientation.landscapeLeft,
        DeviceOrientation.landscapeRight,
      ]);
      await SystemChrome.setEnabledSystemUIMode(SystemUiMode.immersiveSticky);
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
      try {
        await SystemChrome.setPreferredOrientations([
          DeviceOrientation.portraitUp,
        ]);
        await SystemChrome.setEnabledSystemUIMode(SystemUiMode.edgeToEdge);
        if (Platform.isWindows) {
          await NativeBridge.invoke<void>('fullscreen', {'value': false});
        }
      } finally {
        if (mounted) setState(() => fullscreen = false);
        closed.complete();
      }
    }
  }

  Completer<void>? _fullscreenClosed;

  Future<void> _choosePlayback({bool chooseSource = false}) async {
    if (findingSource) return;
    if (presentation.locked || changing || !film.playable) return;
    final before = (film, line, episode);
    final selected = await showPlaybackPicker(
      context: context,
      film: film,
      line: line,
      episode: episode,
      fullscreen: fullscreen,
      chooseSource: chooseSource,
    );
    if (selected != null && mounted && before == (film, line, episode)) {
      if (selected.$3) {
        if (selected.$1 == line) return;
        await _open(
          selected.$1,
          selected.$2,
          resume: player.state.position > Duration.zero
              ? player.state.position.inMilliseconds
              : lastPlaybackPosition.inMilliseconds,
        );
      } else {
        await _open(selected.$1, selected.$2);
      }
    }
  }

  bool get supportsSocial => !widget.local && widget.app.social != null;
  Widget _videoView() => AnimatedBuilder(
    animation: Listenable.merge([presentation, health, widget.app]),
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
            onChooseSource: _hasAlternatives
                ? () => _choosePlayback(chooseSource: true)
                : null,
            onPictureInPicture: _pictureInPicture,
            onSleep: _sleep,
            onCast: _cast,
            onSkipSegments: _skipSegments,
            danmakuEnabled: widget.app.danmakuEnabled,
            onToggleDanmaku: supportsSocial ? _toggleDanmaku : null,
            onDanmakuSettings: supportsSocial ? _danmakuSettings : null,
            onSendDanmaku: supportsSocial ? _sendDanmaku : null,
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
            top: 64,
            child: IgnorePointer(
              child: Center(
                child: Card(
                  color: Colors.black87,
                  child: Padding(
                    padding: const EdgeInsets.all(8),
                    child: Text(
                      recoveryStatus!,
                      style: const TextStyle(color: Colors.white),
                    ),
                  ),
                ),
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
            top: recoveryStatus == null ? 64 : 124,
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
                    if (_hasAlternatives)
                      TextButton(
                        onPressed: () => _choosePlayback(chooseSource: true),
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

  Future<void> _danmakuSettings() => showModalBottomSheet<void>(
    context: context,
    builder: (context) => SafeArea(
      child: AnimatedBuilder(
        animation: widget.app,
        builder: (context, _) => Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const ListTile(title: Text('弹幕设置')),
            SwitchListTile(
              title: const Text('显示弹幕'),
              value: widget.app.danmakuEnabled,
              onChanged: (_) => _toggleDanmaku(),
            ),
          ],
        ),
      ),
    ),
  );

  Future<void> _skipSegments() async {
    final intro = TextEditingController(text: '${widget.app.skipIntro}');
    final outro = TextEditingController(text: '${widget.app.skipOutro}');
    final values = await showSettledDialog<(int, int)>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('跳过片头片尾'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Text('秒数设为 0 可关闭对应跳过'),
              TextField(
                controller: intro,
                keyboardType: TextInputType.number,
                decoration: const InputDecoration(labelText: '片头时长（0–300 秒）'),
              ),
              TextField(
                controller: outro,
                keyboardType: TextInputType.number,
                decoration: const InputDecoration(labelText: '片尾时长（0–300 秒）'),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () {
              final start = int.tryParse(intro.text);
              final end = int.tryParse(outro.text);
              if (start != null &&
                  end != null &&
                  start >= 0 &&
                  start <= 300 &&
                  end >= 0 &&
                  end <= 300) {
                Navigator.pop(context, (start, end));
              }
            },
            child: const Text('保存'),
          ),
        ],
      ),
    );
    intro.dispose();
    outro.dispose();
    if (values != null) {
      await widget.app.settings(intro: values.$1, outro: values.$2);
    }
  }

  Future<void> _pictureInPicture() async {
    try {
      if (Platform.isWindows && fullscreen) {
        final closed = _fullscreenClosed?.future;
        Navigator.of(context).pop();
        if (closed != null) await closed;
        if (!mounted) return;
      }
      await NativeBridge.pip();
    } catch (error) {
      if (mounted) message(context, readableError(error));
    }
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
      final prepared = await MediaProbe.prepare(
        ep,
        filterAds: widget.app.filterAds,
      );
      await NativeBridge.download(
        '${film.title} · ${ep.name}',
        ep.url,
        ep.headers,
        playlist: widget.app.filterAds && prepared is CheckedEpisode
            ? prepared.playlist?.text
            : null,
      );
      if (mounted) message(context, '已加入缓存，可在“片库 → 缓存”查看进度');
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
        body: Stack(
          fit: StackFit.expand,
          children: [
            _videoView(),
            if (Platform.isWindows)
              Positioned(
                top: 8,
                right: 8,
                child: IconButton.filledTonal(
                  tooltip: '退出小窗',
                  onPressed: () async {
                    await NativeBridge.invoke<void>('pipExit');
                    NativeBridge.pictureInPicture.value = false;
                  },
                  icon: const Icon(Icons.open_in_full),
                ),
              ),
          ],
        ),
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
              if (!Platform.isWindows)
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
              color: favorite ? Theme.of(context).colorScheme.primary : null,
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
          : _MovieLayout(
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
                if (_clean case final clean?)
                  _Notice(
                    text:
                        '已过滤 ${clean.cuts.length} 段疑似广告，约 ${(clean.removedMs / 1000).round()} 秒',
                  ),
                if (recoveryStatus != null)
                  _Notice(
                    key: const ValueKey('source-recovery-status'),
                    text: recoveryStatus!,
                  ),
                if (playError != null && !findingSource)
                  Padding(
                    padding: const EdgeInsets.fromLTRB(20, 12, 20, 0),
                    child: Container(
                      width: double.infinity,
                      padding: const EdgeInsets.all(14),
                      decoration: BoxDecoration(
                        color: Theme.of(context).colorScheme.errorContainer,
                        borderRadius: BorderRadius.circular(14),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            playError!.startsWith('媒体') ||
                                    playError!.startsWith('当前版本')
                                ? playError!
                                : '视频暂时无法继续播放，请重试续播或切换线路。',
                            style: TextStyle(
                              color: Theme.of(context)
                                  .colorScheme
                                  .onErrorContainer,
                            ),
                          ),
                          Wrap(
                            children: [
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
                        ],
                      ),
                    ),
                  ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(20, 18, 20, 0),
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
                    ],
                  ),
                ),
                if (canPlay)
                  Padding(
                    padding: const EdgeInsets.fromLTRB(20, 16, 20, 0),
                    child: Card(
                      child: Padding(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 4,
                          vertical: 6,
                        ),
                        child: Row(
                          children: [
                            Expanded(
                              child: _Tool(
                                icon: Icons.fullscreen,
                                label: '全屏',
                                onTap: _full,
                              ),
                            ),
                            Expanded(
                              child: _Tool(
                                icon: Icons.picture_in_picture_alt,
                                label: '小窗',
                                onTap: _pictureInPicture,
                              ),
                            ),
                            Expanded(
                              child: _Tool(
                                icon: Icons.cast,
                                label: '投屏',
                                onTap: _cast,
                              ),
                            ),
                            Expanded(
                              child: _Tool(
                                icon: Icons.download_outlined,
                                label: '缓存',
                                onTap: _download,
                              ),
                            ),
                            Expanded(
                              child: PopupMenuButton<double>(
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
                                child: _Tool(
                                  icon: Icons.speed,
                                  label: '$rate×',
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                if (canPlay)
                  Padding(
                    padding: const EdgeInsets.fromLTRB(20, 16, 20, 0),
                    child: Card(
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Row(
                              children: [
                                Text(
                                  '选集',
                                  style: Theme.of(context).textTheme.titleMedium
                                      ?.copyWith(fontWeight: FontWeight.bold),
                                ),
                                const SizedBox(width: 8),
                                Expanded(
                                  child: Align(
                                    alignment: Alignment.centerLeft,
                                    child: _hasAlternatives
                                        ? TextButton(
                                            key: const ValueKey(
                                              'current-source',
                                            ),
                                            onPressed: findingSource || changing
                                                ? null
                                                : () => _choosePlayback(
                                                    chooseSource: true,
                                                  ),
                                            child: Row(
                                              mainAxisSize: MainAxisSize.min,
                                              children: [
                                                Flexible(
                                                  child: Text(
                                                    film.lines[line].name,
                                                    maxLines: 1,
                                                    overflow:
                                                        TextOverflow.ellipsis,
                                                  ),
                                                ),
                                                const Icon(
                                                  Icons.expand_more,
                                                  size: 18,
                                                ),
                                              ],
                                            ),
                                          )
                                        : Text(
                                            film.lines[line].name,
                                            key: const ValueKey(
                                              'current-source',
                                            ),
                                            style: Theme.of(context)
                                                .textTheme
                                                .bodySmall,
                                            maxLines: 1,
                                            overflow: TextOverflow.ellipsis,
                                          ),
                                  ),
                                ),
                                TextButton.icon(
                                  onPressed: () =>
                                      setState(() => reversed = !reversed),
                                  icon: const Icon(Icons.sort, size: 18),
                                  label: Text(reversed ? '倒序' : '正序'),
                                ),
                              ],
                            ),
                            const SizedBox(height: 12),
                            Wrap(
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
                          ],
                        ),
                      ),
                    ),
                  ),
                if (film.description.isNotEmpty ||
                    film.actors.isNotEmpty ||
                    film.director.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.fromLTRB(20, 16, 20, 0),
                    child: Card(
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            if (film.description.isNotEmpty) ...[
                              Text(
                                '剧情简介',
                                style: Theme.of(context).textTheme.titleMedium
                                    ?.copyWith(fontWeight: FontWeight.bold),
                              ),
                              const SizedBox(height: 8),
                              _Synopsis(film.description),
                            ],
                            if (film.actors.isNotEmpty) ...[
                              const SizedBox(height: 12),
                              _Fact('主演', film.actors),
                            ],
                            if (film.director.isNotEmpty) ...[
                              const SizedBox(height: 6),
                              _Fact('导演', film.director),
                            ],
                          ],
                        ),
                      ),
                    ),
                  ),
                if (supportsSocial)
                  Padding(
                    padding: const EdgeInsets.fromLTRB(20, 16, 20, 0),
                    child: Card(
                      child: Padding(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 4,
                          vertical: 6,
                        ),
                        child: Row(
                          children: [
                            Expanded(
                              child: _Tool(
                                icon: Icons.forum_outlined,
                                label: '影友讨论',
                                onTap: () => Navigator.push(
                                  context,
                                  MaterialPageRoute<void>(
                                    builder: (_) => CommentsPage(
                                      app: widget.app,
                                      filmId: film.id,
                                      title: film.title,
                                    ),
                                  ),
                                ),
                              ),
                            ),
                            Expanded(
                              child: _Tool(
                                icon: widget.app.danmakuEnabled
                                    ? Icons.subtitles
                                    : Icons.subtitles_off_outlined,
                                label: widget.app.danmakuEnabled
                                    ? '关闭弹幕'
                                    : '开启弹幕',
                                onTap: _toggleDanmaku,
                              ),
                            ),
                            Expanded(
                              child: _Tool(
                                icon: Icons.edit_note,
                                label: '发弹幕',
                                onTap: canPlay ? _sendDanmaku : null,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
              ],
            ),
    );
  }
}

class _MovieLayout extends StatelessWidget {
  final EdgeInsets padding;
  final List<Widget> children;
  const _MovieLayout({required this.padding, required this.children});

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, size) {
      if (!Platform.isWindows || size.maxWidth < 1000) {
        return ListView(padding: padding, children: children);
      }
      return Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Expanded(
            flex: 7,
            child: Container(
              color: Colors.black,
              alignment: Alignment.center,
              child: children.first,
            ),
          ),
          const VerticalDivider(width: 1),
          Expanded(
            flex: 3,
            child: ListView(
              padding: padding,
              children: children.skip(1).toList(),
            ),
          ),
        ],
      );
    },
  );
}

class _Notice extends StatelessWidget {
  final String text;
  const _Notice({super.key, required this.text});
  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Padding(
      padding: const EdgeInsets.fromLTRB(20, 12, 20, 0),
      child: Container(
        width: double.infinity,
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
        decoration: BoxDecoration(
          color: scheme.primary.withValues(alpha: .1),
          borderRadius: BorderRadius.circular(12),
        ),
        child: Text(
          text,
          style: TextStyle(color: scheme.primary, fontSize: 13),
        ),
      ),
    );
  }
}

class _Tool extends StatelessWidget {
  final IconData icon;
  final String label;
  final VoidCallback? onTap;
  const _Tool({required this.icon, required this.label, this.onTap});
  @override
  Widget build(BuildContext context) => InkWell(
    borderRadius: BorderRadius.circular(12),
    onTap: onTap,
    child: Padding(
      padding: const EdgeInsets.symmetric(vertical: 10),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 22, color: Theme.of(context).colorScheme.primary),
          const SizedBox(height: 6),
          Text(
            label,
            maxLines: 1,
            style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w500),
          ),
        ],
      ),
    ),
  );
}

class _Synopsis extends StatefulWidget {
  final String text;
  const _Synopsis(this.text);
  @override
  State<_Synopsis> createState() => _SynopsisState();
}

class _SynopsisState extends State<_Synopsis> {
  bool expanded = false;
  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Text(
        widget.text,
        maxLines: expanded ? null : 3,
        overflow: expanded ? null : TextOverflow.ellipsis,
        style: const TextStyle(height: 1.7),
      ),
      if (widget.text.length > 60)
        TextButton(
          onPressed: () => setState(() => expanded = !expanded),
          child: Text(expanded ? '收起' : '展开'),
        ),
    ],
  );
}

class _Fact extends StatelessWidget {
  final String label, value;
  const _Fact(this.label, this.value);
  @override
  Widget build(BuildContext context) => Row(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Text(
        '$label：',
        style: TextStyle(
          fontSize: 13,
          color: Theme.of(context).colorScheme.onSurfaceVariant,
        ),
      ),
      Expanded(
        child: Text(
          value,
          maxLines: 3,
          overflow: TextOverflow.ellipsis,
          style: const TextStyle(fontSize: 13),
        ),
      ),
    ],
  );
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
