"""选品浏览记忆；状态直接保存在可回滚的操作记录内。"""

import logging

from . import core, repair


DEFAULTS = {"filename": "", "filter": "全部商品", "include_hidden": False,
            "sort_by": "采集时间", "sort_order": "降序"}
FILTERS = ("全部商品", "AI 推荐", "关键词推荐")
SORTS = ("采集时间", "发布时间", "价格", "关键词命中数")
ORDERS = ("降序", "升序")
_LOGGER = logging.getLogger("gamefixkit.preferences")
_LOGGER.addHandler(logging.NullHandler())
_LOGGER.propagate = False


def valid_result_filename(name):
    return (isinstance(name, str) and len(name) <= 255 and name.endswith(".jsonl")
            and not any(part in name for part in ("/", "\\", ".."))
            and not any(ord(char) < 32 for char in name))


def validate(values):
    if (not isinstance(values, dict) or set(values) != set(DEFAULTS)
            or not isinstance(values["filename"], str) or len(values["filename"]) > 255
            or any(ord(char) < 32 for char in values["filename"])
            or (values["filename"] and not valid_result_filename(values["filename"]))
            or values["filter"] not in FILTERS or values["sort_by"] not in SORTS
            or values["sort_order"] not in ORDERS or type(values["include_hidden"]) is not bool):
        raise ValueError("浏览记忆格式无效")
    return dict(values)


def load():
    if not core.backup_db_path(create=False).exists():
        return dict(DEFAULTS)
    store = core.BackupStore(read_only=True, timeout=.1)
    try:
        row = store.latest_applied("market_preferences", "results")
        return validate(row["after"]) if row else dict(DEFAULTS)
    finally:
        store.close()


def save(values, *, dry_run=False):
    values = validate(values)
    if dry_run:
        return 0
    before = load()
    if values == before:
        return 0
    executor = repair.Executor(logger=_LOGGER, store_timeout=.1)
    try:
        return executor._record("market_preferences", "results", before=before, after=values, note="选品结果集与筛选记忆")
    finally:
        executor.store.close()
