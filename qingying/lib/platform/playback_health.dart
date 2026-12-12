import 'package:flutter/foundation.dart';

/// A decoder/network log event is not proof that playback has stopped.
class PlaybackHealth extends ChangeNotifier {
  final DateTime Function() clock;
  PlaybackHealth({DateTime Function()? clock}) : clock = clock ?? DateTime.now;
  String? _pending, failure;
  String? _recent;
  DateTime? _errorAt, _advancedAt;
  DateTime? _recentAt;
  DateTime? _bufferingSince;
  Duration _position = Duration.zero, _errorPosition = Duration.zero;
  bool _paused = false;
  bool get hasPendingError => _pending != null;
  bool get hasRecentError =>
      _recentAt != null &&
      clock().difference(_recentAt!) < const Duration(seconds: 30);

  void reset([Duration position = Duration.zero]) {
    _bufferingSince = null;
    _position = position;
    _advancedAt = clock();
    _pending = null;
    _recent = null;
    _recentAt = null;
    _errorAt = null;
    _paused = false;
    _setFailure(null);
  }

  void report(String message) {
    if (message.trim().isEmpty) return;
    // Repeated log messages must not keep extending the observation period.
    _errorAt ??= clock();
    if (_pending == null) _errorPosition = _position;
    _pending = message;
    _recent = message;
    _recentAt = clock();
  }

  void openFailed(String message) {
    _pending = message;
    _setFailure(message);
  }

  void pause(bool value) {
    _bufferingSince = null;
    _paused = value;
    _advancedAt = clock();
  }

  void seeking(Duration target) {
    final paused = _paused;
    reset(target);
    _paused = paused;
  }

  void observe(
    Duration position, {
    bool suspended = false,
    bool completed = false,
    bool buffering = false,
  }) {
    final now = clock();
    if (!buffering ||
        completed ||
        suspended ||
        _paused ||
        position != _position) {
      _bufferingSince = null;
    }
    if (position > _position) {
      _advancedAt = now;
      if ((_pending != null || failure != null) &&
          position > _errorPosition + const Duration(milliseconds: 500)) {
        _pending = null;
        _errorAt = null;
        _setFailure(null);
      }
    }
    _position = position;
    if (completed) {
      _pending = null;
      _recent = null;
      _recentAt = null;
      _errorAt = null;
      _setFailure(null);
      return;
    }
    if (_paused || suspended) {
      _advancedAt = now;
      return;
    }
    if (buffering) {
      final since = _bufferingSince ??= now;
      if (failure == null &&
          now.difference(since) >= const Duration(seconds: 12)) {
        _errorPosition = position;
        _setFailure('线路持续缓冲，正在查找同集备用线路');
        return;
      }
    }
    final diagnostic = _pending ?? (hasRecentError ? _recent : null);
    final diagnosticAt = _errorAt ?? _recentAt;
    if (diagnostic != null &&
        diagnosticAt != null &&
        _advancedAt != null &&
        now.difference(diagnosticAt) >= const Duration(seconds: 3) &&
        now.difference(_advancedAt!) >= const Duration(seconds: 5)) {
      _setFailure(diagnostic);
    }
  }

  void _setFailure(String? value) {
    if (failure == value) return;
    failure = value;
    notifyListeners();
  }
}
