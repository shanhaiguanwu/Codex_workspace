import 'package:flutter/material.dart';

import '../domain/social.dart';

class DanmakuOverlay extends StatelessWidget {
  final List<DanmakuItem> items;
  final Stream<Duration> position;
  final Duration initial;
  const DanmakuOverlay({
    super.key,
    required this.items,
    required this.position,
    this.initial = Duration.zero,
  });
  @override
  Widget build(BuildContext context) => IgnorePointer(
    child: ClipRect(
      child: StreamBuilder<Duration>(
        stream: position,
        initialData: initial,
        builder: (context, snapshot) {
          final now = (snapshot.data ?? Duration.zero).inMilliseconds / 1000;
          final active = items
              .asMap()
              .entries
              .where((e) => now >= e.value.seconds && now < e.value.seconds + 8)
              .take(8)
              .toList();
          return LayoutBuilder(
            builder: (context, size) => Stack(
              children: [
                for (final e in active)
                  _entry(
                    context,
                    size.maxWidth,
                    size.maxHeight,
                    e.key,
                    e.value,
                    now,
                  ),
              ],
            ),
          );
        },
      ),
    ),
  );
  Widget _entry(
    BuildContext context,
    double width,
    double height,
    int index,
    DanmakuItem item,
    double now,
  ) {
    final style = TextStyle(
      color: Color(item.color),
      fontSize: 16,
      fontWeight: FontWeight.w600,
      shadows: const [
        Shadow(color: Colors.black, blurRadius: 2, offset: Offset(1, 1)),
      ],
    );
    final painter = TextPainter(
      text: TextSpan(text: item.text, style: style),
      textDirection: Directionality.of(context),
      maxLines: 1,
    )..layout();
    final travel = width + painter.width;
    final lanes = (height / 30).floor().clamp(1, 6);
    final left = width - travel * (now - item.seconds) / 8;
    return AnimatedPositioned(
      key: ValueKey('$index:${item.id}'),
      duration: const Duration(milliseconds: 160),
      curve: Curves.linear,
      left: left,
      top: 8 + (index % lanes) * 26.0,
      child: Text(item.text, style: style, maxLines: 1, softWrap: false),
    );
  }
}
