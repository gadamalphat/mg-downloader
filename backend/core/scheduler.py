"""Task scheduling and execution for MGTV downloads."""
from datetime import datetime
import time

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from core.database import dict_fetchall, get_db, get_download_path, get_task_download_path
from core.downloader import (
    classify_download_error,
    download_video,
    normalize_mgtv_url,
    normalize_download_error,
    resolve_picker_source,
)


scheduler = AsyncIOScheduler()
MAX_ATTEMPTS_PER_ITEM = 3


async def set_task_progress(
    task_id: int,
    *,
    progress_percent: float,
    progress_text: str,
    current_video: str = "",
    completed_videos: int = 0,
    failed_videos: int = 0,
):
    """Persist task progress updates."""
    db = await get_db()
    await db.execute(
        """
        UPDATE tasks
        SET progress_percent = ?,
            progress_text = ?,
            current_video = ?,
            completed_videos = ?,
            failed_videos = ?,
            updated_at = datetime('now','localtime')
        WHERE id = ?
        """,
        (
            max(0.0, min(100.0, progress_percent)),
            progress_text,
            current_video,
            completed_videos,
            failed_videos,
            task_id,
        ),
    )
    await db.commit()
    await db.close()


def should_fallback_to_auto(error_code: str, quality_in_use: str) -> bool:
    """Whether this failure should trigger quality fallback."""
    return error_code == "format_unavailable" and quality_in_use != "AUTO"


async def execute_task(task_id: int, retry_failed_only: bool = False):
    """Execute one MGTV download task."""
    db = await get_db()
    cursor = await db.execute(
        "SELECT * FROM tasks WHERE id = ? AND enabled = 1",
        (task_id,),
    )
    task = await cursor.fetchone()
    if not task:
        await db.close()
        return

    task_dict = dict(task)
    normalized_task_url = normalize_mgtv_url(task_dict.get("url", ""))
    if normalized_task_url and normalized_task_url != task_dict.get("url"):
        await db.execute(
            """
            UPDATE tasks
            SET url = ?,
                source_url = CASE
                    WHEN source_url IS NULL OR source_url = '' OR source_url = url THEN ?
                    ELSE source_url
                END,
                updated_at = datetime('now','localtime')
            WHERE id = ?
            """,
            (normalized_task_url, normalized_task_url, task_id),
        )
        await db.commit()
        task_dict["url"] = normalized_task_url
        if not task_dict.get("source_url") or task_dict.get("source_url") == task.get("url"):
            task_dict["source_url"] = normalized_task_url

    item_cursor = await db.execute(
        "SELECT * FROM task_items WHERE task_id = ? ORDER BY item_order ASC, id ASC",
        (task_id,),
    )
    all_items = await dict_fetchall(item_cursor)
    if all_items:
        changed = False
        for item in all_items:
            old_url = item.get("url", "")
            new_url = normalize_mgtv_url(old_url)
            if new_url and new_url != old_url and item.get("id") is not None:
                await db.execute("UPDATE task_items SET url = ? WHERE id = ?", (new_url, item["id"]))
                item["url"] = new_url
                changed = True
        if changed:
            await db.commit()

    has_item_rows = bool(all_items)
    if not has_item_rows:
        try:
            resolved = await resolve_picker_source(task_dict["url"])
        except Exception:
            resolved = None

        resolved_items = list((resolved or {}).get("items") or [])
        if resolved_items:
            for index, resolved_item in enumerate(resolved_items):
                await db.execute(
                    """
                    INSERT INTO task_items (task_id, item_order, item_id, title, url, duration, thumbnail)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        task_id,
                        resolved_item.get("order", index),
                        resolved_item.get("id", ""),
                        resolved_item.get("title", ""),
                        resolved_item.get("url", "") or task_dict["url"],
                        int(resolved_item.get("duration") or 0),
                        resolved_item.get("thumbnail", ""),
                    ),
                )
            await db.execute(
                """
                UPDATE tasks
                SET source_type = ?,
                    source_title = ?,
                    source_url = ?,
                    items_total = ?,
                    total_videos = ?,
                    updated_at = datetime('now','localtime')
                WHERE id = ?
                """,
                (
                    (resolved or {}).get("source_type", task_dict.get("source_type") or "video"),
                    (resolved or {}).get("source_title", task_dict.get("source_title") or task_dict["url"]),
                    (resolved or {}).get("source_url", task_dict.get("source_url") or task_dict["url"]),
                    len(resolved_items),
                    len(resolved_items),
                    task_id,
                ),
            )
            await db.commit()
            item_cursor = await db.execute(
                "SELECT * FROM task_items WHERE task_id = ? ORDER BY item_order ASC, id ASC",
                (task_id,),
            )
            all_items = await dict_fetchall(item_cursor)
            has_item_rows = bool(all_items)

    if not has_item_rows:
        all_items = [
            {
                "id": None,
                "item_id": "",
                "title": task_dict.get("name") or task_dict["url"],
                "url": task_dict["url"],
                "duration": 0,
                "thumbnail": "",
                "status": "pending",
                "attempts": 0,
            }
        ]

    if retry_failed_only and has_item_rows:
        process_items = [item for item in all_items if item.get("status") == "failed"]
    else:
        process_items = list(all_items)

    if not process_items:
        await db.close()
        return

    total_videos = len(all_items)
    quality = task_dict.get("quality", "1080")
    download_path = get_task_download_path(
        await get_download_path(),
        task_dict.get("name"),
    )
    now_text = datetime.now().isoformat()

    if has_item_rows:
        if retry_failed_only:
            process_ids = [item["id"] for item in process_items if item.get("id") is not None]
            if process_ids:
                placeholders = ",".join(["?"] * len(process_ids))
                await db.execute(
                    f"""
                    UPDATE task_items
                    SET status = 'pending',
                        error_msg = '',
                        attempts = 0,
                        quality_used = '',
                        last_error_code = ''
                    WHERE id IN ({placeholders})
                    """,
                    process_ids,
                )
        else:
            await db.execute(
                """
                UPDATE task_items
                SET status = 'pending',
                    error_msg = '',
                    attempts = 0,
                    quality_used = '',
                    last_error_code = ''
                WHERE task_id = ?
                """,
                (task_id,),
            )

    if retry_failed_only and has_item_rows:
        completed_before_cursor = await db.execute(
            "SELECT COUNT(*) FROM task_items WHERE task_id = ? AND status = 'completed'",
            (task_id,),
        )
        completed_before = int((await completed_before_cursor.fetchone())[0])
    else:
        completed_before = 0

    await db.execute(
        """
        UPDATE tasks
        SET status = 'running',
            progress_percent = ?,
            progress_text = ?,
            current_video = '',
            total_videos = ?,
            completed_videos = ?,
            failed_videos = 0,
            skipped_videos = 0,
            last_error = '',
            updated_at = datetime('now','localtime')
        WHERE id = ?
        """,
        (
            (completed_before / max(1, total_videos)) * 100.0,
            f"{completed_before}/{total_videos}",
            total_videos,
            completed_before,
            task_id,
        ),
    )
    await db.commit()

    completed_new = 0
    failed_new = 0
    last_error = ""

    try:
        for index, item in enumerate(process_items):
            title = item.get("title") or f"Episode {index + 1}"
            progress_state = {"percent": 0.0, "last_update": 0.0}
            item_attempts = 0
            quality_used = quality
            error_code = ""
            error_message = ""
            success = False

            async def progress_callback(event: dict):
                now_ts = time.monotonic()
                if (
                    event.get("status") == "downloading"
                    and now_ts - progress_state["last_update"] < 1.0
                ):
                    return
                progress_state["last_update"] = now_ts

                if event.get("status") == "downloading":
                    raw_percent = str(event.get("percent", "0")).replace("%", "").strip()
                    try:
                        progress_state["percent"] = max(0.0, min(100.0, float(raw_percent)))
                    except ValueError:
                        progress_state["percent"] = 0.0
                elif event.get("status") == "finished":
                    progress_state["percent"] = 100.0

                item_processed_base = completed_before + completed_new + failed_new
                overall_percent = (
                    (item_processed_base + progress_state["percent"] / 100.0)
                    / max(1, total_videos)
                ) * 100.0
                await set_task_progress(
                    task_id,
                    progress_percent=overall_percent,
                    progress_text=f"{item_processed_base}/{total_videos}",
                    current_video=title,
                    completed_videos=completed_before + completed_new,
                    failed_videos=failed_new,
                )

            use_auto_quality = False
            while item_attempts < MAX_ATTEMPTS_PER_ITEM:
                item_attempts += 1
                quality_used = "AUTO" if use_auto_quality else quality
                try:
                    result = await download_video(
                        url=item["url"],
                        output_dir=download_path,
                        quality=quality_used,
                        progress_callback=progress_callback,
                        custom_title=title,
                        episode_order=item.get("item_order", index + 1),
                    )
                    success = True
                    completed_new += 1
                    await db.execute(
                        """
                        INSERT INTO downloads
                        (task_id, video_id, title, file_path, thumbnail, quality, status, downloaded_at)
                        VALUES (?, ?, ?, ?, ?, ?, 'completed', datetime('now','localtime'))
                        """,
                        (
                            task_id,
                            result.get("video_id", "") or item.get("item_id", ""),
                            result.get("title", "") or title,
                            result.get("file_path", ""),
                            result.get("thumbnail", "") or item.get("thumbnail", ""),
                            quality_used,
                        ),
                    )
                    if item.get("id") is not None:
                        await db.execute(
                            """
                            UPDATE task_items
                            SET status = 'completed',
                                error_msg = '',
                                attempts = ?,
                                quality_used = ?,
                                last_error_code = ''
                            WHERE id = ?
                            """,
                            (item_attempts, quality_used, item["id"]),
                        )
                    await db.commit()
                    break
                except Exception as exc:
                    error_code = classify_download_error(exc)
                    error_message = normalize_download_error(exc)
                    last_error = error_message
                    if should_fallback_to_auto(error_code, quality_used):
                        use_auto_quality = True
                    if item_attempts >= MAX_ATTEMPTS_PER_ITEM:
                        break

            if not success:
                failed_new += 1
                if item.get("id") is not None:
                    await db.execute(
                        """
                        UPDATE task_items
                        SET status = 'failed',
                            error_msg = ?,
                            attempts = ?,
                            quality_used = ?,
                            last_error_code = ?
                        WHERE id = ?
                        """,
                        (
                            error_message or "下载失败",
                            item_attempts,
                            quality_used,
                            error_code,
                            item["id"],
                        ),
                    )
                    await db.commit()

            processed_count = completed_before + completed_new + failed_new
            await set_task_progress(
                task_id,
                progress_percent=(processed_count / max(1, total_videos)) * 100.0,
                progress_text=f"{processed_count}/{total_videos}",
                current_video=title,
                completed_videos=completed_before + completed_new,
                failed_videos=failed_new,
            )

        if has_item_rows:
            completed_cursor = await db.execute(
                "SELECT COUNT(*) FROM task_items WHERE task_id = ? AND status = 'completed'",
                (task_id,),
            )
            failed_cursor = await db.execute(
                "SELECT COUNT(*) FROM task_items WHERE task_id = ? AND status = 'failed'",
                (task_id,),
            )
            total_completed = int((await completed_cursor.fetchone())[0])
            total_failed = int((await failed_cursor.fetchone())[0])
        else:
            total_completed = completed_before + completed_new
            total_failed = failed_new

        final_status = "completed" if total_completed > 0 else "failed"
        processed_count = min(total_videos, total_completed + total_failed)
        await db.execute(
            """
            UPDATE tasks
            SET status = ?,
                progress_percent = 100,
                progress_text = ?,
                current_video = '',
                completed_videos = ?,
                failed_videos = ?,
                skipped_videos = 0,
                last_run_at = ?,
                last_error = ?,
                updated_at = datetime('now','localtime')
            WHERE id = ?
            """,
            (
                final_status,
                f"{processed_count}/{total_videos}",
                total_completed,
                total_failed,
                now_text,
                last_error,
                task_id,
            ),
        )
        await db.commit()
    except Exception as exc:
        await db.execute(
            """
            UPDATE tasks
            SET status = 'failed',
                progress_text = '下载失败',
                last_error = ?,
                updated_at = datetime('now','localtime')
            WHERE id = ?
            """,
            (normalize_download_error(exc), task_id),
        )
        await db.commit()
    finally:
        await db.close()


async def load_scheduled_tasks():
    """Load all cron tasks into the scheduler."""
    db = await get_db()
    cursor = await db.execute(
        """
        SELECT id, cron_expr
        FROM tasks
        WHERE enabled = 1 AND schedule_type = 'cron' AND cron_expr IS NOT NULL
        """
    )
    tasks = await cursor.fetchall()
    await db.close()

    for task in tasks:
        task_id = task[0]
        cron_expr = task[1]
        try:
            parts = cron_expr.split()
            if len(parts) == 5:
                trigger = CronTrigger(
                    minute=parts[0],
                    hour=parts[1],
                    day=parts[2],
                    month=parts[3],
                    day_of_week=parts[4],
                )
                scheduler.add_job(
                    execute_task,
                    trigger,
                    args=[task_id],
                    id=f"task_{task_id}",
                    replace_existing=True,
                )
        except Exception:
            continue


def start_scheduler():
    """Start the scheduler."""
    if not scheduler.running:
        scheduler.start()


def stop_scheduler():
    """Stop the scheduler."""
    if scheduler.running:
        scheduler.shutdown()
