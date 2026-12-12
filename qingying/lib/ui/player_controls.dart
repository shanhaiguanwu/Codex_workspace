import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'dart:io';

import 'package:media_kit/media_kit.dart';

import '../platform/native_bridge.dart';
import 'theme.dart';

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
  final VoidCallback? onNext;
  final VoidCallback? onPictureInPicture, onSleep, onCast, onSkipSegments;
  final VoidCallback? onChooseSource, onToggleDanmaku, onDanmakuSettings;
  final VoidCallback? onSendDanmaku;
  final bool danmakuEnabled;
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
    this.onNext,
    this.onPictureInPicture,
    this.onSleep,
    this.onCast,
    this.onSkipSegments,
    this.onChooseSource,
    this.onToggleDanmaku,
    this.onDanmakuSettings,
    this.onSendDanmaku,
    this.danmakuEnabled = false,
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
    if (Platform.isWindows) {
      volume = widget.player.state.volume / 100;
      return;
    }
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
      hint = '3x快进中';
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
    if (Platform.isWindows) {
      if (adjustBrightness) {
        _hint('请使用 Windows 系统亮度设置');
      } else {
        widget.player.setVolume(level * 100);
        _hint('音量 ${(level * 100).round()}%');
      }
      return;
    }
    setState(
      () =>
          hint = '${adjustBrightness ? '亮度' : '音量'} ${(level * 100).round()}%',
    );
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
        return Focus(
          autofocus: Platform.isWindows,
          onKeyEvent: (_, event) {
            if (!Platform.isWindows || locked || event is! KeyDownEvent) {
              return KeyEventResult.ignored;
            }
            final key = event.logicalKey;
            if (key == LogicalKeyboardKey.space) {
              _togglePlaying();
            } else if (key == LogicalKeyboardKey.keyF) {
              widget.onFullscreen();
            } else if (key == LogicalKeyboardKey.escape && widget.fullscreen) {
              Navigator.of(context).maybePop();
            } else if (widget.allowSeeking &&
                (key == LogicalKeyboardKey.arrowLeft ||
                    key == LogicalKeyboardKey.arrowRight)) {
              final milliseconds =
                  (position.inMilliseconds +
                          (key == LogicalKeyboardKey.arrowRight
                              ? 10000
                              : -10000))
                      .clamp(0, duration.inMilliseconds);
              widget.onSeek(Duration(milliseconds: milliseconds));
            } else if (key == LogicalKeyboardKey.arrowUp ||
                key == LogicalKeyboardKey.arrowDown) {
              widget.player.setVolume(
                (widget.player.state.volume +
                        (key == LogicalKeyboardKey.arrowUp ? 5 : -5))
                    .clamp(0, 100),
              );
            } else {
              return KeyEventResult.ignored;
            }
            _show();
            return KeyEventResult.handled;
          },
          child: MouseRegion(
            onHover: Platform.isWindows ? (_) => _show() : null,
            child: GestureDetector(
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
                          d.localPosition.dx < constraints.maxWidth / 2;
                      initialLevel = adjustBrightness ? brightness : volume;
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
                  if (shown && !locked && widget.fullscreen)
                    Positioned(
                      key: const ValueKey('player-top-bar'),
                      top: 2,
                      left: 8,
                      right: 8,
                      child: Theme(
                        data: buildTheme(Brightness.dark),
                        child: _topBar(),
                      ),
                    ),
                  if (shown && (widget.fullscreen || locked))
                    Positioned(
                      key: const ValueKey('player-lock-position'),
                      left: 8,
                      top: 0,
                      bottom: 0,
                      child: Center(
                        child: _icon(
                          locked ? '解锁触控' : '锁定触控',
                          locked ? Icons.lock : Icons.lock_open,
                          () {
                            widget.presentation.lock(!locked);
                            _show();
                          },
                        ),
                      ),
                    ),
                  if (widget.player.state.buffering && !holding)
                    const Center(
                      child: IgnorePointer(
                        child: CircularProgressIndicator(color: Colors.white),
                      ),
                    ),
                  if (hint != null)
                    if (holding)
                      Positioned(
                        key: const ValueKey('player-hold-position'),
                        top: constraints.maxHeight >= 128 ? 64 : 8,
                        left: 0,
                        right: 0,
                        child: Center(child: _hintBox(temporarySpeed: true)),
                      )
                    else
                      Center(child: _hintBox()),
                  if (shown && !locked)
                    Positioned(
                      left: 8,
                      right: 8,
                      bottom: 0,
                      child: Theme(
                        data: buildTheme(Brightness.dark),
                        child: widget.fullscreen
                            ? _fullBottomBar(constraints.maxWidth - 16)
                            : _compactBottomBar(),
                      ),
                    ),
                ],
              ),
            ),
          ),
        );
      },
    ),
  );

  Widget _hintBox({bool temporarySpeed = false}) => IgnorePointer(
    child: DecoratedBox(
      key: temporarySpeed ? const ValueKey('player-hold-hint') : null,
      decoration: BoxDecoration(
        color: temporarySpeed ? Colors.black26 : Colors.black87,
        borderRadius: BorderRadius.circular(8),
      ),
      child: Padding(
        padding: temporarySpeed
            ? const EdgeInsets.symmetric(horizontal: 20, vertical: 12)
            : const EdgeInsets.all(12),
        child: Text(
          hint!,
          style: const TextStyle(color: Colors.white, fontSize: 14),
        ),
      ),
    ),
  );

  Widget _icon(String tooltip, IconData icon, VoidCallback? onPressed) =>
      IconButton(
        tooltip: tooltip,
        onPressed: onPressed,
        color: Colors.white,
        disabledColor: Colors.white38,
        icon: Icon(icon),
        iconSize: 22,
        visualDensity: VisualDensity.compact,
      );

  Widget _playButton() => _icon(
    widget.player.state.playing ? '暂停播放' : '继续播放',
    widget.player.state.playing
        ? Icons.pause_circle_outline
        : Icons.play_circle_outline,
    _togglePlaying,
  );

  Widget _fitButton() => PopupMenuButton<VideoFitMode>(
    tooltip: '画面比例',
    onOpened: () => hideTimer?.cancel(),
    onCanceled: _hideLater,
    initialValue: widget.presentation.fit,
    onSelected: (value) {
      widget.presentation.layout(value);
      _show();
    },
    itemBuilder: (_) => VideoFitMode.values
        .map((mode) => PopupMenuItem(value: mode, child: Text(mode.label)))
        .toList(),
    icon: const Icon(Icons.aspect_ratio, size: 22),
    padding: const EdgeInsets.all(8),
  );

  Widget _speedButton() => PopupMenuButton<double>(
    tooltip: '播放器倍速',
    onOpened: () => hideTimer?.cancel(),
    onCanceled: _hideLater,
    initialValue: widget.presentation.rate,
    onSelected: (value) {
      widget.presentation.speed(value);
      widget.player.setRate(value);
      _show();
    },
    itemBuilder: (_) => [
      .5,
      .75,
      1.0,
      1.25,
      1.5,
      2.0,
      3.0,
    ].map((rate) => PopupMenuItem(value: rate, child: Text('$rate×'))).toList(),
    child: Padding(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
      child: const Text(
        '倍速',
        style: TextStyle(color: Colors.white, fontSize: 12),
      ),
    ),
  );

  Widget _label(String label, String tooltip, VoidCallback? onPressed) =>
      TextButton(
        onPressed: onPressed,
        style: TextButton.styleFrom(
          foregroundColor: Colors.white,
          disabledForegroundColor: Colors.white38,
          minimumSize: const Size(48, 38),
          padding: const EdgeInsets.symmetric(horizontal: 10),
          textStyle: const TextStyle(fontSize: 12),
        ),
        child: Tooltip(message: tooltip, child: Text(label)),
      );

  Widget _topBar() => Row(
    children: [
      _icon('退出全屏播放', Icons.arrow_back, widget.onFullscreen),
      Expanded(
        child: Text(
          widget.title,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: const TextStyle(color: Colors.white, fontSize: 12),
        ),
      ),
      _icon('小窗播放', Icons.picture_in_picture_alt, widget.onPictureInPicture),
      _icon('定时停止', Icons.bedtime_outlined, widget.onSleep),
      _fitButton(),
      _icon('投屏', Icons.cast, widget.onCast),
    ],
  );

  Widget _progress({bool full = false}) => Row(
    key: full ? const ValueKey('player-full-progress-row') : null,
    children: [
      if (full) const SizedBox(width: 16),
      Text(
        _time(preview ?? position),
        style: const TextStyle(color: Colors.white, fontSize: 11),
      ),
      if (full) const SizedBox(width: 16),
      Expanded(
        child: SizedBox(
          height: 26,
          child: Slider(
            key: const ValueKey('player-progress'),
            padding: full ? EdgeInsets.zero : null,
            min: 0,
            max: duration.inMilliseconds > 0
                ? duration.inMilliseconds.toDouble()
                : 1,
            value: (preview ?? position).inMilliseconds.toDouble().clamp(
              0,
              duration.inMilliseconds > 0
                  ? duration.inMilliseconds.toDouble()
                  : 1,
            ),
            onChangeStart: !widget.allowSeeking || duration == Duration.zero
                ? null
                : (_) {
                    sliderActive = true;
                    hideTimer?.cancel();
                  },
            onChanged: !widget.allowSeeking || duration == Duration.zero
                ? null
                : (value) => setState(
                    () => preview = Duration(milliseconds: value.round()),
                  ),
            onChangeEnd: !widget.allowSeeking || duration == Duration.zero
                ? null
                : (value) {
                    sliderActive = false;
                    widget.onSeek(Duration(milliseconds: value.round()));
                    setState(() => preview = null);
                    _hideLater();
                  },
          ),
        ),
      ),
      if (full) const SizedBox(width: 16),
      Text(
        _time(duration),
        style: const TextStyle(color: Colors.white, fontSize: 11),
      ),
      if (full) const SizedBox(width: 12),
    ],
  );

  Widget _compactBottomBar() => SizedBox(
    key: const ValueKey('player-compact-bar'),
    height: 40,
    child: Row(
      children: [
        _playButton(),
        Expanded(child: _progress()),
        _icon('全屏播放', Icons.fullscreen, widget.onFullscreen),
      ],
    ),
  );

  Widget _danmakuBar() => Row(
    key: const ValueKey('player-danmaku-bar'),
    children: [
      _icon(
        widget.danmakuEnabled ? '关闭弹幕' : '开启弹幕',
        widget.danmakuEnabled ? Icons.subtitles : Icons.subtitles_off_outlined,
        widget.onToggleDanmaku,
      ),
      if (widget.danmakuEnabled) ...[
        _icon('弹幕设置', Icons.tune, widget.onDanmakuSettings),
        Expanded(
          child: TextButton(
            key: const ValueKey('player-danmaku-entry'),
            onPressed: widget.onSendDanmaku,
            style: TextButton.styleFrom(
              foregroundColor: Colors.white70,
              disabledForegroundColor: Colors.white38,
              alignment: Alignment.centerLeft,
              padding: const EdgeInsets.symmetric(horizontal: 16),
              textStyle: const TextStyle(fontSize: 12),
            ),
            child: const Tooltip(
              message: '发弹幕',
              child: Text(
                '说点什么吧...',
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
              ),
            ),
          ),
        ),
      ] else
        const Spacer(),
    ],
  );

  Widget _fullBottomBar(double width) {
    // Keep the recovered row order on narrow landscape windows, too. Scrolling
    // is only a fallback when the minimum usable controls cannot fit.
    final minimumWidth = 560 * MediaQuery.textScalerOf(context).scale(1);
    final rowWidth = width.clamp(minimumWidth, double.infinity);
    return Column(
      key: const ValueKey('player-full-bottom-bar'),
      mainAxisSize: MainAxisSize.min,
      children: [
        _progress(full: true),
        const SizedBox(height: 12),
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: SizedBox(
            width: rowWidth,
            height: 40,
            child: Row(
              key: const ValueKey('player-full-actions'),
              children: [
                _playButton(),
                _icon('下一集', Icons.skip_next, widget.onNext),
                if (widget.onToggleDanmaku != null)
                  Expanded(child: _danmakuBar())
                else
                  const Spacer(),
                _label('片头/尾', '跳过片头片尾', widget.onSkipSegments),
                _speedButton(),
                if (widget.onChooseSource != null)
                  _label('播放源', '切换播放源', widget.onChooseSource),
                _label('选集', '选集', widget.onChoose),
              ],
            ),
          ),
        ),
      ],
    );
  }
}
