import 'dart:math' as math;

import 'package:flutter/foundation.dart' show mapEquals;
import 'package:flutter/material.dart';

import '../data/source_recovery.dart';
import '../domain/models.dart';
import 'theme.dart';

typedef PlaybackSelection = (int line, int episode, bool resume);

/// Keep the original indices for the player and history. The active route wins
/// when multiple providers return the same media for the current episode.
List<PlaybackSelection> playbackSources(Film film, int line, int episode) {
  if (line < 0 || line >= film.lines.length) return const [];
  final current = film.lines[line];
  if (episode < 0 || episode >= current.episodes.length) return const [];
  final result = <PlaybackSelection>[(line, episode, true)];
  for (var i = 0; i < film.lines.length; i++) {
    if (i == line) continue;
    final candidate = film.lines[i];
    final match = recoveryEpisode(current, episode, candidate);
    if (match < 0) continue;
    final media = candidate.episodes[match];
    if (media.url.trim().isEmpty) continue;
    final duplicate = result.any((entry) {
      final other = film.lines[entry.$1];
      final old = other.episodes[entry.$2];
      if (media.url != old.url || !mapEquals(media.headers, old.headers)) {
        return false;
      }
      // Different parsers can turn the same opaque ID into different URLs.
      return (candidate.metadata['siteId'] != null &&
              other.metadata['siteId'] != null) ||
          mapEquals(candidate.metadata, other.metadata);
    });
    if (!duplicate) result.add((i, match, true));
  }
  return result;
}

Future<PlaybackSelection?> showPlaybackPicker({
  required BuildContext context,
  required Film film,
  required int line,
  required int episode,
  required bool fullscreen,
  bool chooseSource = false,
}) {
  Widget picker(BuildContext context) => PlaybackPicker(
    film: film,
    line: line,
    episode: episode,
    chooseSource: chooseSource,
    onSelected: (selection) => Navigator.of(context).pop(selection),
  );

  if (!fullscreen) {
    return showModalBottomSheet<PlaybackSelection>(
      context: context,
      isScrollControlled: true,
      builder: (context) => SafeArea(
        child: SizedBox(
          height: chooseSource ? null : MediaQuery.sizeOf(context).height * .78,
          child: picker(context),
        ),
      ),
    );
  }
  final panelTheme = buildTheme(Brightness.dark);
  return showGeneralDialog<PlaybackSelection>(
    context: context,
    barrierDismissible: true,
    barrierLabel: MaterialLocalizations.of(context).modalBarrierDismissLabel,
    barrierColor:
        Theme.of(context).bottomSheetTheme.modalBarrierColor ?? Colors.black54,
    transitionDuration: const Duration(milliseconds: 200),
    pageBuilder: (context, animation, secondaryAnimation) => Align(
      alignment: Alignment.centerRight,
      child: SizedBox(
        key: const ValueKey('player-right-panel'),
        width: math.min(360, MediaQuery.sizeOf(context).width),
        height: double.infinity,
        child: Theme(
          data: panelTheme,
          child: Material(
            color: panelTheme.colorScheme.surface,
            child: SafeArea(child: picker(context)),
          ),
        ),
      ),
    ),
    transitionBuilder: (context, animation, secondaryAnimation, child) =>
        SlideTransition(
          position: Tween<Offset>(
            begin: const Offset(1, 0),
            end: Offset.zero,
          ).animate(animation),
          child: child,
        ),
  );
}

class PlaybackPicker extends StatefulWidget {
  final Film film;
  final int line, episode;
  final bool chooseSource;
  final ValueChanged<PlaybackSelection> onSelected;

  const PlaybackPicker({
    super.key,
    required this.film,
    required this.line,
    required this.episode,
    required this.chooseSource,
    required this.onSelected,
  });

  @override
  State<PlaybackPicker> createState() => _PlaybackPickerState();
}

class _PlaybackPickerState extends State<PlaybackPicker> {
  bool reversed = false;

  @override
  Widget build(BuildContext context) =>
      widget.chooseSource ? _sources(context) : _episodes(context);

  Widget _sources(BuildContext context) {
    final sources = playbackSources(widget.film, widget.line, widget.episode);
    return ConstrainedBox(
      constraints: BoxConstraints(
        maxHeight:
            MediaQuery.sizeOf(context).height *
            (MediaQuery.orientationOf(context) == Orientation.landscape
                ? 1
                : .78),
      ),
      child: ListView.separated(
        key: const ValueKey('player-source-list'),
        shrinkWrap: true,
        padding: const EdgeInsets.all(16),
        itemCount: sources.length + 1,
        separatorBuilder: (context, index) => index == 1
            ? Padding(
                padding: const EdgeInsets.only(top: 18, bottom: 8),
                child: Text(
                  '备用线路',
                  style: Theme.of(context).textTheme.titleSmall,
                ),
              )
            : const SizedBox(height: 8),
        itemBuilder: (context, index) {
          if (index == 0) {
            return Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Text(
                '当前线路',
                style: Theme.of(context).textTheme.titleMedium,
              ),
            );
          }
          final selection = sources[index - 1];
          final line = selection.$1;
          final source = widget.film.lines[line];
          return ChoiceChip(
            key: ValueKey('player-source-$line'),
            selected: line == widget.line,
            label: SizedBox(
              width: double.infinity,
              child: Row(
                children: [
                  Expanded(
                    child: Text(
                      source.name,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ),
                  const SizedBox(width: 8),
                  Text('${source.episodes.length}集'),
                ],
              ),
            ),
            onSelected: (_) => widget.onSelected(selection),
          );
        },
      ),
    );
  }

  Widget _episodes(BuildContext context) {
    final episodes = widget.film.lines[widget.line].episodes;
    return Column(
      key: const ValueKey('player-episode-panel'),
      children: [
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
          child: Row(
            children: [
              Expanded(
                child: Text(
                  '选集',
                  style: Theme.of(context).textTheme.titleMedium,
                ),
              ),
              if (widget.episode > 0)
                IconButton(
                  tooltip: '上一集',
                  onPressed: () => widget.onSelected((
                    widget.line,
                    widget.episode - 1,
                    false,
                  )),
                  icon: const Icon(Icons.skip_previous),
                ),
              IconButton(
                tooltip: reversed ? '倒序' : '正序',
                onPressed: () => setState(() => reversed = !reversed),
                icon: Icon(
                  reversed ? Icons.arrow_upward : Icons.arrow_downward,
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 16),
        Expanded(
          child: ListView.separated(
            key: const ValueKey('player-episode-list'),
            padding: const EdgeInsets.symmetric(horizontal: 16),
            itemCount: episodes.length,
            separatorBuilder: (_, _) => const SizedBox(height: 8),
            itemBuilder: (context, index) {
              final episode = reversed ? episodes.length - index - 1 : index;
              final selected = episode == widget.episode;
              return SizedBox(
                height: 50,
                child: ChoiceChip(
                  key: ValueKey('player-episode-$episode'),
                  selected: selected,
                  showCheckmark: false,
                  label: SizedBox(
                    width: double.infinity,
                    child: Row(
                      children: [
                        Expanded(
                          child: Text(
                            episodes[episode].name,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                        if (selected) ...[
                          const SizedBox(width: 8),
                          const Icon(Icons.graphic_eq, size: 16),
                        ],
                      ],
                    ),
                  ),
                  onSelected: (_) =>
                      widget.onSelected((widget.line, episode, false)),
                ),
              );
            },
          ),
        ),
      ],
    );
  }
}
