"""命令行入口：scan / games / plan / repair / rollback / selftest / gui。"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from . import catalog, core, detect, repair

STATUS_MARK = {"ok": "[OK]", "warn": "[!!]", "error": "[XX]", "info": "[i]"}


def _print_findings(report: dict) -> None:
    sysinfo = report["system"]
    print(f"\n== {catalog.APP_NAME} {catalog.APP_VERSION} 体检 ==")
    print(f"系统: {sysinfo['os']} | 管理员: {'是' if sysinfo['admin'] else '否'} | "
          f"系统盘剩余: {core.format_bytes(sysinfo['disk_free'])}")
    print(f"待重启: {'是' if sysinfo['pending_reboot'] else '否'} | 生成时间: {sysinfo['generated_at']}")
    last_cat = None
    for f in report["findings"]:
        if f["category"] != last_cat:
            print(f"\n-- {f['category']} --")
            last_cat = f["category"]
        mark = STATUS_MARK.get(f["status"], "?")
        repair_hint = f"  [可修复: {f['repair_id']}]" if f.get("repair_id") else ""
        print(f" {mark} {f['title']}: {f['detail']}{repair_hint}")
    games = report.get("games", [])
    print(f"\n-- 游戏库 --\n 共 {len(games)} 个（详情: python -m gamefixkit games）")
    problems = [f for f in report["findings"] if f["status"] in ("warn", "error")]
    print(f"\n结论: {len(problems)} 项需要关注。")


def _print_games(games: list[detect.Game]) -> None:
    print(f"\n共 {len(games)} 个游戏：")
    last_store = None
    for g in games:
        if g.store != last_store:
            print(f"\n-- {g.store} --")
            last_store = g.store
        print(f"  {'[OK]' if g.exists else '[缺失]'} {g.name}\n         {g.path}")


def cmd_scan(args) -> int:
    report = detect.detect(deep=args.deep)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_findings(report)
    return 0


def cmd_games(args) -> int:
    games = detect.scan_games()
    if args.json:
        print(json.dumps([g.to_dict() for g in games], ensure_ascii=False, indent=2))
    else:
        _print_games(games)
    return 0


def cmd_game_check(args) -> int:
    from .game_checks import inspect_game

    report = inspect_game(args.path, store=args.store)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"游戏专项（只读）：{report['path']}\n{report['detail']}")
        print(report['guidance'])
        for item in report["executables"]:
            print(f"  {item['path']}: {item.get('architecture', item.get('error', '未知'))}")
            for hint in item.get("runtime_hints", []):
                print("    " + hint)
        for limit in report["limitations"]:
            print("范围：" + limit)
        if not report["coverage"]["complete"]:
            print("目录检查未覆盖全部内容（存在限额、链接或读取失败）；详情见 --json")
    return 0 if report["exists"] else 1


def cmd_plan(args) -> int:
    report = detect.detect()
    if args.json:
        out = {rid: {"title": p.title, "requires_admin": p.requires_admin,
                     "requires_reboot": p.requires_reboot,
                     "offline_ok": p.offline_ok,
                     "risk": p.risk,
                     "steps": repair.concrete_steps(rid, report)}
               for rid, p in repair.PLANS.items()}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    print(f"\n== 可执行的修复项（共 {len(repair.PLANS)} 个）==")
    for rid, plan in repair.PLANS.items():
        print(f"\n[{rid}] {plan.title}")
        print(f"  管理员: {'需要' if plan.requires_admin else '不需要'} | "
              f"重启: {'需要' if plan.requires_reboot else '不需要'} | 离线包: {'支持' if plan.offline_ok else '否'}")
        print(f"  风险: {plan.risk}")
        for step in repair.concrete_steps(rid, report):
            print(f"    - {step}")
    return 0


def cmd_repair(args) -> int:
    rid = repair.normalize_repair_id(args.repair_id)
    plan = repair.PLANS[rid]
    if plan.requires_admin and not core.is_admin() and not args.dry_run:
        print(f"「{plan.title}」需要管理员权限，正在请求提权（UAC 弹窗）…")
        argv = [a for a in sys.argv[1:]]
        if not core.relaunch_elevated(argv):
            print("提权失败/被取消。可右键以管理员身份运行终端后重试。")
            return 3
        return 0
    executor = repair.Executor(
        dry_run=args.dry_run, assume_yes=args.yes, offline_dir=args.offline_dir,
        allow_unpinned=args.allow_unpinned, proxy=args.proxy,
        network_reset_ok=args.i_understand_network_reset,
        pagefile_ok=args.i_understand_pagefile_change,
        dns_ok=args.i_understand_dns_change, desktop_ok=args.i_understand_desktop_change,
        interface=args.interface, destination=args.destination,
    )
    try:
        result = executor.repair(rid, detect.detect())
    except repair.NeedElevation as exc:
        print(f"需要管理员: {exc}")
        return 3
    except repair.RepairAborted as exc:
        print(f"已中止: {exc}")
        return 1
    finally:
        try:
            if executor.store is not None:
                executor.store.close()
        except Exception:  # noqa: BLE001
            pass
    prefix = "[dry-run] " if args.dry_run else ""
    print(f"\n{prefix}修复结果: {rid}")
    for item in result.executed:
        print(f"  OK  {item}")
    for item in result.skipped:
        print(f"  --  {item}")
    for item in result.failed:
        print(f"  XX  {item}")
    if plan.requires_reboot and result.ok and not args.dry_run:
        print("\n注意: 该修复需要重启后生效。")
    if result.operation_ids:
        print("已记录备份操作: " + ", ".join(f"#{i}" for i in result.operation_ids) +
              "（回滚: python -m gamefixkit rollback --last）")
    return 0 if result.ok else 2


def cmd_rollback(args) -> int:
    if args.list:
        if args.dry_run and not core.backup_db_path(create=False).exists():
            print("暂无操作记录")
            return 0
        store = core.BackupStore(read_only=args.dry_run)
        try:
            ops = store.list(limit=args.limit)
        finally:
            store.close()
        if not ops:
            print("暂无操作记录")
            return 0
        print(f"{'ID':>4}  {'时间':<19}  {'类型':<10}  {'状态':<12}  目标")
        for op in ops:
            print(f"{op['id']:>4}  {op['ts']:<19}  {op['kind']:<10}  {op['status']:<12}  {op['target']}")
        return 0
    return repair.rollback(op_id=args.op, last=args.last, dry_run=args.dry_run,
                           configuration_ok=args.i_understand_configuration_rollback)


def cmd_config_snapshot(args) -> int:
    module = repair.CONFIGURATION_ACTIONS[args.kind]
    try:
        if args.kind == "dns-auto":
            if not args.interface:
                raise ValueError("需要--interface GUID")
            state = module.snapshot(interface=args.interface)
        elif args.kind == "desktop-migrate":
            if not args.destination:
                raise ValueError("需要--destination新目录")
            state = module.snapshot(destination=args.destination)
        else:
            state = module.snapshot()
        print(json.dumps(state, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError) as exc:
        print(f"无法创建只读配置快照: {exc}")
        return 1


def cmd_selftest(args) -> int:
    from .selftest import run_selftest
    return run_selftest(verbose=not args.quiet)


def cmd_gui(args) -> int:
    from .ui import run_gui
    return run_gui(smoke=args.smoke)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="gamefixkit", description="个人使用的游戏运行环境体检与修复工具")
    p.add_argument("--version", action="version", version=f"{catalog.APP_NAME} {catalog.APP_VERSION}")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("scan", help="只读体检")
    s.add_argument("--json", action="store_true")
    s.add_argument("--deep", action="store_true", help="附加只读深度检查（winsock 目录等）")
    s.set_defaults(func=cmd_scan)

    s = sub.add_parser("games", help="扫描已安装游戏")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_games)

    s = sub.add_parser("game-check", help="只读检查指定游戏目录的 EXE 架构、依赖线索及平台验证指引")
    s.add_argument("path", help="用户选定的游戏目录，不执行其中的文件")
    s.add_argument("--store", default="", help="所属平台，如 Steam/Epic")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_game_check)

    s = sub.add_parser("plan", help="列出修复项与风险")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_plan)

    s = sub.add_parser("repair", help="执行修复（需管理员，会先备份）")
    s.add_argument("repair_id", help="修复项 id（见 plan）")
    s.add_argument("--dry-run", action="store_true", help="只打印计划，不做任何修改")
    s.add_argument("--yes", action="store_true", help="跳过交互确认")
    s.add_argument("--offline-dir", help="本地安装包目录（免联网）")
    s.add_argument("--allow-unpinned", action="store_true", help="允许没有有效 Authenticode 的安装包")
    s.add_argument("--proxy", help="下载代理，如 http://127.0.0.1:7897")
    s.add_argument("--i-understand-network-reset", action="store_true", help="网络栈重置的必要确认（高风险）")
    s.add_argument("--i-understand-pagefile-change", action="store_true")
    s.add_argument("--i-understand-dns-change", action="store_true")
    s.add_argument("--i-understand-desktop-change", action="store_true")
    s.add_argument("--interface", help="DNS操作的唯一接口GUID，不改其它接口")
    s.add_argument("--destination", help="桌面复制的全新本地目标目录")
    s.set_defaults(func=cmd_repair)

    s = sub.add_parser("rollback", help="回滚已记录的操作")
    s.add_argument("--list", action="store_true")
    s.add_argument("--limit", type=int, default=20)
    s.add_argument("--last", action="store_true", help="回滚最后一条 applied 操作")
    s.add_argument("--op", type=int, help="回滚指定操作 id")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--i-understand-configuration-rollback", action="store_true")
    s.set_defaults(func=cmd_rollback)

    s = sub.add_parser("config-snapshot", help="只读查看完整配置及备份范围，不写备份库")
    s.add_argument("kind", choices=sorted(repair.CONFIGURATION_ACTIONS))
    s.add_argument("--interface")
    s.add_argument("--destination")
    s.set_defaults(func=cmd_config_snapshot)

    s = sub.add_parser("selftest", help="自检（不修改系统，除 HKCU 测试键）")
    s.add_argument("--quiet", action="store_true")
    s.set_defaults(func=cmd_selftest)

    s = sub.add_parser("gui", help="图形界面")
    s.add_argument("--smoke", action="store_true", help="构造界面后自动关闭（自动化测试用）")
    s.set_defaults(func=cmd_gui)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except repair.RepairAborted as exc:
        print(f"错误: {exc}")
        return 1
    except KeyboardInterrupt:
        print("\n已取消")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
