import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';

import '../app_state.dart';
import '../domain/models.dart';
import '../data/catalog.dart';
import '../data/direct_catalog.dart';
import '../data/original_catalog.dart';
import '../platform/native_bridge.dart';
import 'movie_page.dart';
import 'common.dart';
import 'account_page.dart';

/// 让首页在从影片页返回时刷新“继续观看”，不必轮询片库。
final routeObserver = RouteObserver<ModalRoute<void>>();

void openFilm(
  BuildContext context,
  AppState app,
  Film film, {
  bool local = false,
}) {
  if (!app.allowsFilm(film)) {
    message(context, '直播已移除，请选择点播影片');
    return;
  }
  Navigator.of(context).push(
    MaterialPageRoute<void>(
      builder: (_) => MoviePage(app: app, initial: film, local: local),
    ),
  );
}

class HomeShell extends StatefulWidget {
  const HomeShell({super.key});
  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  int index = 0;
  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final width = MediaQuery.sizeOf(context).width;
    final wide = width >= 900;
    final content = IndexedStack(
      index: index,
      children: [
        BrowsePage(
          key: ValueKey((
            app.provider,
            switch (app.provider) {
              OriginalProvider p => p.manualRevision,
              _ => 0,
            },
          )),
          app: app,
        ),
        LibraryPage(app: app),
        SettingsPage(app: app),
      ],
    );
    return Scaffold(
      body: SafeArea(
        child: wide
            ? Row(
                children: [
                  NavigationRail(
                    extended: width >= 1200,
                    minExtendedWidth: 200,
                    leading: const Padding(
                      padding: EdgeInsets.symmetric(vertical: 24),
                      child: BrandMark(size: 44),
                    ),
                    selectedIndex: index,
                    onDestinationSelected: (v) => setState(() => index = v),
                    destinations: const [
                      NavigationRailDestination(
                        icon: Icon(Icons.home_outlined),
                        selectedIcon: Icon(Icons.home_rounded),
                        label: Text('首页'),
                      ),
                      NavigationRailDestination(
                        icon: Icon(Icons.video_library_outlined),
                        selectedIcon: Icon(Icons.video_library_rounded),
                        label: Text('片库'),
                      ),
                      NavigationRailDestination(
                        icon: Icon(Icons.person_outline),
                        selectedIcon: Icon(Icons.person_rounded),
                        label: Text('我的'),
                      ),
                    ],
                  ),
                  const VerticalDivider(width: 1),
                  Expanded(child: content),
                ],
              )
            : content,
      ),
      bottomNavigationBar: wide
          ? null
          : NavigationBar(
              selectedIndex: index,
              onDestinationSelected: (v) => setState(() => index = v),
              destinations: const [
                NavigationDestination(
                  icon: Icon(Icons.home_outlined),
                  selectedIcon: Icon(Icons.home_rounded),
                  label: '首页',
                ),
                NavigationDestination(
                  icon: Icon(Icons.video_library_outlined),
                  selectedIcon: Icon(Icons.video_library_rounded),
                  label: '片库',
                ),
                NavigationDestination(
                  icon: Icon(Icons.person_outline),
                  selectedIcon: Icon(Icons.person_rounded),
                  label: '我的',
                ),
              ],
            ),
    );
  }
}

class BrowsePage extends StatefulWidget {
  final AppState app;
  const BrowsePage({super.key, required this.app});
  @override
  State<BrowsePage> createState() => _BrowsePageState();
}

class _BrowsePageState extends State<BrowsePage> with RouteAware {
  List<Category> categories = [];
  List<Film> films = [];
  String category = '';
  Map<String, String> filters = {};
  int requestId = 0;
  String? error;
  bool loading = true, more = false;
  int page = 1, pages = 1;
  Future<List<WatchEntry>>? recent;

  @override
  void initState() {
    super.initState();
    recent = widget.app.library.history(widget.app.sourceId);
    widget.app.library.addListener(_libraryChanged);
    _load();
  }

  void _libraryChanged() {
    // Tab switches keep Home mounted. Invalidate its cached cards on deletes
    // and on the final asynchronous save after the player closes.
    if (ModalRoute.isCurrentOf(context) != false) _refreshRecent();
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final route = ModalRoute.of(context);
    if (route != null) routeObserver.subscribe(this, route);
  }

  @override
  void dispose() {
    widget.app.library.removeListener(_libraryChanged);
    routeObserver.unsubscribe(this);
    super.dispose();
  }

  @override
  void didPopNext() => _refreshRecent();

  void _refreshRecent() {
    setState(() {
      recent = widget.app.library.history(widget.app.sourceId);
    });
  }

  Future<void> _load({bool append = false}) async {
    if (append && (more || loading)) return;
    final current = ++requestId;
    if (append) {
      setState(() => more = true);
    } else {
      setState(() {
        loading = true;
        error = null;
      });
    }
    try {
      final provider = widget.app.provider;
      if (categories.isEmpty) {
        try {
          categories = await provider.categories();
        } catch (_) {}
      }
      final data = await provider.browse(
        category: category,
        page: append ? page + 1 : 1,
        filters: filters,
      );
      if (!mounted || current != requestId) return;
      setState(() {
        final seen = <String>{};
        films = (append ? [...films, ...data.items] : data.items)
            .where((f) => seen.add(f.id))
            .toList();
        page = data.page;
        pages = data.pages;
        loading = false;
        more = false;
      });
    } catch (e) {
      if (mounted && current == requestId) {
        setState(() {
          final currentSource = widget.app.provider;
          final status = currentSource is OriginalProvider
              ? currentSource.lastRecoveryError
              : null;
          error = status == null
              ? readableError(e)
              : '片源暂时不可用。$status。\n可前往“我的”检查或导入片源更新。';
          loading = false;
          more = false;
        });
      }
    }
  }

  Future<void> _filter(String key, List<String> values) async {
    final value = await showModalBottomSheet<String>(
      context: context,
      isScrollControlled: true,
      builder: (context) => SafeArea(
        child: SingleChildScrollView(
          child: Padding(
            padding: const EdgeInsets.all(22),
            child: Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (final v in ['', ...values])
                  ChoiceChip(
                    label: Text(v.isEmpty ? '全部' : v),
                    selected: (filters[key] ?? '') == v,
                    onSelected: (_) => Navigator.pop(context, v),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
    if (value == null || !mounted) return;
    setState(() => filters = {...filters, key: value});
    await _load();
  }

  void _openSearch() => Navigator.push(
    context,
    MaterialPageRoute<void>(builder: (_) => SearchPage(app: widget.app)),
  );

  @override
  Widget build(BuildContext context) {
    final empty = widget.app.provider is EmptyProvider;
    final scheme = Theme.of(context).colorScheme;
    return RefreshIndicator(
      onRefresh: () => _load(),
      child: CustomScrollView(
        physics: const AlwaysScrollableScrollPhysics(),
        slivers: [
          SliverToBoxAdapter(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(20, 16, 12, 12),
              child: Row(
                children: [
                  const BrandMark(),
                  const SizedBox(width: 12),
                  const Text(
                    '清影',
                    style: TextStyle(
                      fontSize: 22,
                      fontWeight: FontWeight.w800,
                      letterSpacing: 1.5,
                    ),
                  ),
                  const Spacer(),
                  IconButton(
                    tooltip: '播放链接或本地视频',
                    onPressed: () => showDirectDialog(context, widget.app),
                    icon: const Icon(Icons.add_circle_outline),
                  ),
                  IconButton(
                    tooltip: '搜索',
                    onPressed: _openSearch,
                    icon: const Icon(Icons.search),
                  ),
                ],
              ),
            ),
          ),
          SliverToBoxAdapter(
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 20),
              child: Material(
                color: scheme.surface,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(16),
                  side: BorderSide(color: scheme.outlineVariant),
                ),
                child: InkWell(
                  borderRadius: BorderRadius.circular(16),
                  onTap: _openSearch,
                  child: Padding(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 16,
                      vertical: 14,
                    ),
                    child: Row(
                      children: [
                        Icon(
                          Icons.search,
                          size: 20,
                          color: scheme.onSurfaceVariant,
                        ),
                        const SizedBox(width: 10),
                        Expanded(
                          child: Text(
                            '搜索电影、剧集、动漫…',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(color: scheme.onSurfaceVariant),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ),
          SliverToBoxAdapter(child: _continueWatching()),
          if (categories.isNotEmpty)
            SliverToBoxAdapter(
              child: SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                padding: const EdgeInsets.fromLTRB(20, 20, 20, 12),
                child: Row(
                  children: [
                    _category(const Category('', '推荐')),
                    ...categories.map(_category),
                  ],
                ),
              ),
            ),
          if (categories
                  .where((c) => c.id == category)
                  .firstOrNull
                  ?.filters
                  .isNotEmpty ==
              true)
            SliverToBoxAdapter(
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 20),
                child: Wrap(
                  spacing: 8,
                  children: [
                    for (final entry
                        in categories
                            .firstWhere((c) => c.id == category)
                            .filters
                            .entries)
                      ActionChip(
                        label: Text(
                          filters[entry.key]?.isNotEmpty == true
                              ? filters[entry.key]!
                              : const {
                                  'class': '类型',
                                  'area': '地区',
                                  'lang': '语言',
                                  'year': '年份',
                                }[entry.key]!,
                        ),
                        onPressed: () => _filter(entry.key, entry.value),
                      ),
                    if (filters.isNotEmpty)
                      ActionChip(
                        label: const Text('重置'),
                        onPressed: () {
                          setState(() => filters = {});
                          _load();
                        },
                      ),
                  ],
                ),
              ),
            ),
          SliverToBoxAdapter(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(20, 22, 20, 16),
              child: Row(
                children: [
                  Expanded(
                    child: Text(
                      category.isEmpty
                          ? '现在，发现好片'
                          : categories
                                    .where((c) => c.id == category)
                                    .firstOrNull
                                    ?.name ??
                                '分类',
                      style: Theme.of(context).textTheme.titleLarge?.copyWith(
                        fontWeight: FontWeight.bold,
                      ),
                    ),
                  ),
                  Text(
                    widget.app.provider.config.name,
                    style: TextStyle(color: scheme.onSurfaceVariant, fontSize: 12),
                  ),
                ],
              ),
            ),
          ),
          if (loading && films.isEmpty)
            SliverPadding(
              padding: const EdgeInsets.symmetric(horizontal: 20),
              sliver: SliverLayoutBuilder(
                builder: (context, constraints) => SliverGrid(
                  delegate: SliverChildBuilderDelegate(
                    (context, i) => const SkeletonTile(),
                    childCount: 6,
                  ),
                  gridDelegate: filmGrid(constraints.crossAxisExtent),
                ),
              ),
            )
          else if (error != null && films.isEmpty)
            SliverFillRemaining(
              hasScrollBody: false,
              child: EmptyView(
                title: '暂时无法连接片源',
                description: error!,
                icon: Icons.cloud_off_outlined,
                action: FilledButton(
                  onPressed: () => _load(),
                  child: const Text('重新加载'),
                ),
              ),
            )
          else if (films.isEmpty && page >= pages)
            SliverFillRemaining(
              hasScrollBody: false,
              child: EmptyView(
                title: empty ? '接入片源，开始观影' : '这个分类暂时没有影片',
                description: empty
                    ? '支持影视接口、视频链接和本地文件。片源连接成功后会显示真实影片目录。'
                    : '下拉刷新，或换个分类看看。',
                action: empty
                    ? FilledButton.icon(
                        onPressed: () => editSource(context, widget.app),
                        icon: const Icon(Icons.link),
                        label: const Text('设置片源'),
                      )
                    : null,
              ),
            )
          else ...[
            SliverPadding(
              padding: const EdgeInsets.symmetric(horizontal: 20),
              sliver: SliverLayoutBuilder(
                builder: (context, constraints) => SliverGrid(
                  delegate: SliverChildBuilderDelegate(
                    (context, i) => FilmTile(
                      films[i],
                      onTap: () => openFilm(context, widget.app, films[i]),
                    ),
                    childCount: films.length,
                  ),
                  gridDelegate: filmGrid(constraints.crossAxisExtent),
                ),
              ),
            ),
            SliverToBoxAdapter(
              child: Padding(
                padding: const EdgeInsets.all(24),
                child: Center(
                  child: page < pages
                      ? OutlinedButton(
                          onPressed: more ? null : () => _load(append: true),
                          child: Text(more ? '正在加载…' : '加载更多'),
                        )
                      : Text(
                          '已经到底了',
                          style: TextStyle(
                            color: scheme.onSurfaceVariant,
                            fontSize: 12,
                          ),
                        ),
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget _continueWatching() => FutureBuilder<List<WatchEntry>>(
    future: recent,
    builder: (context, s) {
      final list = (s.data ?? [])
          .where((w) => widget.app.allowsFilm(w.film))
          .take(12)
          .toList();
      if (list.isEmpty) return const SizedBox.shrink();
      final scaler = MediaQuery.textScalerOf(context);
      final captionHeight = (scaler.scale(14) + scaler.scale(12)) * 1.55;
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Padding(
            padding: EdgeInsets.fromLTRB(20, 22, 20, 12),
            child: Text(
              '继续观看',
              style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
            ),
          ),
          SizedBox(
            // 192 dp for the poster, 20 for spacing and the progress bar.
            height: 212 + captionHeight.floor().clamp(40, double.infinity).toDouble(),
            child: ListView.separated(
              padding: const EdgeInsets.symmetric(horizontal: 20),
              scrollDirection: Axis.horizontal,
              itemCount: list.length,
              separatorBuilder: (_, _) => const SizedBox(width: 14),
              itemBuilder: (context, i) => _ContinueCard(
                entry: list[i],
                onTap: () => openFilm(
                  context,
                  widget.app,
                  list[i].film,
                  local: list[i].film.id.startsWith('local:'),
                ),
              ),
            ),
          ),
        ],
      );
    },
  );

  Widget _category(Category c) => Padding(
    padding: const EdgeInsets.only(right: 9),
    child: ChoiceChip(
      showCheckmark: false,
      label: Text(c.name),
      selected: c.id == category,
      onSelected: (_) {
        category = c.id;
        filters = {};
        films = [];
        _load();
      },
    ),
  );
}

class _ContinueCard extends StatelessWidget {
  final WatchEntry entry;
  final VoidCallback onTap;
  const _ContinueCard({required this.entry, required this.onTap});
  @override
  Widget build(BuildContext context) {
    final film = entry.film;
    final total = entry.durationMs;
    final progress = total > 0 ? (entry.positionMs / total).clamp(0.0, 1.0) : 0.0;
    final line = entry.line >= 0 && entry.line < film.lines.length
        ? film.lines[entry.line]
        : null;
    final episode =
        line != null &&
            entry.episode >= 0 &&
            entry.episode < line.episodes.length
        ? line.episodes[entry.episode].name
        : '';
    return SizedBox(
      width: 128,
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: onTap,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Poster(film, width: 128),
            const SizedBox(height: 8),
            LinearProgressIndicator(
              value: progress,
              minHeight: 4,
              borderRadius: BorderRadius.circular(2),
            ),
            const SizedBox(height: 8),
            Text(
              film.title,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 14),
            ),
            Text(
              [
                if (episode.isNotEmpty) episode,
                '看到 ${clock(Duration(milliseconds: entry.positionMs))}',
              ].join(' · '),
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                fontSize: 12,
                color: Theme.of(context).colorScheme.onSurfaceVariant,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class SearchPage extends StatefulWidget {
  final AppState app;
  const SearchPage({super.key, required this.app});
  @override
  State<SearchPage> createState() => _SearchPageState();
}

class _SearchPageState extends State<SearchPage> {
  final input = TextEditingController();
  Future<CatalogPage>? future;
  String query = '';
  int page = 1;
  List<Film> films = [];
  List<String> history = [];
  int searchRequest = 0;
  @override
  void initState() {
    super.initState();
    history = widget.app.prefs.getStringList('searchHistory') ?? [];
  }

  @override
  void dispose() {
    input.dispose();
    super.dispose();
  }

  void search(String text, {bool append = false}) {
    final q = text.trim();
    if (q.isEmpty) return;
    final current = ++searchRequest;
    final targetPage = append ? page + 1 : 1;
    final previous = append ? List<Film>.from(films) : <Film>[];
    if (!append) {
      query = q;
      history = [q, ...history.where((e) => e != q)].take(15).toList();
      widget.app.prefs.setStringList('searchHistory', history);
    }
    setState(() {
      future = widget.app.provider.browse(query: q, page: targetPage).then((
        result,
      ) {
        if (mounted && current == searchRequest) {
          final seen = <String>{};
          films = [
            ...previous,
            ...result.items,
          ].where((f) => seen.add(f.id)).toList();
          page = result.page;
        }
        return CatalogPage(
          current == searchRequest ? films : result.items,
          result.page,
          result.pages,
        );
      });
    });
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: TextField(
        controller: input,
        autofocus: true,
        textInputAction: TextInputAction.search,
        onSubmitted: search,
        decoration: const InputDecoration(
          hintText: '搜索影片',
          filled: false,
          border: InputBorder.none,
        ),
      ),
      actions: [
        IconButton(
          onPressed: () => search(input.text),
          icon: const Icon(Icons.search),
        ),
      ],
    ),
    body: future == null
        ? Padding(
            padding: const EdgeInsets.all(24),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Text(
                      '最近搜索',
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const Spacer(),
                    IconButton(
                      onPressed: () {
                        widget.app.prefs.remove('searchHistory');
                        setState(() => history = []);
                      },
                      icon: const Icon(Icons.delete_outline),
                    ),
                  ],
                ),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: history
                      .map(
                        (q) => ActionChip(
                          label: Text(q),
                          onPressed: () {
                            input.text = q;
                            search(q);
                          },
                        ),
                      )
                      .toList(),
                ),
              ],
            ),
          )
        : FutureBuilder<CatalogPage>(
            future: future,
            builder: (context, s) {
              if (s.connectionState != ConnectionState.done) {
                return const Center(child: CircularProgressIndicator());
              }
              if (s.hasError) {
                return EmptyView(
                  title: '搜索失败',
                  description: readableError(s.error!),
                  action: FilledButton(
                    onPressed: () => search(query),
                    child: const Text('重试'),
                  ),
                );
              }
              final data = s.data!;
              if (data.items.isEmpty && !data.hasMore) {
                return const EmptyView(
                  title: '没有找到相关影片',
                  description: '换个关键词试试',
                );
              }
              return LayoutBuilder(
                builder: (context, constraints) => GridView.builder(
                  padding: const EdgeInsets.all(20),
                  gridDelegate: filmGrid(constraints.maxWidth - 40),
                  itemCount: data.items.length + (data.hasMore ? 1 : 0),
                  itemBuilder: (context, i) => i == data.items.length
                      ? Center(
                          child: OutlinedButton(
                            onPressed: () => search(query, append: true),
                            child: const Text('下一页'),
                          ),
                        )
                      : FilmTile(
                          data.items[i],
                          onTap: () =>
                              openFilm(context, widget.app, data.items[i]),
                        ),
                ),
              );
            },
          ),
  );
}

class LibraryPage extends StatefulWidget {
  final AppState app;
  const LibraryPage({super.key, required this.app});
  @override
  State<LibraryPage> createState() => _LibraryPageState();
}

class _LibraryPageState extends State<LibraryPage> {
  int segment = 0;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      const Padding(
        padding: EdgeInsets.fromLTRB(20, 20, 20, 16),
        child: Text(
          '片库',
          style: TextStyle(fontSize: 28, fontWeight: FontWeight.bold),
        ),
      ),
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 20),
        child: SizedBox(
          width: double.infinity,
          child: SegmentedButton<int>(
            segments: const [
              ButtonSegment(value: 0, label: Text('收藏')),
              ButtonSegment(value: 1, label: Text('历史')),
              ButtonSegment(value: 2, label: Text('缓存')),
            ],
            selected: {segment},
            showSelectedIcon: false,
            onSelectionChanged: (values) =>
                setState(() => segment = values.first),
          ),
        ),
      ),
      const SizedBox(height: 16),
      Expanded(
        child: switch (segment) {
          0 => _favorites(),
          1 => _history(),
          _ => DownloadPage(app: widget.app),
        },
      ),
    ],
  );

  Widget _favorites() => AnimatedBuilder(
    animation: widget.app.library,
    builder: (context, _) => FutureBuilder<List<Film>>(
      future: widget.app.library.favorites(widget.app.sourceId),
      builder: (context, s) {
        final list = (s.data ?? []).where(widget.app.allowsFilm).toList();
        if (s.connectionState != ConnectionState.done) {
          return const Center(child: CircularProgressIndicator());
        }
        if (list.isEmpty) {
          return const EmptyView(
            title: '把喜欢的故事留在这里',
            description: '在影片页点击爱心，即可加入收藏',
            icon: Icons.favorite_border,
          );
        }
        return LayoutBuilder(
          builder: (context, constraints) => GridView.builder(
            padding: const EdgeInsets.fromLTRB(20, 0, 20, 24),
            gridDelegate: filmGrid(constraints.maxWidth - 40),
            itemCount: list.length,
            itemBuilder: (context, i) => FilmTile(
              list[i],
              onTap: () => openFilm(
                context,
                widget.app,
                list[i],
                local: list[i].id.startsWith('local:'),
              ),
            ),
          ),
        );
      },
    ),
  );

  Widget _history() => AnimatedBuilder(
    animation: widget.app.library,
    builder: (context, _) => FutureBuilder<List<WatchEntry>>(
      future: widget.app.library.history(widget.app.sourceId),
      builder: (context, s) {
        final list = (s.data ?? [])
            .where((w) => widget.app.allowsFilm(w.film))
            .toList();
        if (s.connectionState != ConnectionState.done) {
          return const Center(child: CircularProgressIndicator());
        }
        if (list.isEmpty) {
          return const EmptyView(
            title: '故事从下一次播放开始',
            description: '观看进度将自动保存，可随时接着看',
            icon: Icons.history,
          );
        }
        return ListView.builder(
          padding: const EdgeInsets.fromLTRB(20, 0, 20, 24),
          itemCount: list.length,
          itemBuilder: (context, i) {
            final w = list[i];
            final total = w.durationMs;
            return Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: Card(
                child: InkWell(
                  borderRadius: BorderRadius.circular(18),
                  onTap: () => openFilm(
                    context,
                    widget.app,
                    w.film,
                    local: w.film.id.startsWith('local:'),
                  ),
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Row(
                      children: [
                        SizedBox(width: 56, child: Poster(w.film, width: 56)),
                        const SizedBox(width: 14),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                w.film.title,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                              const SizedBox(height: 4),
                              Text(
                                '已看到 ${clock(Duration(milliseconds: w.positionMs))}',
                                style: TextStyle(
                                  fontSize: 12,
                                  color: Theme.of(
                                    context,
                                  ).colorScheme.onSurfaceVariant,
                                ),
                              ),
                              const SizedBox(height: 8),
                              LinearProgressIndicator(
                                value: total > 0
                                    ? (w.positionMs / total).clamp(0.0, 1.0)
                                    : 0,
                                minHeight: 3,
                                borderRadius: BorderRadius.circular(2),
                              ),
                            ],
                          ),
                        ),
                        IconButton(
                          tooltip: '移除记录',
                          onPressed: () => widget.app.library.deleteHistory(
                            widget.app.sourceId,
                            w.film,
                          ),
                          icon: const Icon(Icons.close, size: 18),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            );
          },
        );
      },
    ),
  );
}

class DownloadPage extends StatefulWidget {
  final AppState app;
  const DownloadPage({super.key, required this.app});
  @override
  State<DownloadPage> createState() => _DownloadPageState();
}

class _DownloadPageState extends State<DownloadPage> {
  Timer? timer;
  List<Map<String, dynamic>> tasks = [];
  String? error;
  @override
  void initState() {
    super.initState();
    refresh();
    timer = Timer.periodic(const Duration(seconds: 2), (_) => refresh());
  }

  @override
  void dispose() {
    timer?.cancel();
    super.dispose();
  }

  Future<void> refresh() async {
    try {
      final list = await NativeBridge.tasks();
      if (mounted) {
        setState(() {
          tasks = list.where((t) => t['state'] != 'removed').toList();
          error = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => error = readableError(e));
    }
  }

  Future<void> action(String action, String id) async {
    try {
      await NativeBridge.taskAction(action, id);
      await refresh();
    } catch (e) {
      if (mounted) message(context, readableError(e));
    }
  }

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(20, 0, 20, 12),
        child: Text(
          Theme.of(context).platform == TargetPlatform.windows
              ? '下载期间请保持清影开启，完成后可离线观看'
              : '好故事，路上也能继续',
          style: TextStyle(
            fontSize: 12,
            color: Theme.of(context).colorScheme.onSurfaceVariant,
          ),
        ),
      ),
      Expanded(
        child: error != null
            ? EmptyView(
                title: '缓存列表暂不可用',
                description: error!,
                action: TextButton(onPressed: refresh, child: const Text('重试')),
              )
            : tasks.isEmpty
            ? const EmptyView(
                title: '把影片装进口袋',
                description: '在播放页选择“缓存”，完成后可离线观看',
                icon: Icons.download_for_offline_outlined,
              )
            : ListView.builder(
                padding: const EdgeInsets.fromLTRB(20, 0, 20, 24),
                itemCount: tasks.length,
                itemBuilder: (context, i) {
                  final t = tasks[i], state = t['state'] as String;
                  final progress = (t['total'] as num? ?? 0) > 0
                      ? (t['bytes'] as num) / (t['total'] as num)
                      : null;
                  final title = t['title'] as String;
                  final statuses = {
                    'queued': '等待中',
                    'downloading': '正在缓存',
                    'paused': '已暂停',
                    'failed': '缓存失败',
                    'complete': '缓存完成',
                  };
                  return Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: Card(
                      child: Padding(
                        padding: const EdgeInsets.all(14),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Row(
                              children: [
                                Padding(
                                  padding: const EdgeInsets.only(right: 12),
                                  child: Icon(
                                    Icons.movie_outlined,
                                    color: Theme.of(context).colorScheme.primary,
                                  ),
                                ),
                                Expanded(
                                  child: Text(
                                    title,
                                    maxLines: 2,
                                    overflow: TextOverflow.ellipsis,
                                    style: const TextStyle(
                                      fontWeight: FontWeight.w600,
                                    ),
                                  ),
                                ),
                                PopupMenuButton<String>(
                                  onSelected: (v) => action(v, t['id']),
                                  itemBuilder: (_) => [
                                    if (state == 'downloading' ||
                                        state == 'queued')
                                      const PopupMenuItem(
                                        value: 'pause',
                                        child: Text('暂停'),
                                      ),
                                    if (state == 'paused' || state == 'failed')
                                      const PopupMenuItem(
                                        value: 'resume',
                                        child: Text('继续'),
                                      ),
                                    const PopupMenuItem(
                                      value: 'remove',
                                      child: Text('删除文件'),
                                    ),
                                  ],
                                ),
                              ],
                            ),
                            const SizedBox(height: 8),
                            if (state == 'downloading')
                              LinearProgressIndicator(value: progress),
                            const SizedBox(height: 8),
                            Text(
                              '${statuses[state] ?? state} · ${((t['bytes'] as num? ?? 0) / 1024 / 1024).toStringAsFixed(1)} MB${(t['segmentTotal'] as num? ?? 0) > 0 ? ' · ${t['segments']}/${t['segmentTotal']} 片段' : ''}',
                              style: TextStyle(
                                fontSize: 12,
                                color: Theme.of(
                                  context,
                                ).colorScheme.onSurfaceVariant,
                              ),
                            ),
                            if (state == 'failed')
                              Padding(
                                padding: const EdgeInsets.only(top: 6),
                                child: Text(
                                  t['error']?.toString() ?? '缓存失败',
                                  style: TextStyle(
                                    color: Theme.of(context).colorScheme.error,
                                  ),
                                ),
                              ),
                            if (state == 'complete')
                              TextButton.icon(
                                onPressed: () {
                                  final f = Film(
                                    id: 'local:${t['id']}',
                                    title: title,
                                    lines: [
                                      PlayLine('离线缓存', [
                                        Episode('播放', t['path']),
                                      ]),
                                    ],
                                  );
                                  openFilm(context, widget.app, f, local: true);
                                },
                                icon: const Icon(Icons.play_arrow),
                                label: const Text('离线播放'),
                              ),
                          ],
                        ),
                      ),
                    ),
                  );
                },
              ),
      ),
    ],
  );
}

Future<void> _manageSites(
  BuildContext context,
  AppState app,
  DirectCatalog provider,
) async {
  final enabled = provider.enabledSites;
  final result = await showSettledDialog<bool>(
    context: context,
    builder: (context) => StatefulBuilder(
      builder: (context, refresh) => AlertDialog(
        title: const Text('管理资源站'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Text('搜索词和片名会发给已启用的站点。播放失败时，自动尝试其他站点的同一集。'),
              for (final site in resourceSites)
                CheckboxListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text(site.name),
                  subtitle: Text(
                    !enabled.contains(site.code)
                        ? '已停用'
                        : provider.status[site.code] ?? '尚未检测',
                  ),
                  value: enabled.contains(site.code),
                  onChanged: enabled.length == 1 && enabled.contains(site.code)
                      ? null
                      : (v) => refresh(() {
                          if (v == true) {
                            enabled.add(site.code);
                          } else {
                            enabled.remove(site.code);
                          }
                        }),
                ),
              const Divider(),
              ListTile(
                contentPadding: EdgeInsets.zero,
                title: const Text('自定义片源'),
                trailing: const Icon(Icons.chevron_right),
                onTap: () => Navigator.pop(context, false),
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
            onPressed: () => Navigator.pop(context, true),
            child: const Text('保存'),
          ),
        ],
      ),
    ),
  );
  if (!context.mounted ||
      result == null ||
      !identical(provider, app.provider)) {
    return;
  }
  if (!result) {
    await editSource(context, app);
  } else if (enabled.length != provider.enabledSites.length ||
      !enabled.containsAll(provider.enabledSites)) {
    await app.setEnabledSites(enabled);
  }
}

class SettingsPage extends StatelessWidget {
  final AppState app;
  const SettingsPage({super.key, required this.app});
  @override
  Widget build(BuildContext context) => ListView(
    padding: const EdgeInsets.fromLTRB(20, 20, 20, 32),
    children: [
      const Text(
        '我的',
        style: TextStyle(fontSize: 28, fontWeight: FontWeight.bold),
      ),
      const SizedBox(height: 16),
      if (app.social != null) ...[
        _ProfileCard(app: app),
        const SizedBox(height: 20),
      ],
      _Group(
        title: '片源',
        children: [
          if (app.provider case DirectCatalog direct)
            ListTile(
              leading: const Icon(Icons.dns_outlined),
              title: const Text('管理资源站'),
              subtitle: Text(
                direct.enabledSites.length > 1
                    ? '多源直连 · 已启用 ${direct.enabledSites.length} 个站点'
                    : '仅启用 ${resourceSites.firstWhere((site) => direct.enabledSites.contains(site.code)).name}',
              ),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => _manageSites(context, app, direct),
            )
          else
            ListTile(
              leading: const Icon(Icons.cloud_outlined),
              title: const Text('内容片源'),
              subtitle: Text(app.provider.config.name),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => editSource(context, app),
            ),
          if (app.provider case OriginalProvider original
              when original.config.identity == originalSource.identity) ...[
            SwitchListTile(
              title: const Text('片源失效时自动更新'),
              subtitle: Text(
                original.updated
                    ? '已切换至 ${original.version}，账号仍使用内置接口。关闭可恢复内置片源。'
                    : '连接或校验失败时从 GitHub 检查兼容接口，仅用于浏览和播放。',
              ),
              value: app.autoUpdateSource,
              onChanged: app.setAutoUpdateSource,
            ),
            if (app.autoUpdateSource)
              ListTile(
                leading: const Icon(Icons.sync),
                title: const Text('检查或导入片源更新'),
                subtitle: Text('当前 V7 · ${original.version}'),
                trailing: const Icon(Icons.chevron_right),
                onTap: () => _updateOriginal(context, app, original),
              ),
          ],
          ListTile(
            leading: const Icon(Icons.link),
            title: const Text('打开视频链接 / 本地视频'),
            onTap: () => showDirectDialog(context, app),
          ),
        ],
      ),
      _Group(
        title: '播放',
        children: [
          SwitchListTile(
            title: const Text('过滤线路广告'),
            subtitle: const Text('识别 HLS 点播中的独立广告段。下次播放或新建缓存时生效。'),
            value: app.filterAds,
            onChanged: (v) => app.settings(adFilter: v),
          ),
          SwitchListTile(
            title: const Text('自动播放下一集'),
            value: app.autoNext,
            onChanged: (v) => app.settings(next: v),
          ),
          if (app.social != null)
            SwitchListTile(
              title: const Text('显示弹幕'),
              value: app.danmakuEnabled,
              onChanged: (v) => app.settings(danmaku: v),
            ),
          ListTile(
            title: const Text('跳过片头'),
            subtitle: Text('${app.skipIntro} 秒'),
            onTap: () => skipDialog(context, app, true),
          ),
          ListTile(
            title: const Text('跳过片尾'),
            subtitle: Text('${app.skipOutro} 秒'),
            onTap: () => skipDialog(context, app, false),
          ),
        ],
      ),
      _Group(
        title: '外观',
        children: [
          SwitchListTile(
            title: const Text('深色外观'),
            value: app.dark,
            onChanged: (v) => app.settings(darkMode: v),
          ),
        ],
      ),
      _Group(
        title: '其他',
        children: [
          ListTile(
            leading: const Icon(Icons.history),
            title: const Text('清空观看历史'),
            onTap: () async {
              final yes = await showSettledDialog<bool>(
                context: context,
                builder: (context) => AlertDialog(
                  title: const Text('清空观看历史？'),
                  content: const Text('收藏和离线文件会保留。'),
                  actions: [
                    TextButton(
                      onPressed: () => Navigator.pop(context, false),
                      child: const Text('取消'),
                    ),
                    FilledButton(
                      onPressed: () => Navigator.pop(context, true),
                      child: const Text('清空'),
                    ),
                  ],
                ),
              );
              if (yes == true) {
                await app.library.clearHistory();
                if (context.mounted) message(context, '观看历史已清空');
              }
            },
          ),
          ListTile(
            leading: const Icon(Icons.privacy_tip_outlined),
            title: const Text('隐私与关于'),
            onTap: () => showAboutDialog(
              context: context,
              applicationName: '清影',
              applicationVersion: '1.0.0',
              applicationLegalese: '收藏与历史保存在设备内。搜索词、影片名称和详情请求会发送到启用的资源站。多源直连不使用原片源账号。卸载会移除本地记录和应用内缓存。',
              children: [
                const SizedBox(height: 12),
                const Text('支持本地视频、影视目录、倍速续播、离线缓存、DLNA 投屏与画中画。内容可用性取决于所连接的片源服务。'),
              ],
            ),
          ),
        ],
      ),
      const SizedBox(height: 4),
      Text(
        '清影 · 让好故事，回到屏幕',
        textAlign: TextAlign.center,
        style: TextStyle(
          fontSize: 12,
          color: Theme.of(context).colorScheme.onSurfaceVariant,
        ),
      ),
    ],
  );
}

class _ProfileCard extends StatelessWidget {
  final AppState app;
  const _ProfileCard({required this.app});
  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Card(
      child: ListTile(
        contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
        leading: CircleAvatar(
          radius: 24,
          backgroundColor: scheme.primary.withValues(alpha: .12),
          child: Icon(Icons.person_outline, color: scheme.primary),
        ),
        title: Text(
          app.hasAccount ? app.session!.name : '登录原片源账号',
          style: const TextStyle(fontWeight: FontWeight.w600),
        ),
        subtitle: const Text('云端片库 · 评论 · 弹幕'),
        trailing: const Icon(Icons.chevron_right),
        onTap: () => Navigator.push(
          context,
          MaterialPageRoute<void>(builder: (_) => AccountPage(app: app)),
        ),
      ),
    );
  }
}

class _Group extends StatelessWidget {
  final String title;
  final List<Widget> children;
  const _Group({required this.title, required this.children});
  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: 20),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(4, 0, 4, 8),
          child: Text(
            title,
            style: TextStyle(
              fontSize: 13,
              fontWeight: FontWeight.w600,
              color: Theme.of(context).colorScheme.primary,
            ),
          ),
        ),
        Card(
          child: Column(
            children: [
              for (var i = 0; i < children.length; i++) ...[
                if (i > 0) const Divider(indent: 16, endIndent: 16),
                children[i],
              ],
            ],
          ),
        ),
      ],
    ),
  );
}

Future<void> _updateOriginal(
  BuildContext context,
  AppState app,
  OriginalProvider provider,
) async {
  if (provider.checking) {
    message(context, '正在检查片源更新，请稍后再试');
    return;
  }
  final controller = TextEditingController();
  var busy = false;
  var status = provider.updateStatus;
  final applied = await showSettledDialog<bool>(
    context: context,
    builder: (dialog) => StatefulBuilder(
      builder: (context, refresh) => AlertDialog(
        title: const Text('检查片源更新'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                '当前 V7 · ${provider.version}。留空可立即检查 GitHub 社区目录，也可粘贴可信的 V7 配置。',
              ),
              const SizedBox(height: 16),
              TextField(
                controller: controller,
                enabled: !busy,
                autocorrect: false,
                enableSuggestions: false,
                minLines: 2,
                maxLines: 4,
                decoration: const InputDecoration(
                  labelText: '配置 JSON（可选）',
                  helperText: '仅限原服务，验证通过后切换。请勿粘贴账号或密钥。',
                  helperMaxLines: 3,
                ),
              ),
              if (busy) const LinearProgressIndicator(),
              if (status != null)
                Padding(
                  padding: const EdgeInsets.only(top: 12),
                  child: Text(status!),
                ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: busy ? null : () => Navigator.pop(dialog),
            child: const Text('关闭'),
          ),
          FilledButton(
            onPressed: busy
                ? null
                : () async {
                    if (!identical(provider, app.provider)) return;
                    final input = controller.text.trim();
                    refresh(() {
                      busy = true;
                      status = null;
                    });
                    final ok = await provider.checkUpdate(
                      json: input.isEmpty ? null : input,
                    );
                    if (!dialog.mounted) return;
                    if (ok && identical(provider, app.provider)) {
                      Navigator.pop(dialog, true);
                      return;
                    }
                    refresh(() {
                      busy = false;
                      status = provider.updateStatus ?? '正在检查，请稍后再试';
                    });
                  },
            child: const Text('检查并应用'),
          ),
        ],
      ),
    ),
  );
  controller.dispose();
  if (applied == true && context.mounted) {
    message(context, '片源已切换至 ${provider.version}');
  }
}

Future<void> skipDialog(BuildContext context, AppState app, bool intro) async {
  final controller = TextEditingController(
    text: (intro ? app.skipIntro : app.skipOutro).toString(),
  );
  final value = await showSettledDialog<int>(
    context: context,
    builder: (context) => AlertDialog(
      title: Text(intro ? '跳过片头' : '跳过片尾'),
      content: TextField(
        controller: controller,
        keyboardType: TextInputType.number,
        decoration: const InputDecoration(labelText: '秒数（0–300）'),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('取消'),
        ),
        FilledButton(
          onPressed: () {
            final n = int.tryParse(controller.text);
            if (n != null && n >= 0 && n <= 300) Navigator.pop(context, n);
          },
          child: const Text('保存'),
        ),
      ],
    ),
  );
  controller.dispose();
  if (value != null) {
    await app.settings(
      intro: intro ? value : null,
      outro: intro ? null : value,
    );
  }
}

Future<void> editSource(BuildContext context, AppState app) async {
  await showSettledDialog<void>(
    context: context,
    builder: (context) => _SourceDialog(app: app),
  );
}

class _SourceDialog extends StatefulWidget {
  final AppState app;
  const _SourceDialog({required this.app});
  @override
  State<_SourceDialog> createState() => _SourceDialogState();
}

class _SourceDialogState extends State<_SourceDialog> {
  late final TextEditingController name, url, headers;
  bool busy = false;
  String? error;
  @override
  void initState() {
    super.initState();
    final custom = widget.app.source?.kind == 'maccms'
        ? widget.app.source
        : null;
    name = TextEditingController(text: custom?.name ?? '我的片源');
    url = TextEditingController(text: custom?.endpoint ?? '');
    headers = TextEditingController(text: jsonEncode(custom?.headers ?? {}));
  }

  @override
  void dispose() {
    name.dispose();
    url.dispose();
    headers.dispose();
    super.dispose();
  }

  Future<void> save() async {
    setState(() {
      busy = true;
      error = null;
    });
    try {
      final h = Map<String, String>.from(jsonDecode(headers.text));
      final config = SourceConfig(
        name: name.text.trim().isEmpty ? '我的片源' : name.text.trim(),
        endpoint: url.text.trim(),
        headers: h,
      );
      final provider = MacCmsProvider(config);
      await provider.browse();
      await widget.app.setSource(config);
      if (mounted) Navigator.pop(context);
    } catch (e) {
      if (mounted) setState(() => error = readableError(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('内容片源'),
    content: SingleChildScrollView(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (enableOriginalSource) ...[
            OutlinedButton.icon(
              onPressed: busy
                  ? null
                  : () async {
                      await widget.app.setSource(directSource);
                      if (context.mounted) Navigator.pop(context);
                    },
              icon: const Icon(Icons.restore),
              label: const Text('使用多源直连'),
            ),
            const SizedBox(height: 12),
          ],
          const Text('填写兼容 MacCMS 的 JSON 采集接口。保存前会检查真实影片响应。'),
          const SizedBox(height: 16),
          TextField(
            controller: name,
            decoration: const InputDecoration(labelText: '片源名称'),
          ),
          const SizedBox(height: 12),
          TextField(
            controller: url,
            keyboardType: TextInputType.url,
            decoration: const InputDecoration(
              labelText: '接口地址',
              hintText: 'https://…/api.php/provide/vod/',
            ),
          ),
          const SizedBox(height: 12),
          TextField(
            controller: headers,
            maxLines: 3,
            decoration: const InputDecoration(labelText: '请求头 JSON（可选）'),
          ),
          if (error != null)
            Padding(
              padding: const EdgeInsets.only(top: 12),
              child: Text(
                error!,
                style: TextStyle(color: Theme.of(context).colorScheme.error),
              ),
            ),
        ],
      ),
    ),
    actions: [
      TextButton(
        onPressed: busy ? null : () => Navigator.pop(context),
        child: const Text('取消'),
      ),
      FilledButton(
        onPressed: busy ? null : save,
        child: Text(busy ? '正在检查…' : '保存并接入'),
      ),
    ],
  );
}

Future<void> showDirectDialog(BuildContext context, AppState app) async {
  final url = TextEditingController(), name = TextEditingController();
  final result = await showSettledDialog<String>(
    context: context,
    builder: (context) => AlertDialog(
      title: const Text('打开视频'),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          TextField(
            controller: url,
            keyboardType: TextInputType.url,
            decoration: const InputDecoration(
              labelText: '视频地址',
              hintText: 'HTTP(S) MP4 / M3U8',
            ),
          ),
          const SizedBox(height: 12),
          TextField(
            controller: name,
            decoration: const InputDecoration(labelText: '名称（可选）'),
          ),
        ],
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context, 'local'),
          child: const Text('本地文件'),
        ),
        FilledButton(
          onPressed: () {
            final uri = Uri.tryParse(url.text.trim());
            if (uri != null &&
                ['http', 'https'].contains(uri.scheme) &&
                uri.host.isNotEmpty) {
              Navigator.pop(context, 'url');
            }
          },
          child: const Text('播放'),
        ),
      ],
    ),
  );
  final title = name.text.trim();
  final address = url.text.trim();
  url.dispose();
  name.dispose();
  if (!context.mounted) return;
  if (result == 'local') {
    try {
      final local = await NativeBridge.pickVideo();
      if (local != null && context.mounted) {
        openFilm(
          context,
          app,
          Film(
            id: 'local:$local',
            title: '本地视频',
            lines: [
              PlayLine('本地文件', [Episode('播放', local)]),
            ],
          ),
          local: true,
        );
      }
    } catch (e) {
      if (context.mounted) message(context, readableError(e));
    }
  } else if (result == 'url') {
    openFilm(
      context,
      app,
      Film(
        id: 'local:$address',
        title: title.isEmpty ? '链接视频' : title,
        lines: [
          PlayLine('视频链接', [Episode('播放', address)]),
        ],
      ),
      local: true,
    );
  }
}
