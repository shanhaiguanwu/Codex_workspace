import 'dart:async';

import 'package:flutter/material.dart';
import 'package:media_kit/media_kit.dart';

import '../platform/native_bridge.dart';

enum VideoFitMode { original, wide, classic, cover, stretch }

extension VideoFitDescription on VideoFitMode {
  String get label => switch (this) {
    VideoFitMode.original => '自适应',
    VideoFitMode.wide => '16:9',
    VideoFitMode.classic => '4:3',
    VideoFitMode.cover => '铺满裁剪',
    VideoFitMode.stretch => '拉伸铺满',
  };
  double? get aspectRatio => switch (this) {
    VideoFitMode.wide => 16 / 9,
    VideoFitMode.classic => 4 / 3,
    _ => null,
  };
  BoxFit get fit => switch (this) {
    VideoFitMode.cover => BoxFit.cover,
    VideoFitMode.stretch => BoxFit.fill,
    _ => BoxFit.contain,
  };
}

class PlaybackPresentation extends ChangeNotifier {
  bool locked = false;
  double rate = 1;
  VideoFitMode fit = VideoFitMode.original;
  void lock(bool value) {
    locked = value;
    notifyListeners();
  }

  void speed(double value) {
    rate = value;
    notifyListeners();
  }

  void layout(VideoFitMode value) {
    fit = value;
    notifyListeners();
  }

  void refresh() => notifyListeners();
}

class PlayerControls extends StatefulWidget {
  final Player player;
  final PlaybackPresentation presentation;
  final String title;
  final bool fullscreen, allowSeeking;
  final VoidCallback onFullscreen, onChoose;
  final VoidCallback? onPrevious, onNext;
  final ValueChanged<Duration> onSeek;
  final ValueChanged<bool> onPlaying;
  const PlayerControls({
    super.key,
    required this.player,
    required this.presentation,
    required this.title,
    required this.fullscreen,
    required this.onFullscreen,
    required this.onChoose,
    required this.onSeek,
    required this.onPlaying,
    this.onPrevious,
    this.onNext,
    this.allowSeeking = true,
  });
  @override
  State<PlayerControls> createState() => _PlayerControlsState();
}

class _PlayerControlsState extends State<PlayerControls> {
  final subscriptions = <StreamSubscription>[];
  Timer? hideTimer, hintTimer;
  bool visible = true, holding = false, sliderActive = false;
  String? hint;
  Duration position = Duration.zero, duration = Duration.zero;
  Duration? preview;
  double brightness = .5, volume = .5, dragX = 0, dragY = 0, initialLevel = .5;
  Duration dragPosition = Duration.zero;
  bool adjustBrightness = false;

  @override
  void initState() {
    super.initState();
    position = widget.player.state.position;
    duration = widget.player.state.duration;
    subscriptions.add(
      widget.player.stream.position.listen((value) {
        if (mounted) setState(() => position = value);
      }),
    );
    subscriptions.add(
      widget.player.stream.duration.listen((value) {
        if (mounted) setState(() => duration = value);
      }),
    );
    subscriptions.add(
      widget.player.stream.playing.listen((_) {
        if (mounted) setState(() {});
      }),
    );
    subscriptions.add(
      widget.player.stream.buffering.listen((_) {
        if (mounted) setState(() {});
      }),
    );
    _levels();
    _hideLater();
  }

  Future<void> _levels() async {
    try {
      final values = await NativeBridge.invoke<Map>('mediaLevels');
      if (mounted && values != null) {
        brightness = (values['brightness'] as num).toDouble().clamp(.01, 1);
        volume = (values['volume'] as num).toDouble().clamp(0, 1);
      }
    } catch (_) {}
  }

  void _hideLater() {
    hideTimer?.cancel();
    hideTimer = Timer(const Duration(seconds: 4), () {
      if (mounted && !holding && !sliderActive) setState(() => visible = false);
    });
  }

  void _show() {
    setState(() => visible = true);
    _hideLater();
  }

  void _hint(String value) {
    hintTimer?.cancel();
    setState(() => hint = value);
    hintTimer = Timer(const Duration(milliseconds: 900), () {
      if (mounted && !holding) setState(() => hint = null);
    });
  }

  void _hold() {
    if (widget.presentation.locked) return;
    holding = true;
    hideTimer?.cancel();
    setState(() {
      hint = '3.0× 临时倍速';
      visible = false;
    });
    unawaited(widget.player.setRate(3));
  }

  void _release() {
    if (!holding) return;
    holding = false;
    unawaited(widget.player.setRate(widget.presentation.rate));
    if (mounted) {
      setState(() => hint = null);
      _hideLater();
    }
  }

  void _togglePlaying() {
    final play = !widget.player.state.playing;
    widget.onPlaying(play);
    if (play) {
      widget.player.play();
    } else {
      widget.player.pause();
    }
    _show();
  }

  String _time(Duration value) {
    final seconds = value.inSeconds.clamp(0, 1 << 31);
    final minutes = seconds ~/ 60;
    return '${minutes.toString().padLeft(2, '0')}:${(seconds % 60).toString().padLeft(2, '0')}';
  }

  void _seekDrag(DragUpdateDetails details, double width) {
    if (!widget.allowSeeking || duration.inMilliseconds <= 0) return;
    dragX += details.primaryDelta ?? 0;
    final span = duration.inMilliseconds.clamp(30000, 180000);
    final target = (dragPosition.inMilliseconds + dragX / width * span)
        .round()
        .clamp(0, (duration.inMilliseconds - 300).clamp(0, 1 << 53));
    setState(() {
      preview = Duration(milliseconds: target);
      hint = '快进 / 快退  ${_time(preview!)}';
    });
  }

  void _seekEnd() {
    final target = preview;
    setState(() {
      preview = null;
      hint = null;
    });
    if (target != null) widget.onSeek(target);
    _hideLater();
  }

  void _levelDrag(DragUpdateDetails details, double height) {
    dragY += details.primaryDelta ?? 0;
    final level = (initialLevel - dragY / height).clamp(
      adjustBrightness ? .01 : 0.0,
      1.0,
    );
    if (adjustBrightness) {
      brightness = level;
    } else {
      volume = level;
    }
    setState(
      () =>
          hint = '${adjustBrightness ? '亮度' : '音量'} ${(level * 100).round()}%',
    );
    if (NativeBridge.isWindows) {
      unawaited(widget.player.setVolume(level * 100));
      return;
    }
    unawaited(
      NativeBridge.invoke<void>(adjustBrightness ? 'brightness' : 'volume', {
        'value': level,
      }).catchError((Object _) {
        if (mounted) _hint('当前设备无法调节${adjustBrightness ? '亮度' : '音量'}');
      }),
    );
  }

  @override
  void dispose() {
    if (holding) {
      holding = false;
      unawaited(widget.player.setRate(widget.presentation.rate));
    }
    hideTimer?.cancel();
    hintTimer?.cancel();
    for (final subscription in subscriptions) {
      subscription.cancel();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
    animation: widget.presentation,
    builder: (context, _) => LayoutBuilder(
      builder: (context, constraints) {
        final locked = widget.presentation.locked;
        final shown = visible && !holding;
        return GestureDetector(
          key: const ValueKey('player-gesture-surface'),
          behavior: HitTestBehavior.opaque,
          onTap: () {
            setState(() => visible = !visible);
            _hideLater();
          },
          onDoubleTap: locked ? null : _togglePlaying,
          onLongPressStart: locked ? null : (_) => _hold(),
          onLongPressEnd: locked ? null : (_) => _release(),
          onLongPressCancel: _release,
          onHorizontalDragStart: locked || !widget.allowSeeking
              ? null
              : (_) {
                  hideTimer?.cancel();
                  dragX = 0;
                  dragPosition = position;
                },
          onHorizontalDragUpdate: locked || !widget.allowSeeking
              ? null
              : (d) => _seekDrag(d, constraints.maxWidth),
          onHorizontalDragEnd: locked || !widget.allowSeeking
              ? null
              : (_) => _seekEnd(),
          onHorizontalDragCancel: () {
            setState(() {
              preview = null;
              hint = null;
            });
            _hideLater();
          },
          onVerticalDragStart: locked
              ? null
              : (d) {
                  hideTimer?.cancel();
                  dragY = 0;
                  adjustBrightness =
                      !NativeBridge.isWindows &&
                      d.localPosition.dx < constraints.maxWidth / 2;
                  initialLevel = NativeBridge.isWindows
                      ? widget.player.state.volume / 100
                      : adjustBrightness
                      ? brightness
                      : volume;
                },
          onVerticalDragUpdate: locked
              ? null
              : (d) => _levelDrag(d, constraints.maxHeight),
          onVerticalDragEnd: locked
              ? null
              : (_) {
                  if (hint != null) _hint(hint!);
                  _hideLater();
                },
          onVerticalDragCancel: () {
            setState(() => hint = null);
            _hideLater();
          },
          child: Stack(
            fit: StackFit.expand,
            children: [
              if (shown && !locked)
                const DecoratedBox(
                  decoration: BoxDecoration(
                    gradient: LinearGradient(
                      begin: Alignment.topCenter,
                      end: Alignment.bottomCenter,
                      colors: [
                        Colors.black54,
                        Colors.transparent,
                        Colors.black87,
                      ],
                      stops: [0, .45, 1],
                    ),
                  ),
                ),
              if (shown && !locked)
                Positioned(
                  top: 4,
                  left: 12,
                  right: 48,
                  child: Text(
                    widget.title,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(color: Colors.white, fontSize: 12),
                  ),
                ),
              if (shown || locked)
                Positioned(
                  right: 4,
                  top: 2,
                  child: IconButton(
                    tooltip: locked ? '解锁触控' : '锁定触控',
                    onPressed: () {
                      widget.presentation.lock(!locked);
                      _show();
                    },
                    color: Colors.white,
                    icon: Icon(locked ? Icons.lock : Icons.lock_open),
                    iconSize: 22,
                  ),
                ),
              if (widget.player.state.buffering && !holding)
                const Center(
                  child: IgnorePointer(
                    child: CircularProgressIndicator(color: Colors.white),
                  ),
                ),
              if (shown && !locked && !widget.player.state.buffering)
                Center(
                  child: IconButton(
                    tooltip: widget.player.state.playing ? '暂停播放' : '继续播放',
                    onPressed: _togglePlaying,
                    iconSize: 44,
                    color: Colors.white,
                    icon: Icon(
                      widget.player.state.playing
                          ? Icons.pause_circle_outline
                          : Icons.play_circle_outline,
                    ),
                  ),
                ),
              if (hint != null)
                Center(
                  child: IgnorePointer(
                    child: DecoratedBox(
                      decoration: BoxDecoration(
                        color: Colors.black87,
                        borderRadius: BorderRadius.circular(8),
                      ),
                      child: Padding(
                        padding: const EdgeInsets.all(12),
                        child: Text(
                          hint!,
                          style: const TextStyle(
                            color: Colors.white,
                            fontSize: 14,
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
              if (shown && !locked)
                Positioned(
                  left: 8,
                  right: 8,
                  bottom: 0,
                  child: Theme(
                    data: ThemeData.dark(useMaterial3: true),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Row(
                          children: [
                            Text(
                              _time(preview ?? position),
                              style: const TextStyle(
                                color: Colors.white,
                                fontSize: 11,
                              ),
                            ),
                            Expanded(
                              child: SizedBox(
                                height: 26,
                                child: Slider(
                                  key: const ValueKey('player-progress'),
                                  min: 0,
                                  max: duration.inMilliseconds > 0
                                      ? duration.inMilliseconds.toDouble()
                                      : 1,
                                  value: (preview ?? position).inMilliseconds
                                      .toDouble()
                                      .clamp(
                                        0,
                                        duration.inMilliseconds > 0
                                            ? duration.inMilliseconds.toDouble()
                                            : 1,
                                      ),
                                  onChangeStart:
                                      !widget.allowSeeking ||
                                          duration == Duration.zero
                                      ? null
                                      : (_) {
                                          sliderActive = true;
                                          hideTimer?.cancel();
                                        },
                                  onChanged:
                                      !widget.allowSeeking ||
                                          duration == Duration.zero
                                      ? null
                                      : (v) => setState(
                                          () => preview = Duration(
                                            milliseconds: v.round(),
                                          ),
                                        ),
                                  onChangeEnd:
                                      !widget.allowSeeking ||
                                          duration == Duration.zero
                                      ? null
                                      : (v) {
                                          sliderActive = false;
                                          widget.onSeek(
                                            Duration(milliseconds: v.round()),
                                          );
                                          setState(() => preview = null);
                                          _hideLater();
                                        },
                                ),
                              ),
                            ),
                            Text(
                              _time(duration),
                              style: const TextStyle(
                                color: Colors.white,
                                fontSize: 11,
                              ),
                            ),
                          ],
                        ),
                        SizedBox(
                          height: 38,
                          child: LayoutBuilder(
                            builder: (context, constraints) =>
                                SingleChildScrollView(
                                  scrollDirection: Axis.horizontal,
                                  child: ConstrainedBox(
                                    constraints: BoxConstraints(
                                      minWidth: constraints.maxWidth,
                                    ),
                                    child: Row(
                                      mainAxisSize: MainAxisSize.min,
                                      mainAxisAlignment:
                                          MainAxisAlignment.spaceBetween,
                                      children: [
                                        IconButton(
                                          tooltip: '上一集',
                                          onPressed: widget.onPrevious,
                                          icon: const Icon(Icons.skip_previous),
                                          iconSize: 21,
                                          visualDensity: VisualDensity.compact,
                                        ),
                                        IconButton(
                                          tooltip: '下一集',
                                          onPressed: widget.onNext,
                                          icon: const Icon(Icons.skip_next),
                                          iconSize: 21,
                                          visualDensity: VisualDensity.compact,
                                        ),
                                        PopupMenuButton<double>(
                                          tooltip: '播放器倍速',
                                          onOpened: () => hideTimer?.cancel(),
                                          onCanceled: _hideLater,
                                          initialValue:
                                              widget.presentation.rate,
                                          onSelected: (v) {
                                            widget.presentation.speed(v);
                                            widget.player.setRate(v);
                                            _show();
                                          },
                                          itemBuilder: (_) =>
                                              [
                                                    .5,
                                                    .75,
                                                    1.0,
                                                    1.25,
                                                    1.5,
                                                    2.0,
                                                    3.0,
                                                  ]
                                                  .map(
                                                    (v) => PopupMenuItem(
                                                      value: v,
                                                      child: Text('$v×'),
                                                    ),
                                                  )
                                                  .toList(),
                                          child: Padding(
                                            padding: const EdgeInsets.symmetric(
                                              horizontal: 8,
                                              vertical: 8,
                                            ),
                                            child: Text(
                                              '${widget.presentation.rate}×',
                                              style: const TextStyle(
                                                color: Colors.white,
                                                fontSize: 12,
                                              ),
                                            ),
                                          ),
                                        ),
                                        PopupMenuButton<VideoFitMode>(
                                          tooltip: '画面比例',
                                          onOpened: () => hideTimer?.cancel(),
                                          onCanceled: _hideLater,
                                          initialValue: widget.presentation.fit,
                                          onSelected: (v) {
                                            widget.presentation.layout(v);
                                            _show();
                                          },
                                          itemBuilder: (_) => VideoFitMode
                                              .values
                                              .map(
                                                (v) => PopupMenuItem(
                                                  value: v,
                                                  child: Text(v.label),
                                                ),
                                              )
                                              .toList(),
                                          child: Padding(
                                            padding: const EdgeInsets.symmetric(
                                              horizontal: 8,
                                              vertical: 8,
                                            ),
                                            child: Text(
                                              widget.presentation.fit.label,
                                              style: const TextStyle(
                                                color: Colors.white,
                                                fontSize: 12,
                                              ),
                                            ),
                                          ),
                                        ),
                                        IconButton(
                                          tooltip: '选集 / 切换线路',
                                          onPressed: widget.onChoose,
                                          icon: const Icon(Icons.playlist_play),
                                          iconSize: 22,
                                        ),
                                        IconButton(
                                          tooltip: widget.fullscreen
                                              ? '退出全屏播放'
                                              : '全屏播放',
                                          onPressed: widget.onFullscreen,
                                          icon: Icon(
                                            widget.fullscreen
                                                ? Icons.fullscreen_exit
                                                : Icons.fullscreen,
                                          ),
                                          iconSize: 22,
                                        ),
                                      ],
                                    ),
                                  ),
                                ),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
            ],
          ),
        );
      },
    ),
  );
}
