import 'package:flutter/material.dart';

import '../app_state.dart';
import '../domain/models.dart';
import 'common.dart';
import 'movie_page.dart';

class AccountPage extends StatefulWidget {
  final AppState app;
  const AccountPage({super.key, required this.app});
  @override
  State<AccountPage> createState() => _AccountPageState();
}

class _AccountPageState extends State<AccountPage> {
  final account = TextEditingController(),
      password = TextEditingController(),
      confirm = TextEditingController();
  bool register = false, busy = false;
  String? error;
  @override
  void dispose() {
    account.dispose();
    password.dispose();
    confirm.dispose();
    super.dispose();
  }

  Future<void> run(Future<void> Function() work) async {
    setState(() {
      busy = true;
      error = null;
    });
    try {
      await work();
    } catch (e) {
      if (mounted) {
        setState(() => error = readableError(e));
        message(context, readableError(e));
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> submit() async {
    if (account.text.trim().isEmpty || password.text.isEmpty) {
      setState(() => error = '请填写账号和密码');
      return;
    }
    if (register && password.text != confirm.text) {
      setState(() => error = '两次密码不一致');
      return;
    }
    await run(() async {
      await widget.app.signIn(
        account.text.trim(),
        password.text,
        register: register,
      );
      password.clear();
      confirm.clear();
    });
  }

  Future<void> editProfile() async {
    final current = widget.app.session!;
    final name = TextEditingController(text: current.name);
    final avatar = TextEditingController(
      text: (current.profile['user_portrait'] ?? '').toString(),
    );
    final yes = await showSettledDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('编辑资料'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: name,
                decoration: const InputDecoration(labelText: '昵称'),
              ),
              const SizedBox(height: 12),
              TextField(
                controller: avatar,
                decoration: const InputDecoration(labelText: '头像图片地址（可选）'),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('保存'),
          ),
        ],
      ),
    );
    final nick = name.text.trim(), portrait = avatar.text.trim();
    name.dispose();
    avatar.dispose();
    if (yes == true) {
      await run(() async {
        await widget.app.social!.updateProfile(nick, portrait);
        await widget.app.refreshProfile();
      });
    }
  }

  Future<void> changePassword() async {
    String? validation;
    final old = TextEditingController(),
        next = TextEditingController(),
        repeat = TextEditingController();
    final yes = await showSettledDialog<bool>(
      context: context,
      builder: (context) => StatefulBuilder(
        builder: (context, setLocal) => AlertDialog(
          title: const Text('修改密码'),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                TextField(
                  controller: old,
                  obscureText: true,
                  decoration: const InputDecoration(labelText: '当前密码'),
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: next,
                  obscureText: true,
                  decoration: const InputDecoration(labelText: '新密码'),
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: repeat,
                  obscureText: true,
                  decoration: const InputDecoration(labelText: '再次输入新密码'),
                ),
                if (validation != null)
                  Padding(
                    padding: const EdgeInsets.only(top: 12),
                    child: Text(
                      validation!,
                      style: TextStyle(
                        color: Theme.of(context).colorScheme.error,
                      ),
                    ),
                  ),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: const Text('取消'),
            ),
            FilledButton(
              onPressed: () {
                if (old.text.isEmpty || next.text.isEmpty) {
                  setLocal(() => validation = '请填写当前密码和新密码');
                } else if (next.text != repeat.text) {
                  setLocal(() => validation = '两次新密码不一致');
                } else {
                  Navigator.pop(context, true);
                }
              },
              child: const Text('修改'),
            ),
          ],
        ),
      ),
    );
    final previous = old.text, replacement = next.text;
    old.dispose();
    next.dispose();
    repeat.dispose();
    if (yes == true) {
      await run(() async {
        await widget.app.social!.changePassword(previous, replacement);
        await widget.app.signOut();
        if (mounted) message(context, '密码已修改，请重新登录');
      });
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('原片源账号')),
    body: AnimatedBuilder(
      animation: widget.app,
      builder: (context, _) => widget.app.social == null
          ? const EmptyView(
              title: '当前片源没有账号服务',
              description: '切换到原 APK 片源后可使用账号与云端片库',
            )
          : ListView(
              padding: const EdgeInsets.all(24),
              children: [
                if (widget.app.hasAccount) ...[
                  Icon(
                    Icons.account_circle_outlined,
                    size: 64,
                    color: Theme.of(context).colorScheme.primary,
                  ),
                  const SizedBox(height: 16),
                  Text(
                    widget.app.session!.name,
                    textAlign: TextAlign.center,
                    style: Theme.of(context).textTheme.headlineSmall,
                  ),
                  const SizedBox(height: 24),
                  ListTile(
                    leading: const Icon(Icons.edit_outlined),
                    title: const Text('编辑资料'),
                    onTap: busy ? null : editProfile,
                  ),
                  ListTile(
                    leading: const Icon(Icons.refresh),
                    title: const Text('刷新账号信息'),
                    onTap: busy ? null : () => run(widget.app.refreshProfile),
                  ),
                  ListTile(
                    leading: const Icon(Icons.cloud_outlined),
                    title: const Text('云端收藏'),
                    onTap: busy
                        ? null
                        : () => Navigator.push(
                            context,
                            MaterialPageRoute<void>(
                              builder: (_) => CloudLibraryPage(app: widget.app),
                            ),
                          ),
                  ),
                  ListTile(
                    leading: const Icon(Icons.history),
                    title: const Text('云端观看历史'),
                    onTap: busy
                        ? null
                        : () => Navigator.push(
                            context,
                            MaterialPageRoute<void>(
                              builder: (_) => CloudLibraryPage(
                                app: widget.app,
                                history: true,
                              ),
                            ),
                          ),
                  ),
                  ListTile(
                    leading: const Icon(Icons.lock_outline),
                    title: const Text('修改密码'),
                    onTap: busy ? null : changePassword,
                  ),
                  const SizedBox(height: 24),
                  OutlinedButton(
                    onPressed: busy ? null : () => run(widget.app.signOut),
                    child: const Text('退出登录'),
                  ),
                ] else ...[
                  Icon(
                    Icons.account_circle_outlined,
                    size: 64,
                    color: Theme.of(context).colorScheme.primary,
                  ),
                  const SizedBox(height: 20),
                  Text(
                    register ? '创建原片源账号' : '登录后同步片库与参与讨论',
                    textAlign: TextAlign.center,
                    style: Theme.of(context).textTheme.titleLarge,
                  ),
                  const SizedBox(height: 24),
                  TextField(
                    controller: account,
                    autofillHints: const [AutofillHints.username],
                    decoration: const InputDecoration(labelText: '账号'),
                  ),
                  const SizedBox(height: 16),
                  TextField(
                    controller: password,
                    obscureText: true,
                    autofillHints: register
                        ? const [AutofillHints.newPassword]
                        : const [AutofillHints.password],
                    decoration: const InputDecoration(labelText: '密码'),
                    onSubmitted: (_) => busy ? null : submit(),
                  ),
                  if (register) ...[
                    const SizedBox(height: 16),
                    TextField(
                      controller: confirm,
                      obscureText: true,
                      decoration: const InputDecoration(labelText: '确认密码'),
                    ),
                  ],
                  const SizedBox(height: 24),
                  FilledButton(
                    onPressed: busy ? null : submit,
                    child: Text(register ? '注册并登录' : '登录'),
                  ),
                  TextButton(
                    onPressed: busy
                        ? null
                        : () => setState(() {
                            register = !register;
                            error = null;
                          }),
                    child: Text(register ? '已有账号，去登录' : '没有账号，去注册'),
                  ),
                  const SizedBox(height: 12),
                  Text(
                    '账号由当前片源服务提供。本机只加密保存登录会话，不保存密码。',
                    style: TextStyle(
                      color: Theme.of(context).colorScheme.onSurfaceVariant,
                      fontSize: 12,
                    ),
                  ),
                ],
                if (busy) const LinearProgressIndicator(),
                if (error != null)
                  Padding(
                    padding: const EdgeInsets.only(top: 16),
                    child: Text(
                      error!,
                      style: TextStyle(
                        color: Theme.of(context).colorScheme.error,
                      ),
                    ),
                  ),
              ],
            ),
    ),
  );
}

class CloudLibraryPage extends StatefulWidget {
  final AppState app;
  final bool history;
  const CloudLibraryPage({super.key, required this.app, this.history = false});
  @override
  State<CloudLibraryPage> createState() => _CloudLibraryPageState();
}

class _CloudLibraryPageState extends State<CloudLibraryPage> {
  List<Film> films = [];
  int page = 0;
  bool busy = false, more = true;
  String? error;
  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load({bool append = false}) async {
    if (busy) return;
    setState(() {
      busy = true;
      error = null;
    });
    try {
      final api = widget.app.social!;
      final p = append ? page + 1 : 1;
      final rows = widget.history
          ? await api.cloudHistory(page: p)
          : await api.cloudFavorites(page: p);
      if (!mounted) return;
      setState(() {
        final seen = <String>{};
        films = [
          if (append) ...films,
          ...rows,
        ].where((f) => widget.app.allowsFilm(f) && seen.add(f.id)).toList();
        page = p;
        more = rows.isNotEmpty;
      });
    } catch (e) {
      if (mounted) setState(() => error = readableError(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> uploadHistory() async {
    final rows = await widget.app.library.history(widget.app.sourceId);
    if (!mounted) return;
    final yes = await showSettledDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('同步本机观看历史？'),
        content: Text('将向当前原片源账号上传 ${rows.length} 条观看记录及播放进度。'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('开始同步'),
          ),
        ],
      ),
    );
    if (yes != true) return;
    setState(() {
      busy = true;
      error = null;
    });
    var success = false;
    try {
      await widget.app.social!.uploadHistory(rows);
      success = true;
      if (mounted) message(context, '观看历史已同步');
    } catch (e) {
      if (mounted) setState(() => error = readableError(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
    if (success) await load();
  }

  Future<void> uploadFavorites() async {
    final local = await widget.app.library.favorites(widget.app.sourceId);
    if (!mounted) return;
    final yes = await showSettledDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('同步本机收藏到云端？'),
        content: Text('将向原片源账号添加本机收藏中的 ${local.length} 部影片。'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('开始同步'),
          ),
        ],
      ),
    );
    if (yes != true) return;
    setState(() {
      busy = true;
      error = null;
    });
    var success = false;
    try {
      final current = widget.app.session;
      for (final f in local) {
        if (!widget.app.hasAccount || !identical(current, widget.app.session)) {
          throw const FormatException('账号已变化，同步已停止');
        }
        if (int.tryParse(f.id) != null) {
          await widget.app.social!.collect(f.id, true);
        }
      }
      success = true;
      if (mounted) message(context, '收藏同步完成');
    } catch (e) {
      if (mounted) setState(() => error = readableError(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
    if (success) await load();
  }

  Future<void> remove(Film film) async {
    final yes = await showSettledDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('移除云端收藏？'),
        content: Text(film.title),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('移除'),
          ),
        ],
      ),
    );
    if (yes != true) return;
    try {
      await widget.app.social!.collect(film.id, false);
      await load();
    } catch (e) {
      if (mounted) setState(() => error = readableError(e));
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: Text(widget.history ? '云端观看历史' : '云端收藏'),
      actions: [
        IconButton(
          tooltip: widget.history ? '同步本机历史' : '同步本机收藏',
          onPressed: busy
              ? null
              : widget.history
              ? uploadHistory
              : uploadFavorites,
          icon: const Icon(Icons.cloud_upload_outlined),
        ),
      ],
    ),
    body: RefreshIndicator(
      onRefresh: load,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          if (error != null)
            Text(
              error!,
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
          if (busy) const LinearProgressIndicator(),
          if (!busy && films.isEmpty)
            const Padding(
              padding: EdgeInsets.all(32),
              child: Text('云端还没有影片，下拉可刷新'),
            ),
          for (final f in films)
            ListTile(
              leading: SizedBox(width: 44, height: 64, child: Poster(f)),
              title: Text(f.title),
              subtitle: Text(f.remarks),
              trailing: widget.history
                  ? null
                  : IconButton(
                      tooltip: '移除云端收藏',
                      onPressed: busy ? null : () => remove(f),
                      icon: const Icon(Icons.cloud_off_outlined),
                    ),
              onTap: () => Navigator.push(
                context,
                MaterialPageRoute<void>(
                  builder: (_) => MoviePage(app: widget.app, initial: f),
                ),
              ),
            ),
          if (!busy && more && films.isNotEmpty)
            TextButton(
              onPressed: () => load(append: true),
              child: const Text('加载更多'),
            ),
        ],
      ),
    ),
  );
}
