"""src/archive_modules/migration.py — 历史归档时区纠偏与静默自愈迁移。"""

from __future__ import annotations

from pathlib import Path
import sys

from src.archive_modules.io_utils import (
    ArchiveIndexSyncError,
    ArchiveWriteError,
    _fsync_directory,
    _load_month_for_write,
    _locked_file,
    _locked_months,
    _mkdir_durable,
    archive_root,
    parse_jst_datetime,
)
from src.archive_modules.media import _media_subdir
from src.archive_query import _day_cache
from src.logger import log_all


def _get_archive_helper(name: str):
    mod = _archive_mod()
    if mod is None:
        from src import archive as mod
    return getattr(mod, name)


def _archive_mod():
    return sys.modules.get("src.archive")


def _get_archive_root():
    mod = _archive_mod()
    return getattr(mod, "archive_root", archive_root) if mod is not None else archive_root


def _get_sync_all_to_sqlite():
    mod = _archive_mod()
    if mod is None:
        from src import archive as mod
    return mod.sync_all_to_sqlite


def realign_archive_timezones(force: bool = False) -> int:
    """全自动历史数据对齐：扫描全部已归档消息，按 JST (UTC+9) 真实年月纠正跨月错位数据。
    返回修正的消息条数。
    """
    root = _get_archive_root()()
    if not root.is_dir():
        return 0

    marker_file = root / ".timezone_realigned"
    try:
        with _locked_file(_get_archive_helper('_messages_index_lock_path')(), timeout=120):
            if not force and marker_file.exists():
                return 0

            dirty_marker = _get_archive_helper('_messages_index_dirty_path')()
            dirty_was_present = dirty_marker.exists()
            dirty_marked = False
            realigned_count = 0
            for member_path in sorted(root.iterdir()):
                if not member_path.is_dir() or member_path.name.startswith("."):
                    continue
                m_dir = member_path.name
                processed_months: set[tuple[int, int]] = set()
                json_files = sorted(member_path.glob("[0-9]*/[0-9]*/messages.json"))
                for json_file in json_files:
                    try:
                        cur_year = int(json_file.parent.parent.name)
                        cur_month = int(json_file.parent.name)
                    except ValueError:
                        continue
                    source_month = (cur_year, cur_month)
                    if source_month in processed_months:
                        continue
                    processed_months.add(source_month)

                    source_path, msgs = _load_month_for_write(m_dir, cur_year, cur_month)
                    stay_msgs: list[dict] = []
                    moved_records: list[tuple[int, int, dict]] = []
                    for message in msgs:
                        published_at = message.get("published_at") or message.get("updated_at") or ""
                        try:
                            dt = parse_jst_datetime(published_at)
                        except Exception:
                            stay_msgs.append(message)
                            continue
                        if (dt.year, dt.month) == source_month:
                            stay_msgs.append(message)
                        else:
                            moved_records.append((dt.year, dt.month, dict(message)))

                    if not moved_records:
                        continue

                    target_months = {(year, month) for year, month, _ in moved_records}
                    with _locked_months(m_dir, target_months | {source_month}):
                        # Re-read after all relevant month locks are held.
                        source_path, msgs = _load_month_for_write(m_dir, cur_year, cur_month)
                        stay_msgs = []
                        moved_records = []
                        for message in msgs:
                            published_at = message.get("published_at") or message.get("updated_at") or ""
                            try:
                                dt = parse_jst_datetime(published_at)
                            except Exception:
                                stay_msgs.append(message)
                                continue
                            if (dt.year, dt.month) == source_month:
                                stay_msgs.append(message)
                            else:
                                moved_records.append((dt.year, dt.month, dict(message)))
                        if not moved_records:
                            continue

                        if not dirty_marked:
                            if not _get_archive_helper('_mark_messages_index_dirty')():
                                raise ArchiveWriteError("无法建立索引恢复标记，拒绝迁移归档")
                            dirty_marked = True

                        target_groups: dict[tuple[int, int], list[dict]] = {}
                        for target_year, target_month, message in moved_records:
                            target_month_dir = member_path / f"{target_year:04d}" / f"{target_month:02d}"
                            local_file = message.get("_local_file")
                            if local_file:
                                old_path = member_path / local_file
                                new_path = target_month_dir / _media_subdir(message.get("type", "")) / Path(local_file).name
                                if old_path.exists() and old_path != new_path:
                                    _mkdir_durable(new_path.parent)
                                    if not new_path.exists():
                                        import shutil
                                        shutil.move(str(old_path), str(new_path))
                                        _fsync_directory(old_path.parent)
                                        _fsync_directory(new_path.parent)
                                if new_path.is_file():
                                    message["_local_file"] = new_path.relative_to(member_path).as_posix()
                            target_groups.setdefault((target_year, target_month), []).append(message)

                        # Write destinations first. A restart can safely merge these by ID again.
                        for (target_year, target_month), records in target_groups.items():
                            target_path, target_msgs = _load_month_for_write(m_dir, target_year, target_month)
                            by_id = {str(item.get("id", "")): item for item in target_msgs}
                            for record in records:
                                rid = str(record.get("id", ""))
                                if rid:
                                    by_id[rid] = {**by_id.get(rid, {}), **record}
                            _get_archive_helper('_atomic_write_json')(
                                target_path,
                                sorted(by_id.values(), key=lambda item: item.get("updated_at", "")),
                            )

                        # Remove moved messages only after every destination is durable.
                        _get_archive_helper('_atomic_write_json')(source_path, stay_msgs)
                        if not stay_msgs:
                            source_path.unlink(missing_ok=True)
                            try:
                                source_path.parent.rmdir()
                                year_dir = source_path.parent.parent
                                if year_dir.exists() and not any(year_dir.iterdir()):
                                    year_dir.rmdir()
                            except OSError:
                                pass

                        for (target_year, target_month), records in target_groups.items():
                            if not _get_archive_helper('_save_msgs_to_sqlite')(m_dir, target_year, target_month, records):
                                raise ArchiveIndexSyncError("时区迁移已写入 JSON，SQLite 索引待修复")
                        realigned_count += len(moved_records)

            if dirty_marked and not dirty_was_present:
                _get_archive_helper('_clear_messages_index_dirty')()
            _day_cache.clear()
            marker_file.touch(exist_ok=True)
    except ArchiveWriteError:
        raise
    except OSError as exc:
        raise ArchiveWriteError(f"时区迁移写入失败: {type(exc).__name__}") from exc

    if realigned_count > 0:
        log_all(f"🕒 历史归档时区自动自愈完成：已纠正 {realigned_count} 条跨月时区错位消息至 JST 年月")
    return realigned_count
