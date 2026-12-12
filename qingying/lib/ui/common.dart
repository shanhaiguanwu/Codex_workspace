import 'package:flutter/material.dart';

import '../domain/models.dart';
import 'theme.dart';

void message(BuildContext context, String text) {
  ScaffoldMessenger.of(context).showSnackBar(
    SnackBar(content: Text(text), behavior: SnackBarBehavior.floating),
  );
}

/// Wait for the outgoing route to remove its TextFields before callers dispose controllers.
Future<T?> showSettledDialog<T>({
  required BuildContext context,
  required WidgetBuilder builder,
}) async {
  final route = DialogRoute<T>(context: context, builder: builder);
  final value = await Navigator.of(context).push<T>(route);
  await route.completed;
  return value;
}

String readableError(Object error) {
  final s = error.toString();
  if (s.contains('SocketException') || s.contains('connection error')) {
    return '连接失败，请检查网络和片源地址';
  }
  if (s.contains('timeout')) return '请求超时，请稍后重试';
  return s
      .replaceFirst('FormatException: ', '')
      .replaceFirst('Exception: ', '');
}

String clock(Duration d) {
  String two(int n) => n.toString().padLeft(2, '0');
  return '${d.inHours > 0 ? '${two(d.inHours)}:' : ''}${two(d.inMinutes % 60)}:${two(d.inSeconds % 60)}';
}

/// 首页、搜索和片库共用的影片网格，列数随可用宽度变化。
SliverGridDelegate filmGrid(double width) {
  final count = (width / 118).round().clamp(2, 6);
  final tile = (width - 14 * (count - 1)) / count;
  return SliverGridDelegateWithFixedCrossAxisCount(
    crossAxisCount: count,
    crossAxisSpacing: 14,
    mainAxisSpacing: 18,
    childAspectRatio: tile / (tile * 1.5 + 50),
  );
}

class BrandMark extends StatelessWidget {
  final double size;
  const BrandMark({super.key, this.size = 40});
  @override
  Widget build(BuildContext context) => Container(
    width: size,
    height: size,
    decoration: BoxDecoration(
      gradient: brandGradient,
      borderRadius: BorderRadius.circular(size * .3),
    ),
    child: Icon(Icons.play_arrow_rounded, color: Colors.white, size: size * .7),
  );
}

class EmptyView extends StatelessWidget {
  final String title, description;
  final IconData icon;
  final Widget? action;
  const EmptyView({
    super.key,
    required this.title,
    this.description = '',
    this.icon = Icons.movie_filter_outlined,
    this.action,
  });
  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 88,
              height: 88,
              decoration: BoxDecoration(
                color: scheme.primary.withValues(alpha: .1),
                shape: BoxShape.circle,
              ),
              child: Icon(icon, size: 40, color: scheme.primary),
            ),
            const SizedBox(height: 20),
            Text(
              title,
              style: Theme.of(
                context,
              ).textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w700),
              textAlign: TextAlign.center,
            ),
            if (description.isNotEmpty) ...[
              const SizedBox(height: 8),
              Text(
                description,
                textAlign: TextAlign.center,
                style: TextStyle(color: scheme.onSurfaceVariant, height: 1.6),
              ),
            ],
            if (action != null) ...[const SizedBox(height: 24), action!],
          ],
        ),
      ),
    );
  }
}

class Poster extends StatelessWidget {
  final Film film;
  final double? width;
  const Poster(this.film, {super.key, this.width});
  @override
  Widget build(BuildContext context) {
    // 列表里的缩略图只保留底色或封面，不叠标题、备注和评分。
    final small = width != null && width! < 80;
    return ClipRRect(
      borderRadius: BorderRadius.circular(16),
      child: AspectRatio(
        aspectRatio: 2 / 3,
        child: Stack(
          fit: StackFit.expand,
          children: [
            DecoratedBox(
              decoration: const BoxDecoration(gradient: brandGradient),
              child: small
                  ? const SizedBox.shrink()
                  : Center(
                      child: Padding(
                        padding: const EdgeInsets.all(14),
                        child: Text(
                          film.title,
                          textAlign: TextAlign.center,
                          maxLines: 4,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            fontSize: 20,
                            fontWeight: FontWeight.w700,
                            color: Colors.white,
                            height: 1.3,
                          ),
                        ),
                      ),
                    ),
            ),
            if (film.poster.startsWith('http'))
              Image.network(
                film.poster,
                fit: BoxFit.cover,
                frameBuilder:
                    (context, child, frame, wasSynchronouslyLoaded) =>
                        wasSynchronouslyLoaded
                        ? child
                        : AnimatedOpacity(
                            opacity: frame == null ? 0 : 1,
                            duration: const Duration(milliseconds: 240),
                            child: child,
                          ),
                errorBuilder: (_, error, stack) => const SizedBox.shrink(),
              ),
            if (!small) ...[
              Positioned(
                bottom: 0,
                left: 0,
                right: 0,
                child: Container(
                  padding: const EdgeInsets.fromLTRB(10, 28, 10, 10),
                  decoration: BoxDecoration(
                    gradient: LinearGradient(
                      begin: Alignment.topCenter,
                      end: Alignment.bottomCenter,
                      colors: [
                        Colors.transparent,
                        Colors.black.withValues(alpha: .7),
                      ],
                    ),
                  ),
                  child: Text(
                    film.remarks.isEmpty ? film.genre : film.remarks,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      color: Colors.white,
                      fontSize: 11,
                      fontWeight: FontWeight.w500,
                    ),
                  ),
                ),
              ),
              if (film.score.isNotEmpty && film.score != '0.0')
                Positioned(
                  right: 8,
                  top: 8,
                  child: Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 7,
                      vertical: 3,
                    ),
                    decoration: BoxDecoration(
                      color: Colors.black.withValues(alpha: .6),
                      borderRadius: BorderRadius.circular(8),
                    ),
                    child: Text(
                      film.score,
                      style: const TextStyle(
                        color: Color(0xFFFFD166),
                        fontWeight: FontWeight.bold,
                        fontSize: 12,
                      ),
                    ),
                  ),
                ),
            ],
          ],
        ),
      ),
    );
  }
}

class FilmTile extends StatelessWidget {
  final Film film;
  final VoidCallback onTap;
  const FilmTile(this.film, {super.key, required this.onTap});
  @override
  Widget build(BuildContext context) => InkWell(
    borderRadius: BorderRadius.circular(16),
    onTap: onTap,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Expanded(child: Poster(film)),
        const SizedBox(height: 8),
        Text(
          film.title,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 14),
        ),
        const SizedBox(height: 2),
        Text(
          [film.year, film.area].where((x) => x.isNotEmpty).join(' · '),
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: TextStyle(
            fontSize: 12,
            color: Theme.of(context).colorScheme.onSurfaceVariant,
          ),
        ),
      ],
    ),
  );
}

/// 加载影片网格时的占位，切换分类不再整页转圈再突然出现内容。
class SkeletonTile extends StatefulWidget {
  const SkeletonTile({super.key});
  @override
  State<SkeletonTile> createState() => _SkeletonTileState();
}

class _SkeletonTileState extends State<SkeletonTile>
    with SingleTickerProviderStateMixin {
  late final AnimationController controller = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 900),
  )..repeat(reverse: true);

  @override
  void dispose() {
    controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final color = Theme.of(context).colorScheme.surfaceContainerHighest;
    Widget block(double? width, double? height, double radius) => Container(
      width: width,
      height: height,
      decoration: BoxDecoration(
        color: color,
        borderRadius: BorderRadius.circular(radius),
      ),
    );
    return FadeTransition(
      opacity: Tween<double>(begin: .45, end: .9).animate(controller),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Expanded(child: block(null, null, 16)),
          const SizedBox(height: 10),
          block(96, 14, 7),
          const SizedBox(height: 8),
          block(64, 11, 6),
        ],
      ),
    );
  }
}
