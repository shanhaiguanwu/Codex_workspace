import 'package:flutter/material.dart';

import '../domain/models.dart';

const accent = Color(0xFF78E1B5);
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
  Widget build(BuildContext context) => Center(
    child: Padding(
      padding: const EdgeInsets.all(32),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 52, color: Theme.of(context).colorScheme.primary),
          const SizedBox(height: 20),
          Text(
            title,
            style: Theme.of(context).textTheme.titleLarge,
            textAlign: TextAlign.center,
          ),
          if (description.isNotEmpty) ...[
            const SizedBox(height: 10),
            Text(
              description,
              textAlign: TextAlign.center,
              style: TextStyle(
                color: Theme.of(context).colorScheme.onSurfaceVariant,
                height: 1.6,
              ),
            ),
          ],
          if (action != null) ...[const SizedBox(height: 24), action!],
        ],
      ),
    ),
  );
}

class Poster extends StatelessWidget {
  final Film film;
  final double? width;
  const Poster(this.film, {super.key, this.width});
  @override
  Widget build(BuildContext context) => ClipRRect(
    borderRadius: BorderRadius.circular(14),
    child: AspectRatio(
      aspectRatio: 2 / 3,
      child: Stack(
        fit: StackFit.expand,
        children: [
          DecoratedBox(
            decoration: BoxDecoration(
              gradient: LinearGradient(
                begin: Alignment.topLeft,
                end: Alignment.bottomRight,
                colors: [
                  Color.lerp(
                    const Color(0xFF224F48),
                    const Color(0xFF6D496B),
                    (film.id.hashCode.abs() % 100) / 100,
                  )!,
                  const Color(0xFF111C28),
                ],
              ),
            ),
            child: Center(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Text(
                  film.title,
                  textAlign: TextAlign.center,
                  maxLines: 4,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: 22,
                    fontWeight: FontWeight.w600,
                    color: Colors.white70,
                  ),
                ),
              ),
            ),
          ),
          if (film.poster.startsWith('http'))
            Image.network(
              film.poster,
              fit: BoxFit.cover,
              errorBuilder: (_, error, stack) => const SizedBox.shrink(),
            ),
          Positioned(
            bottom: 0,
            left: 0,
            right: 0,
            child: Container(
              padding: const EdgeInsets.fromLTRB(8, 28, 8, 8),
              decoration: const BoxDecoration(
                gradient: LinearGradient(
                  begin: Alignment.topCenter,
                  end: Alignment.bottomCenter,
                  colors: [Colors.transparent, Colors.black87],
                ),
              ),
              child: Text(
                film.remarks.isEmpty ? film.genre : film.remarks,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(color: Colors.white, fontSize: 11),
              ),
            ),
          ),
          if (film.score.isNotEmpty && film.score != '0.0')
            Positioned(
              right: 7,
              top: 7,
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 3),
                decoration: BoxDecoration(
                  color: Colors.black54,
                  borderRadius: BorderRadius.circular(6),
                ),
                child: Text(
                  film.score,
                  style: const TextStyle(
                    color: accent,
                    fontWeight: FontWeight.bold,
                  ),
                ),
              ),
            ),
        ],
      ),
    ),
  );
}

class FilmTile extends StatelessWidget {
  final Film film;
  final VoidCallback onTap;
  const FilmTile(this.film, {super.key, required this.onTap});
  @override
  Widget build(BuildContext context) => InkWell(
    borderRadius: BorderRadius.circular(14),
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
          style: const TextStyle(fontWeight: FontWeight.w600),
        ),
        Text(
          [film.year, film.area].where((x) => x.isNotEmpty).join(' · '),
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: TextStyle(
            fontSize: 11,
            color: Theme.of(context).colorScheme.onSurfaceVariant,
          ),
        ),
      ],
    ),
  );
}
