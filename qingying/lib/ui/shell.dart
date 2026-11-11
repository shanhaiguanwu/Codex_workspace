import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';

import '../app_state.dart';
import '../domain/models.dart';
import '../data/catalog.dart';
import '../data/original_catalog.dart';
import '../platform/native_bridge.dart';
import 'movie_page.dart';
import 'common.dart';
import 'account_page.dart';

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
    return Scaffold(
      body: SafeArea(
        child: IndexedStack(
          index: index,
          children: [
            BrowsePage(key: ValueKey(app.sourceId), app: app),
            LibraryPage(app: app),
            if (!NativeBridge.isWindows) DownloadPage(app: app),
            SettingsPage(app: app),
          ],
        ),
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: index,
        onDestinationSelected: (v) => setState(() => index = v),
        destinations: [
          const NavigationDestination(
            icon: Icon(Icons.explore_outlined),
            selectedIcon: Icon(Icons.explore),
            label: '发现',
          ),
          const NavigationDestination(
            icon: Icon(Icons.video_library_outlined),
            selectedIcon: Icon(Icons.video_library),
            label: '片库',
          ),
          if (!NativeBridge.isWindows)
            const NavigationDestination(
              icon: Icon(Icons.downloading_outlined),
              selectedIcon: Icon(Icons.downloading),
              label: '缓存',
            ),
          const NavigationDestination(icon: Icon(Icons.tune), label: '我的'),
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

class _BrowsePageState extends State<BrowsePage> {
  List<Category> categories = [];
  List<Film> films = [];
  String category = '';
  Map<String, String> filters = {};
  int requestId = 0;
  String? error;
  bool loading = true, more = false;
  int page = 1, pages = 1;
  @override
  void initState() {
    super.initState();
    _load();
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
          error = readableError(e);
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

  @override
  Widget build(BuildContext context) {
    final empty = widget.app.provider is EmptyProvider;
    return RefreshIndicator(
      onRefresh: () => _load(),
      child: CustomScrollView(
        physics: const AlwaysScrollableScrollPhysics(),
        slivers: [
          SliverToBoxAdapter(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(22, 22, 16, 14),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.center,
                children: [
                  Container(
                    width: 40,
                    height: 40,
                    decoration: BoxDecoration(
                      color: accent,
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: const Icon(
                      Icons.play_arrow_rounded,
                      color: Color(0xFF122820),
                      size: 28,
                    ),
                  ),
                  const SizedBox(width: 12),
                  const Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        '清影',
                        style: TextStyle(
                          fontSize: 24,
                          fontWeight: FontWeight.w800,
                          letterSpacing: 2,
                        ),
                      ),
                      Text(
                        '让好故事，回到屏幕',
                        style: TextStyle(fontSize: 11, color: Colors.grey),
                      ),
                    ],
                  ),
                  const Spacer(),
                  IconButton(
                    tooltip: '播放链接或本地视频',
                    onPressed: () => showDirectDialog(context, widget.app),
                    icon: const Icon(Icons.add_circle_outline),
                  ),
                  IconButton(
                    tooltip: '搜索',
                    onPressed: () => Navigator.push(
                      context,
                      MaterialPageRoute<void>(
                        builder: (_) => SearchPage(app: widget.app),
                      ),
                    ),
                    icon: const Icon(Icons.search),
                  ),
                ],
              ),
            ),
          ),
          SliverToBoxAdapter(
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 20),
              child: InkWell(
                borderRadius: BorderRadius.circular(18),
                onTap: () => Navigator.push(
                  context,
                  MaterialPageRoute<void>(
                    builder: (_) => SearchPage(app: widget.app),
                  ),
                ),
                child: Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 16,
                    vertical: 14,
                  ),
                  decoration: BoxDecoration(
                    color: Theme.of(context).colorScheme.surfaceContainerHighest
                        .withValues(alpha: 0.5),
                    borderRadius: BorderRadius.circular(18),
                  ),
                  child: const Row(
                    children: [
                      Icon(Icons.search, size: 21, color: Colors.grey),
                      SizedBox(width: 12),
                      Text('搜索电影、剧集、动漫…', style: TextStyle(color: Colors.grey)),
                    ],
                  ),
                ),
              ),
            ),
          ),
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
              padding: const EdgeInsets.fromLTRB(22, 22, 22, 16),
              child: Row(
                children: [
                  Text(
                    category.isEmpty
                        ? '现在，发现好片'
                        : categories
                                  .where((c) => c.id == category)
                                  .firstOrNull
                                  ?.name ??
                              '分类',
                    style: Theme.of(context).textTheme.titleLarge
                        ?.copyWith(fontWeight: FontWeight.bold),
                  ),
                  const Spacer(),
                  Text(
                    widget.app.provider.config.name,
                    style: const TextStyle(color: Colors.grey, fontSize: 11),
                  ),
                ],
              ),
            ),
          ),
          if (loading)
            const SliverFillRemaining(
              hasScrollBody: false,
              child: Center(child: CircularProgressIndicator()),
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
          else if (films.isEmpty)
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
                builder: (context, constraints) {
                  final count = (constraints.crossAxisExtent / 150)
                      .floor()
                      .clamp(3, 6);
                  return SliverGrid(
                    delegate: SliverChildBuilderDelegate(
                      (context, i) => FilmTile(
                        films[i],
                        onTap: () => openFilm(context, widget.app, films[i]),
                      ),
                      childCount: films.length,
                    ),
                    gridDelegate: SliverGridDelegateWithFixedCrossAxisCount(
                      crossAxisCount: count,
                      crossAxisSpacing: 12,
                      mainAxisSpacing: 20,
                      childAspectRatio: 0.56,
                    ),
                  );
                },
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
                      : const Text(
                          '已经到底了',
                          style: TextStyle(color: Colors.grey, fontSize: 12),
                        ),
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }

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
    setState(
      () => future = widget.app.provider
          .browse(query: q, page: targetPage)
          .then((result) {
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
          }),
    );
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
              if (data.items.isEmpty) {
                return const EmptyView(
                  title: '没有找到相关影片',
                  description: '换个关键词试试',
                );
              }
              return GridView.builder(
                padding: const EdgeInsets.all(20),
                gridDelegate: const SliverGridDelegateWithMaxCrossAxisExtent(
                  maxCrossAxisExtent: 180,
                  mainAxisSpacing: 20,
                  crossAxisSpacing: 12,
                  childAspectRatio: 0.56,
                ),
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
              );
            },
          ),
  );
}

class LibraryPage extends StatelessWidget {
  final AppState app;
  const LibraryPage({super.key, required this.app});
  @override
  Widget build(BuildContext context) => DefaultTabController(
    length: 2,
    child: Column(
      children: [
        const Padding(
          padding: EdgeInsets.fromLTRB(22, 24, 22, 12),
          child: Align(
            alignment: Alignment.centerLeft,
            child: Text(
              '我的片库',
              style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold),
            ),
          ),
        ),
        const TabBar(
          tabs: [
            Tab(text: '追片收藏'),
            Tab(text: '观看历史'),
          ],
        ),
        Expanded(
          child: AnimatedBuilder(
            animation: app.library,
            builder: (context, _) => TabBarView(
              children: [
                FutureBuilder<List<Film>>(
                  future: app.library.favorites(app.sourceId),
                  builder: (context, s) {
                    final list = (s.data ?? []).where(app.allowsFilm).toList();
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
                    return GridView.builder(
                      padding: const EdgeInsets.all(20),
                      gridDelegate:
                          const SliverGridDelegateWithMaxCrossAxisExtent(
                            maxCrossAxisExtent: 180,
                            mainAxisSpacing: 20,
                            crossAxisSpacing: 12,
                            childAspectRatio: 0.56,
                          ),
                      itemCount: list.length,
                      itemBuilder: (context, i) => FilmTile(
                        list[i],
                        onTap: () => openFilm(
                          context,
                          app,
                          list[i],
                          local: list[i].id.startsWith('local:'),
                        ),
                      ),
                    );
                  },
                ),
                FutureBuilder<List<WatchEntry>>(
                  future: app.library.history(app.sourceId),
                  builder: (context, s) {
                    final list = (s.data ?? [])
                        .where((w) => app.allowsFilm(w.film))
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
                      itemCount: list.length,
                      itemBuilder: (context, i) {
                        final w = list[i];
                        return ListTile(
                          contentPadding: const EdgeInsets.symmetric(
                            horizontal: 20,
                            vertical: 8,
                          ),
                          leading: SizedBox(width: 48, child: Poster(w.film)),
                          title: Text(
                            w.film.title,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                          ),
                          subtitle: Text(
                            '已看到 ${clock(Duration(milliseconds: w.positionMs))}',
                          ),
                          trailing: IconButton(
                            tooltip: '移除记录',
                            onPressed: () =>
                                app.library.deleteHistory(app.sourceId, w.film),
                            icon: const Icon(Icons.close, size: 18),
                          ),
                          onTap: () => openFilm(
                            context,
                            app,
                            w.film,
                            local: w.film.id.startsWith('local:'),
                          ),
                        );
                      },
                    );
                  },
                ),
              ],
            ),
          ),
        ),
      ],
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
      const Padding(
        padding: EdgeInsets.fromLTRB(22, 24, 22, 8),
        child: Text(
          '离线缓存',
          style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold),
        ),
      ),
      const Padding(
        padding: EdgeInsets.symmetric(horizontal: 22),
        child: Text('好故事，路上也能继续', style: TextStyle(color: Colors.grey)),
      ),
      const SizedBox(height: 16),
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
                  return Card(
                    margin: const EdgeInsets.fromLTRB(20, 0, 20, 12),
                    child: Padding(
                      padding: const EdgeInsets.all(12),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              const Padding(
                                padding: EdgeInsets.only(right: 12),
                                child: Icon(
                                  Icons.movie_outlined,
                                  color: accent,
                                ),
                              ),
                              Expanded(
                                child: Text(
                                  title,
                                  maxLines: 2,
                                  overflow: TextOverflow.ellipsis,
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
                            style: const TextStyle(
                              fontSize: 12,
                              color: Colors.grey,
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
                  );
                },
              ),
      ),
    ],
  );
}

class SettingsPage extends StatelessWidget {
  final AppState app;
  const SettingsPage({super.key, required this.app});
  @override
  Widget build(BuildContext context) => ListView(
    padding: const EdgeInsets.all(22),
    children: [
      const SizedBox(height: 4),
      const Text(
        '我的',
        style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold),
      ),
      const SizedBox(height: 24),
      Container(
        padding: const EdgeInsets.all(22),
        decoration: BoxDecoration(
          gradient: const LinearGradient(
            colors: [Color(0xFF284E46), Color(0xFF142C32)],
          ),
          borderRadius: BorderRadius.circular(22),
        ),
        child: const Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(Icons.movie_filter_outlined, color: accent, size: 32),
            SizedBox(height: 16),
            Text(
              '清影 · 专注每一个故事',
              style: TextStyle(
                fontSize: 19,
                fontWeight: FontWeight.w600,
                color: Colors.white,
              ),
            ),
            SizedBox(height: 8),
            Text('没有开屏广告，没有激励任务。', style: TextStyle(color: Colors.white60)),
          ],
        ),
      ),
      const SizedBox(height: 22),
      if (app.social != null)
        ListTile(
          contentPadding: EdgeInsets.zero,
          leading: const Icon(Icons.account_circle_outlined),
          title: Text(app.hasAccount ? app.session!.name : '登录原片源账号'),
          subtitle: const Text('云端片库 · 评论 · 弹幕'),
          trailing: const Icon(Icons.chevron_right),
          onTap: () => Navigator.push(
            context,
            MaterialPageRoute<void>(builder: (_) => AccountPage(app: app)),
          ),
        ),
      ListTile(
        contentPadding: EdgeInsets.zero,
        leading: const Icon(Icons.cloud_outlined),
        title: const Text('内容片源'),
        subtitle: Text(app.provider.config.name),
        trailing: const Icon(Icons.chevron_right),
        onTap: () => editSource(context, app),
      ),
      ListTile(
        contentPadding: EdgeInsets.zero,
        leading: const Icon(Icons.link),
        title: const Text('打开视频链接 / 本地视频'),
        onTap: () => showDirectDialog(context, app),
      ),
      SwitchListTile(
        contentPadding: EdgeInsets.zero,
        title: const Text('深色外观'),
        value: app.dark,
        onChanged: (v) => app.settings(darkMode: v),
      ),
      SwitchListTile(
        contentPadding: EdgeInsets.zero,
        title: const Text('自动播放下一集'),
        value: app.autoNext,
        onChanged: (v) => app.settings(next: v),
      ),
      SwitchListTile(
        contentPadding: EdgeInsets.zero,
        title: const Text('显示弹幕'),
        value: app.danmakuEnabled,
        onChanged: (v) => app.settings(danmaku: v),
      ),
      ListTile(
        contentPadding: EdgeInsets.zero,
        title: const Text('跳过片头'),
        subtitle: Text('${app.skipIntro} 秒'),
        onTap: () => skipDialog(context, app, true),
      ),
      ListTile(
        contentPadding: EdgeInsets.zero,
        title: const Text('跳过片尾'),
        subtitle: Text('${app.skipOutro} 秒'),
        onTap: () => skipDialog(context, app, false),
      ),
      const Divider(height: 32),
      ListTile(
        contentPadding: EdgeInsets.zero,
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
        contentPadding: EdgeInsets.zero,
        leading: const Icon(Icons.privacy_tip_outlined),
        title: const Text('隐私与关于'),
        onTap: () => showAboutDialog(
          context: context,
          applicationName: '清影',
          applicationVersion: '1.0.0',
          applicationLegalese: NativeBridge.isWindows
              ? '收藏与观看历史保存在本机。片源请求直接发往你选择的服务。本应用不接入广告或行为统计 SDK。'
              : '本机收藏与历史保存在设备内。登录凭证由 Android Keystore 加密保存，密码不落盘。片源请求直接发往你选择的服务；登录、同步、评论和弹幕会向该服务发送相应数据。本应用不接入广告或行为统计 SDK。卸载会移除本地记录和应用内缓存。',
          children: [
            const SizedBox(height: 12),
            Text(
              NativeBridge.isWindows
                  ? '支持本地视频、视频直链、影视目录、倍速续播和 DLNA 投屏。内容可用性取决于所连接的片源服务。'
                  : '支持本地视频、影视目录、倍速续播、离线缓存、DLNA 投屏与画中画。内容可用性取决于所连接的片源服务。',
            ),
          ],
        ),
      ),
    ],
  );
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
                      await widget.app.setSource(originalSource);
                      if (context.mounted) Navigator.pop(context);
                    },
              icon: const Icon(Icons.restore),
              label: const Text('使用原 APK 片源'),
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
