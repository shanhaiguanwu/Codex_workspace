import 'package:flutter/material.dart';

import '../app_state.dart';
import '../domain/social.dart';
import 'common.dart';
import 'account_page.dart';

class CommentsPage extends StatefulWidget {
  final AppState app;
  final String filmId, title;
  final FilmComment? parent;
  const CommentsPage({
    super.key,
    required this.app,
    required this.filmId,
    required this.title,
    this.parent,
  });
  @override
  State<CommentsPage> createState() => _CommentsPageState();
}

class _CommentsPageState extends State<CommentsPage> {
  List<FilmComment> rows = [];
  final input = TextEditingController();
  int page = 0;
  bool busy = false, sending = false, more = false;
  String? error;
  @override
  void initState() {
    super.initState();
    load();
  }

  @override
  void dispose() {
    input.dispose();
    super.dispose();
  }

  Future<void> load({bool append = false}) async {
    if (busy) return;
    setState(() {
      busy = true;
      error = null;
    });
    try {
      final result = await widget.app.social!.comments(
        widget.filmId,
        page: append ? page + 1 : 1,
        parent: widget.parent?.id,
      );
      if (!mounted) return;
      setState(() {
        final seen = <String>{};
        rows = [
          if (append) ...rows,
          ...result.items,
        ].where((r) => seen.add(r.id)).toList();
        page = result.page;
        more = result.hasMore;
      });
    } catch (e) {
      if (mounted) setState(() => error = readableError(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> send() async {
    final text = input.text.trim();
    if (text.isEmpty || sending) return;
    if (!widget.app.hasAccount) {
      await Navigator.push(
        context,
        MaterialPageRoute<void>(builder: (_) => AccountPage(app: widget.app)),
      );
      if (mounted) setState(() {});
      return;
    }
    setState(() => sending = true);
    try {
      await widget.app.social!.publishComment(
        widget.filmId,
        text,
        parent: widget.parent?.id,
      );
      input.clear();
      await load();
    } catch (e) {
      if (mounted) setState(() => error = readableError(e));
    } finally {
      if (mounted) setState(() => sending = false);
    }
  }

  Future<void> action(FilmComment comment, String value) async {
    if (!widget.app.hasAccount) {
      await Navigator.push(
        context,
        MaterialPageRoute<void>(builder: (_) => AccountPage(app: widget.app)),
      );
      return;
    }
    final yes = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(value == 'delete' ? '删除这条评论？' : '向片源服务举报这条评论？'),
        content: Text(
          comment.content,
          maxLines: 4,
          overflow: TextOverflow.ellipsis,
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('确认'),
          ),
        ],
      ),
    );
    if (yes != true) return;
    try {
      if (value == 'delete') {
        await widget.app.social!.deleteComment(comment.id);
        await load();
      } else {
        await widget.app.social!.reportComment(comment.id);
        if (mounted) message(context, '已提交举报');
      }
    } catch (e) {
      if (mounted) setState(() => error = readableError(e));
    }
  }

  Widget tile(FilmComment r, {bool parent = false}) => Padding(
    padding: const EdgeInsets.only(bottom: 12),
    child: Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const CircleAvatar(
                radius: 16,
                child: Icon(Icons.person_outline, size: 18),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  r.name,
                  style: const TextStyle(fontWeight: FontWeight.w600),
                ),
              ),
              if (!parent)
                PopupMenuButton<String>(
                  onSelected: (v) => action(r, v),
                  itemBuilder: (_) => [
                    if (widget.app.hasAccount &&
                        r.userId.isNotEmpty &&
                        r.userId == widget.app.session!.userId)
                      const PopupMenuItem(value: 'delete', child: Text('删除')),
                    const PopupMenuItem(value: 'report', child: Text('举报')),
                  ],
                ),
            ],
          ),
          const SizedBox(height: 12),
          Text(r.content, style: const TextStyle(height: 1.5)),
          if (r.time.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(
                r.time,
                style: TextStyle(
                  color: Theme.of(context).colorScheme.onSurfaceVariant,
                  fontSize: 11,
                ),
              ),
            ),
          if (!parent && widget.parent == null)
            TextButton(
              onPressed: () async {
                await Navigator.push(
                  context,
                  MaterialPageRoute<void>(
                    builder: (_) => CommentsPage(
                      app: widget.app,
                      filmId: widget.filmId,
                      title: widget.title,
                      parent: r,
                    ),
                  ),
                );
                await load();
              },
              child: Text(r.replies > 0 ? '${r.replies} 条回复' : '回复'),
            ),
          ],
        ),
      ),
    ),
  );
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(widget.parent == null ? '影友讨论' : '回复讨论')),
    body: SafeArea(
      child: Column(
        children: [
          Expanded(
            child: RefreshIndicator(
              onRefresh: load,
              child: ListView(
                padding: const EdgeInsets.all(16),
                children: [
                  if (widget.parent != null) tile(widget.parent!, parent: true),
                  if (error != null)
                    Padding(
                      padding: const EdgeInsets.all(12),
                      child: Text(
                        error!,
                        style: TextStyle(
                          color: Theme.of(context).colorScheme.error,
                        ),
                      ),
                    ),
                  if (busy) const LinearProgressIndicator(),
                  if (!busy && rows.isEmpty)
                    const Padding(
                      padding: EdgeInsets.all(32),
                      child: Text('还没有讨论，来聊聊这部影片吧'),
                    ),
                  for (final r in rows) tile(r),
                  if (more && !busy)
                    TextButton(
                      onPressed: () => load(append: true),
                      child: const Text('加载更多'),
                    ),
                ],
              ),
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                Expanded(
                  child: TextField(
                    controller: input,
                    minLines: 1,
                    maxLines: 4,
                    maxLength: 1000,
                    decoration: InputDecoration(
                      hintText: widget.parent == null ? '写下观影感受…' : '回复讨论…',
                      counterText: '',
                    ),
                  ),
                ),
                const SizedBox(width: 10),
                FilledButton(
                  onPressed: sending ? null : send,
                  child: Text(sending ? '发送中' : '发送'),
                ),
              ],
            ),
          ),
        ],
      ),
    ),
  );
}
