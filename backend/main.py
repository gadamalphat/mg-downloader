"""FastAPI application entrypoint for MGTV Downloader."""
from contextlib import asynccontextmanager
from datetime import datetime
import logging
import os
import subprocess
import time
from typing import Optional

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from yt_dlp.cookies import SUPPORTED_BROWSERS, YoutubeDLCookieJar, extract_cookies_from_browser

from core.database import (
    COOKIE_FILE,
    DEFAULT_DOWNLOAD_PATH,
    dict_fetchall,
    get_cookie_file,
    get_db,
    get_download_path,
    init_db,
)
from core.browser_sync import open_managed_browser, read_managed_browser_cookies, save_cookies_to_file
from core.downloader import download_video, get_video_info, resolve_picker_source, search_picker_candidates, normalize_mgtv_url
from core.scheduler import execute_task, load_scheduled_tasks, scheduler, start_scheduler, stop_scheduler


@asynccontextmanager
async def lifespan(app):
    await init_db()
    await load_scheduled_tasks()
    start_scheduler()
    yield
    stop_scheduler()


app = FastAPI(title="MGTV Downloader", version="1.0.0", lifespan=lifespan)
logger = logging.getLogger("picker")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class TaskCreate(BaseModel):
    url: str
    name: Optional[str] = None
    schedule_type: str = "once"
    cron_expr: Optional[str] = None
    quality: str = "1080"


class TaskUpdate(BaseModel):
    name: Optional[str] = None
    enabled: Optional[bool] = None
    cron_expr: Optional[str] = None
    quality: Optional[str] = None


class SettingUpdate(BaseModel):
    key: str
    value: str


class PickerResolveRequest(BaseModel):
    url: str


class PickerSearchRequest(BaseModel):
    query: str
    limit: int = 20
    search_type: str = "global"
    filters: dict = Field(default_factory=dict)


class BatchTaskItem(BaseModel):
    id: str = ""
    title: str
    url: str
    duration: int = 0
    thumbnail: str = ""
    order: int = 0


class BatchTaskCreate(BaseModel):
    name: Optional[str] = None
    quality: str = "1080"
    source_type: str = "video"
    source_title: str = ""
    source_url: str
    items: list[BatchTaskItem] = Field(default_factory=list)


class BrowserCookieSyncRequest(BaseModel):
    browser: str = "chrome"
    profile: Optional[str] = None
    force_close: bool = False


class CookieTextUploadRequest(BaseModel):
    content: str


class ManagedCookieSyncRequest(BaseModel):
    commit: bool = True


def ensure_items(payload: BatchTaskCreate):
    if not payload.items:
        raise HTTPException(400, "Please select at least one item before creating a batch task.")


@app.get("/api/tasks")
async def list_tasks():
    db = await get_db()
    cursor = await db.execute("SELECT * FROM tasks ORDER BY created_at DESC")
    tasks = await dict_fetchall(cursor)
    await db.close()
    return {"code": 0, "data": tasks}


@app.post("/api/tasks")
async def create_task(task: TaskCreate):
    normalized_url = normalize_mgtv_url(task.url)
    db = await get_db()
    cursor = await db.execute(
        """
        INSERT INTO tasks (url, name, schedule_type, cron_expr, quality, source_url, source_title, source_type, items_total)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            normalized_url,
            task.name,
            task.schedule_type,
            task.cron_expr,
            task.quality,
            normalized_url,
            task.name or normalized_url,
            "video",
            1,
        ),
    )
    await db.commit()
    task_id = cursor.lastrowid

    if task.schedule_type == "cron" and task.cron_expr:
        from apscheduler.triggers.cron import CronTrigger

        parts = task.cron_expr.split()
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

    await db.close()
    return {"code": 0, "data": {"id": task_id}}


@app.post("/api/picker/resolve")
async def resolve_picker(request: PickerResolveRequest):
    try:
        data = await resolve_picker_source(request.url)
        return {"code": 0, "data": data}
    except Exception as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/picker/search")
async def search_picker(request: PickerSearchRequest):
    query = (request.query or "").strip()
    limit = request.limit
    search_type = (request.search_type or "global").strip().lower()
    filters = request.filters or {}
    try:
        data = await search_picker_candidates(query, limit, search_type, filters)
        logger.info("picker_search_ok query=%r type=%s filters=%s limit=%s total=%s",
                     query, search_type, filters, limit, data.get("total", 0))
        return {"code": 0, "data": data}
    except Exception as exc:
        msg = str(exc)
        lowered = msg.lower()
        if "timed out" in lowered or "timeout" in lowered:
            logger.warning("picker_search_timeout query=%r limit=%s err=%s", query, limit, msg)
            raise HTTPException(504, "Search upstream timeout, please retry.") from exc
        if "search failed" in lowered:
            logger.warning("picker_search_upstream_error query=%r limit=%s err=%s", query, limit, msg)
            raise HTTPException(502, msg) from exc
        logger.warning("picker_search_bad_request query=%r limit=%s err=%s", query, limit, msg)
        raise HTTPException(400, msg) from exc


@app.post("/api/tasks/batch")
async def create_batch_task(payload: BatchTaskCreate, background_tasks: BackgroundTasks):
    ensure_items(payload)
    db = await get_db()
    task_name = payload.name or payload.source_title or "MGTV Batch Task"
    cursor = await db.execute(
        """
        INSERT INTO tasks (
            url, name, schedule_type, quality, source_type, source_title, source_url,
            items_total, total_videos, progress_text
        )
        VALUES (?, ?, 'once', ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            payload.source_url,
            task_name,
            payload.quality,
            payload.source_type,
            payload.source_title or task_name,
            payload.source_url,
            len(payload.items),
            len(payload.items),
            f"0/{len(payload.items)}",
        ),
    )
    task_id = cursor.lastrowid
    for index, item in enumerate(payload.items):
        await db.execute(
            """
            INSERT INTO task_items (task_id, item_order, item_id, title, url, duration, thumbnail)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task_id,
                item.order if item.order is not None else index,
                item.id,
                item.title,
                item.url,
                item.duration,
                item.thumbnail,
            ),
        )
    await db.commit()
    await db.close()
    background_tasks.add_task(execute_task, task_id)
    return {"code": 0, "data": {"task_id": task_id, "queued_count": len(payload.items)}}


@app.put("/api/tasks/{task_id}")
async def update_task(task_id: int, task: TaskUpdate):
    db = await get_db()
    cursor = await db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,))
    existing = await cursor.fetchone()
    if not existing:
        await db.close()
        raise HTTPException(404, "Task not found")

    fields = []
    values = []
    if task.name is not None:
        fields.append("name = ?")
        values.append(task.name)
    if task.enabled is not None:
        fields.append("enabled = ?")
        values.append(1 if task.enabled else 0)
    if task.cron_expr is not None:
        fields.append("cron_expr = ?")
        values.append(task.cron_expr)
    if task.quality is not None:
        fields.append("quality = ?")
        values.append(task.quality)

    if fields:
        fields.append("updated_at = datetime('now','localtime')")
        values.append(task_id)
        await db.execute(f"UPDATE tasks SET {', '.join(fields)} WHERE id = ?", values)
        await db.commit()

    await db.close()
    return {"code": 0}


@app.delete("/api/tasks/{task_id}")
async def delete_task(task_id: int):
    db = await get_db()
    await db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    await db.commit()

    try:
        scheduler.remove_job(f"task_{task_id}")
    except Exception:
        pass

    await db.close()
    return {"code": 0}


@app.post("/api/tasks/{task_id}/run")
async def run_task(task_id: int, background_tasks: BackgroundTasks):
    db = await get_db()
    cursor = await db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,))
    task = await cursor.fetchone()
    await db.close()

    if not task:
        raise HTTPException(404, "Task not found")
    if task["status"] == "running":
        raise HTTPException(400, "Task is already running")

    background_tasks.add_task(execute_task, task_id)
    return {"code": 0, "message": "Task started"}


@app.get("/api/tasks/{task_id}/detail")
async def task_detail(task_id: int):
    db = await get_db()
    task_cursor = await db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,))
    task = await task_cursor.fetchone()
    if not task:
        await db.close()
        raise HTTPException(404, "Task not found")

    item_cursor = await db.execute(
        "SELECT * FROM task_items WHERE task_id = ? ORDER BY item_order ASC, id ASC",
        (task_id,),
    )
    items = await dict_fetchall(item_cursor)
    await db.close()

    if items:
        completed_count = len([item for item in items if item.get("status") == "completed"])
        failed_items = [item for item in items if item.get("status") == "failed"]
        failed_count = len(failed_items)
        skipped_count = len([item for item in items if item.get("status") == "skipped"])
        processed_count = completed_count + failed_count + skipped_count
        total_count = len(items)
    else:
        task_dict = dict(task)
        total_count = int(task_dict.get("total_videos") or task_dict.get("items_total") or 0)
        completed_count = int(task_dict.get("completed_videos") or 0)
        failed_count = int(task_dict.get("failed_videos") or 0)
        skipped_count = int(task_dict.get("skipped_videos") or 0)
        processed_count = min(total_count, completed_count + failed_count + skipped_count)
        failed_items = []

    return {
        "code": 0,
        "data": {
            "task": dict(task),
            "summary": {
                "total_videos": total_count,
                "processed_videos": processed_count,
                "completed_videos": completed_count,
                "failed_videos": failed_count,
                "skipped_videos": skipped_count,
            },
            "items": items,
            "failed_items": failed_items,
        },
    }


@app.post("/api/tasks/{task_id}/retry-failed")
async def retry_failed(task_id: int, background_tasks: BackgroundTasks):
    db = await get_db()
    task_cursor = await db.execute("SELECT id, status FROM tasks WHERE id = ?", (task_id,))
    task = await task_cursor.fetchone()
    if not task:
        await db.close()
        raise HTTPException(404, "Task not found")
    if task["status"] == "running":
        await db.close()
        raise HTTPException(400, "Task is running, retry is not allowed now")

    failed_cursor = await db.execute(
        "SELECT COUNT(*) FROM task_items WHERE task_id = ? AND status = 'failed'",
        (task_id,),
    )
    failed_count = int((await failed_cursor.fetchone())[0])
    await db.close()

    if failed_count == 0:
        raise HTTPException(400, "No failed episodes to retry")

    background_tasks.add_task(execute_task, task_id, True)
    return {"code": 0, "data": {"task_id": task_id, "retry_count": failed_count}}


@app.get("/api/video/info")
async def video_info(url: str):
    try:
        info = await get_video_info(url)
        return {"code": 0, "data": info}
    except Exception as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/download")
async def download_once(url: str, quality: str = "1080"):
    download_path = await get_download_path()
    try:
        result = await download_video(url, download_path, quality)
        return {"code": 0, "data": result}
    except Exception as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/downloads")
async def list_downloads(task_id: Optional[int] = None, page: int = 1, size: int = 20):
    db = await get_db()

    if task_id:
        total_cursor = await db.execute("SELECT COUNT(*) FROM downloads WHERE task_id = ?", (task_id,))
        total = (await total_cursor.fetchone())[0]
        cursor = await db.execute(
            """
            SELECT * FROM downloads
            WHERE task_id = ?
            ORDER BY downloaded_at DESC
            LIMIT ? OFFSET ?
            """,
            (task_id, size, (page - 1) * size),
        )
    else:
        total_cursor = await db.execute("SELECT COUNT(*) FROM downloads")
        total = (await total_cursor.fetchone())[0]
        cursor = await db.execute(
            """
            SELECT * FROM downloads
            ORDER BY downloaded_at DESC
            LIMIT ? OFFSET ?
            """,
            (size, (page - 1) * size),
        )

    downloads = await dict_fetchall(cursor)
    await db.close()

    return {
        "code": 0,
        "data": {"list": downloads, "total": total, "page": page, "size": size},
    }


@app.delete("/api/downloads/{download_id}")
async def delete_download(download_id: int):
    db = await get_db()
    cursor = await db.execute("SELECT * FROM downloads WHERE id = ?", (download_id,))
    record = await cursor.fetchone()

    if not record:
        await db.close()
        raise HTTPException(404, "Download record not found")

    record_dict = dict(record)
    file_path = record_dict.get("file_path", "")
    if file_path and os.path.exists(file_path):
        os.remove(file_path)

    thumb = record_dict.get("thumbnail", "")
    if thumb and os.path.exists(thumb):
        os.remove(thumb)

    await db.execute("DELETE FROM downloads WHERE id = ?", (download_id,))
    await db.commit()
    await db.close()

    return {"code": 0}


@app.get("/api/settings")
async def get_settings():
    db = await get_db()
    cursor = await db.execute("SELECT * FROM settings")
    settings = await dict_fetchall(cursor)
    await db.close()
    cookie_file = await get_cookie_file()
    return {
        "code": 0,
        "data": {
            **{item["key"]: item["value"] for item in settings},
            "cookie_file_exists": bool(cookie_file),
        },
    }


@app.put("/api/settings")
async def update_setting(setting: SettingUpdate):
    value = setting.value.strip()
    if setting.key == "download_path" and not value:
        value = DEFAULT_DOWNLOAD_PATH

    db = await get_db()
    await db.execute(
        "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
        (setting.key, value),
    )
    await db.commit()
    await db.close()
    return {"code": 0}


@app.post("/api/settings/cookies")
async def upload_cookies(file: UploadFile = File(...)):
    filename = (file.filename or "").lower()
    if not filename.endswith(".txt"):
        raise HTTPException(400, "Please upload a cookies.txt file.")

    content = await file.read()
    if not content.strip():
        raise HTTPException(400, "cookies.txt cannot be empty.")

    os.makedirs(os.path.dirname(COOKIE_FILE), exist_ok=True)
    with open(COOKIE_FILE, "wb") as handle:
        handle.write(content)

    updated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    db = await get_db()
    await db.execute(
        "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
        ("cookie_updated_at", updated_at),
    )
    await db.commit()
    await db.close()

    return {"code": 0, "data": {"updated_at": updated_at}}


@app.post("/api/settings/cookies/raw")
async def upload_cookies_raw(payload: CookieTextUploadRequest):
    content = (payload.content or "").strip()
    if not content:
        raise HTTPException(400, "Cookie text cannot be empty.")

    os.makedirs(os.path.dirname(COOKIE_FILE), exist_ok=True)
    with open(COOKIE_FILE, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)
        if not content.endswith("\n"):
            handle.write("\n")

    updated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    db = await get_db()
    await db.execute(
        "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
        ("cookie_updated_at", updated_at),
    )
    await db.execute(
        "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
        ("cookie_source", "raw-text"),
    )
    await db.commit()
    await db.close()

    return {"code": 0, "data": {"updated_at": updated_at}}


@app.post("/api/settings/cookies/open-login")
async def open_login_browser():
    try:
        result = open_managed_browser()
    except Exception as exc:
        raise HTTPException(400, f"Failed to open managed login browser: {exc}") from exc
    return {"code": 0, "data": result}


@app.post("/api/settings/cookies/sync-managed")
async def sync_managed_browser_cookies(payload: ManagedCookieSyncRequest):
    try:
        cookies = read_managed_browser_cookies()
    except Exception as exc:
        raise HTTPException(400, f"Failed to read managed browser cookies: {exc}") from exc

    if not cookies:
        raise HTTPException(400, "No mgtv.com cookies found in managed browser. Please login on mgtv.com first.")

    if payload.commit:
        os.makedirs(os.path.dirname(COOKIE_FILE), exist_ok=True)
        count = save_cookies_to_file(cookies, COOKIE_FILE)
        updated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        db = await get_db()
        await db.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
            ("cookie_updated_at", updated_at),
        )
        await db.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
            ("cookie_source", "managed-browser"),
        )
        await db.commit()
        await db.close()

        return {"code": 0, "data": {"updated_at": updated_at, "cookie_count": count}}

    return {"code": 0, "data": {"cookie_count": len(cookies)}}


@app.post("/api/settings/cookies/sync")
async def sync_cookies_from_browser(payload: BrowserCookieSyncRequest):
    browser = (payload.browser or "").strip().lower()
    profile = (payload.profile or "").strip() or None
    if browser not in SUPPORTED_BROWSERS:
        allowed = ", ".join(sorted(SUPPORTED_BROWSERS))
        raise HTTPException(400, f"Unsupported browser: {browser}. Allowed: {allowed}")

    browser_process_map = {
        "chrome": ["chrome.exe"],
        "chromium": ["chromium.exe"],
        "edge": ["msedge.exe"],
        "brave": ["brave.exe"],
        "opera": ["opera.exe"],
        "vivaldi": ["vivaldi.exe"],
        "whale": ["whale.exe"],
        "firefox": ["firefox.exe"],
        "safari": [],
    }
    if payload.force_close:
        for process_name in browser_process_map.get(browser, []):
            subprocess.run(
                ["taskkill", "/F", "/IM", process_name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        time.sleep(1.2)

    try:
        source_cookie_jar = extract_cookies_from_browser(browser, profile=profile)
    except Exception as exc:
        raw_error = str(exc)
        if "Could not copy Chrome cookie database" in raw_error:
            raise HTTPException(
                400,
                (
                    "Browser cookie DB is locked. "
                    "Enable force_close and retry, or manually close browser windows "
                    "then retry sync."
                ),
            ) from exc
        if "Failed to decrypt with DPAPI" in raw_error:
            raise HTTPException(
                400,
                (
                    "Browser cookie decryption failed (DPAPI). "
                    "Please use manual cookies.txt upload (recommended), or try another browser/profile."
                ),
            ) from exc
        raise HTTPException(
            400,
            (
                "Failed to read browser cookies. "
                "Please close the selected browser completely and retry, "
                f"or switch browser source. Raw error: {exc}"
            ),
        ) from exc

    mgtv_cookie_jar = YoutubeDLCookieJar(COOKIE_FILE)
    copied = 0
    for cookie in source_cookie_jar:
        domain = (cookie.domain or "").lower()
        if "mgtv.com" in domain:
            mgtv_cookie_jar.set_cookie(cookie)
            copied += 1

    if copied == 0:
        raise HTTPException(400, "No mgtv.com cookies found. Please login on mgtv.com first.")

    os.makedirs(os.path.dirname(COOKIE_FILE), exist_ok=True)
    mgtv_cookie_jar.save(ignore_discard=True, ignore_expires=True)

    updated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    db = await get_db()
    await db.execute(
        "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
        ("cookie_updated_at", updated_at),
    )
    await db.execute(
        "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
        ("cookie_source", f"browser:{browser}{':' + profile if profile else ''}"),
    )
    await db.commit()
    await db.close()

    return {
        "code": 0,
        "data": {
            "updated_at": updated_at,
            "cookie_count": copied,
            "browser": browser,
            "profile": profile or "",
        },
    }


@app.get("/api/health")
async def health():
    return {"code": 0, "data": {"status": "ok", "picker_search_enabled": True, "version": "1.0.0"}}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
