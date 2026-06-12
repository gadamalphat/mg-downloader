"""yt-dlp download and resolve helpers for Mango TV (芒果TV)."""
import asyncio
from datetime import datetime
import html
import json
import os
import re
import shutil
import subprocess
from urllib.parse import quote_plus
from urllib.request import Request, urlopen
from typing import Callable, Optional

import yt_dlp

from core.database import get_cookie_file

# Path to the Puppeteer search script (Node.js)
SEARCH_SCRIPT = os.path.join(os.path.dirname(__file__), "mgtv_search.js")

# ── MGTV URL Patterns ────────────────────────────────────────────
MGTV_EPISODE_NEW = re.compile(
    r"mgtv\.com/b/(?:\d+/)?(?P<vid>\d+)\.html", re.IGNORECASE
)
MGTV_ALBUM = re.compile(
    r"mgtv\.com/h/(?P<album_id>\d+)\.html", re.IGNORECASE
)
MGTV_SHORT = re.compile(
    r"mgtv\.com/s/(?P<vid>\d+)\.html", re.IGNORECASE
)
MGTV_LIVE = re.compile(
    r"mgtv\.com/l/(?P<lid>\d+)\.html", re.IGNORECASE
)
MGTV_TOPIC = re.compile(
    r"mgtv\.com/topic/(?P<tid>\d+)\.html", re.IGNORECASE
)
HTTP_PATTERN = re.compile(r"^https?://", re.IGNORECASE)
PURE_DIGITS = re.compile(r"^\d+$")


def strip_html(text: str) -> str:
    if not text:
        return ""
    cleaned = re.sub(r"<[^>]+>", "", text)
    return html.unescape(cleaned).strip()


def seconds_from_duration(value) -> int:
    if isinstance(value, int):
        return value
    if not value:
        return 0
    if isinstance(value, str) and ":" in value:
        parts = [int(p) if p.isdigit() else 0 for p in value.split(":")]
        total = 0
        for part in parts:
            total = total * 60 + part
        return total
    return int(value) if str(value).isdigit() else 0


# ── URL Normalization ─────────────────────────────────────────────

def normalize_mgtv_url(raw: str) -> str:
    """Convert a raw MGTV input into a canonical full URL."""
    text = (raw or "").strip()
    if not text:
        return text

    # Already a full URL
    if HTTP_PATTERN.match(text):
        return text

    # Pure numeric ID — treat as video ID
    if PURE_DIGITS.match(text):
        return f"https://www.mgtv.com/b/{text}.html"

    return text


def parse_mgtv_source_type(url: str) -> str:
    """Infer content type from MGTV URL structure."""
    lowered = url.lower()
    if "/h/" in lowered:
        return "album"
    if "/b/" in lowered:
        return "video"
    if "/s/" in lowered:
        return "short"
    if "/l/" in lowered:
        return "live"
    if "/topic/" in lowered:
        return "topic"
    return "video"


def extract_mgtv_video_id(url: str) -> str:
    """Extract the video ID from an MGTV URL."""
    for pattern in [MGTV_EPISODE_NEW, MGTV_SHORT]:
        match = pattern.search(url)
        if match:
            return match.group("vid")
    match = MGTV_ALBUM.search(url)
    if match:
        return match.group("album_id")
    return ""


# ── Candidate / Search Helpers ────────────────────────────────────

SOURCE_TYPE_LABELS = {
    "tv": "电视剧",
    "movie": "电影",
    "show": "综艺",
    "cartoon": "动漫",
    "doc": "纪录片",
    "global": "全局",
}

ALIAS_MAP = {
    "全局": "global",
    "global": "global",
    "电视剧": "tv",
    "tv": "tv",
    "series": "tv",
    "电影": "movie",
    "movie": "movie",
    "综艺": "show",
    "show": "show",
    "variety": "show",
    "动漫": "cartoon",
    "cartoon": "cartoon",
    "anime": "cartoon",
    "纪录片": "doc",
    "doc": "doc",
    "documentary": "doc",
}


def build_candidate_item(item: dict, from_type: str = "search") -> dict:
    return {
        "id": item.get("id", ""),
        "title": item.get("title", ""),
        "url": item.get("url", ""),
        "vid": item.get("vid", ""),
        "source_type": item.get("source_type", "video"),
        "cover": item.get("cover", ""),
        "duration": int(item.get("duration") or 0),
        "from": from_type,
    }


def normalize_candidate_url(url: str) -> str:
    if not url:
        return ""
    if url.startswith("//"):
        return f"https:{url}"
    return url


def parse_direct_candidate(query: str) -> Optional[dict]:
    """Parse direct MGTV URL/ID input into a candidate item."""
    raw = query.strip()
    if not raw:
        return None

    if HTTP_PATTERN.match(raw):
        vid = extract_mgtv_video_id(raw)
        source_type = parse_mgtv_source_type(raw)
        return build_candidate_item(
            {
                "id": vid or raw,
                "title": raw,
                "url": raw,
                "vid": vid,
                "source_type": source_type,
            },
            "direct",
        )

    if PURE_DIGITS.match(raw):
        url = f"https://www.mgtv.com/b/{raw}.html"
        return build_candidate_item(
            {
                "id": raw,
                "title": raw,
                "url": url,
                "vid": raw,
                "source_type": "video",
            },
            "direct",
        )

    return None


def parse_search_query(query: str, search_type: str) -> tuple[str, str, dict]:
    """Parse search query with optional type:keyword filters for MGTV categories."""
    text = (query or "").strip()
    kind = (search_type or "global").strip().lower()
    kind = ALIAS_MAP.get(kind, "global")
    filters = {t: "" for t in ["global", "tv", "movie", "show", "cartoon", "doc"]}

    type_keys = list(ALIAS_MAP.keys())
    type_pattern = re.compile(
        r"(" + "|".join(re.escape(k) for k in type_keys) + r")\s*[:：]\s*([^\s]+)"
    )
    consumed = []
    for m in type_pattern.finditer(text):
        raw_key = m.group(1).lower()
        key = ALIAS_MAP.get(raw_key, "")
        val = (m.group(2) or "").strip()
        if key and val:
            filters[key] = (filters[key] + " " + val).strip() if filters[key] else val
            consumed.append(m.span())

    if consumed:
        parts = []
        last = 0
        for start, end in consumed:
            parts.append(text[last:start])
            last = end
        parts.append(text[last:])
        residue = " ".join(" ".join(parts).split())
        if residue:
            filters["global"] = residue

    if not any(filters.values()) and text:
        if kind in ("tv", "movie", "show", "cartoon", "doc"):
            filters[kind] = text
        else:
            filters["global"] = text

    declared_kind = "global"
    for t in ("tv", "movie", "show", "cartoon", "doc"):
        if filters[t]:
            declared_kind = t
            break
    final_kind = declared_kind if declared_kind != "global" else kind
    merged_query = " ".join(filters.values()).strip()
    return merged_query, final_kind, filters


def merge_ui_filters(parsed_filters: dict, ui_filters: Optional[dict]) -> dict:
    merged = dict(parsed_filters or {})
    source = ui_filters or {}
    for k in ("global", "tv", "movie", "show", "cartoon", "doc"):
        v = str(source.get(k, "")).strip()
        if v:
            merged[k] = v
    return merged


# ── MGTV Search ───────────────────────────────────────────────────

# MGTV does not expose a public JSON search API.
# We use a Puppeteer-driven headless Chrome to render the search page
# and extract results from the DOM. The Node.js bridge script
# (mgtv_search.js) handles the browser lifecycle.

SEARCH_NODE_CMD: Optional[str] = None


def _resolve_node() -> Optional[str]:
    """Find the Node.js executable path, cached after first lookup."""
    global SEARCH_NODE_CMD
    if SEARCH_NODE_CMD is not None:
        return SEARCH_NODE_CMD
    node = shutil.which("node")
    if not node:
        node = shutil.which("node.exe")
    SEARCH_NODE_CMD = node or None
    return SEARCH_NODE_CMD


async def fetch_mgtv_search(
    query: str, limit: int, search_type: str = "global", ui_filters: Optional[dict] = None
) -> list[dict]:
    """
    Search MGTV using Puppeteer-driven headless Chrome.

    Calls a Node.js subprocess (mgtv_search.js) that:
    1. Launches headless Chromium via Puppeteer
    2. Navigates to so.mgtv.com/so?k=<keyword>
    3. Waits for client-side JS to render search results
    4. Extracts album/video links from the DOM
    5. Returns structured JSON

    Falls back to URL direct parsing if the input looks like a URL.
    """
    parsed_query, parsed_type, filters = parse_search_query(query, search_type)
    filters = merge_ui_filters(filters, ui_filters)
    parsed_query = " ".join(filters.values()).strip()
    if not parsed_query:
        return []

    # Shortcut: if query looks like a URL, go direct
    direct = parse_direct_candidate(parsed_query)
    if direct:
        result = _to_candidate(direct, parsed_type)
        return [result] if result else []

    node = _resolve_node()
    if not node:
        return []

    limit = max(1, min(int(limit), 50))

    loop = asyncio.get_event_loop()

    def _run_search() -> list[dict]:
        try:
            proc = subprocess.run(
                [node, SEARCH_SCRIPT, parsed_query],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                cwd=os.path.dirname(SEARCH_SCRIPT),
            )
            if proc.returncode != 0:
                return []
            out = (proc.stdout or "").strip()
            if not out:
                return []
            payload = json.loads(out)
            items = payload.get("items", [])
            if not items:
                return []
            return [
                build_candidate_item(item, "search")
                for item in items[:limit]
            ]
        except (subprocess.TimeoutExpired, json.JSONDecodeError, FileNotFoundError):
            return []

    return await loop.run_in_executor(None, _run_search)


def _to_candidate(item: dict, source_type: str) -> dict:
    if source_type and source_type != "global":
        item["source_type"] = source_type
    return build_candidate_item(item, "search")


async def search_picker_candidates(
    query: str,
    limit: int = 20,
    search_type: str = "global",
    ui_filters: Optional[dict] = None,
) -> dict:
    """Search MGTV for picker candidates."""
    text = (query or "").strip()
    if not text:
        raise RuntimeError("Search query cannot be empty.")

    parsed_query, parsed_type, filters = parse_search_query(text, search_type)
    filters = merge_ui_filters(filters, ui_filters)
    parsed_query = " ".join(filters.values()).strip()
    if not parsed_query:
        raise RuntimeError("Search query cannot be empty.")

    safe_limit = max(1, min(int(limit or 20), 50))

    # Check for direct URL first
    direct = parse_direct_candidate(parsed_query)
    if direct and parsed_type == "global":
        return {"query": text, "total": 1, "items": [direct]}

    loop = asyncio.get_event_loop()
    try:
        items = await fetch_mgtv_search(parsed_query, safe_limit, parsed_type, filters)
    except Exception as exc:
        raise RuntimeError(f"Search failed: {exc}") from exc

    return {
        "query": text,
        "search_type": parsed_type,
        "filters": filters,
        "total": len(items),
        "items": items,
    }


# ── FFmpeg ────────────────────────────────────────────────────────

KNOWN_WINGET_FFMPEG = os.path.join(
    os.path.expanduser("~"),
    "AppData", "Local", "Microsoft", "WinGet", "Packages",
    "Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe",
    "ffmpeg-8.1.1-full_build", "bin", "ffmpeg.exe",
)


def find_ffmpeg() -> Optional[str]:
    """Locate ffmpeg from PATH or common Windows package install locations."""
    ffmpeg_path = shutil.which("ffmpeg")
    if ffmpeg_path:
        return ffmpeg_path
    if os.path.exists(KNOWN_WINGET_FFMPEG):
        return KNOWN_WINGET_FFMPEG

    winget_base = os.path.join(
        os.path.expanduser("~"),
        "AppData", "Local", "Microsoft", "WinGet", "Packages",
        "Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe",
    )
    if os.path.exists(winget_base):
        for root, _, files in os.walk(winget_base):
            if "ffmpeg.exe" in files:
                return os.path.join(root, "ffmpeg.exe")
    return None


def has_ffmpeg() -> bool:
    return find_ffmpeg() is not None


# ── Quality / Format Selection ────────────────────────────────────

def build_format_spec(quality: str) -> str:
    """
    Build yt-dlp format spec for MGTV.

    MGTV videos are m3u8/ts streams — already multiplexed, no separate audio/video.
    Quality tiers: 标清(480p), 高清(540p), 超清(720p), 蓝光(1080p).
    No 4K tier available.

    Simplified format spec compared to Bilibili since no stream merging needed.
    """
    format_map = {
        "1080": "best[height<=1080]/best",
        "720": "best[height<=720]/best",
        "480": "best[height<=540]/best",
        "AUTO": "best",
    }
    return format_map.get(quality, format_map["1080"])


# ── Error Handling ────────────────────────────────────────────────

def normalize_download_error(exc: Exception) -> str:
    """Map yt-dlp errors to user-friendly Chinese messages."""
    message = re.sub(r"\x1b\[[0-9;]*m", "", str(exc)).strip()
    lowered = message.lower()

    # VIP / auth errors
    auth_markers = [
        "login", "cookie", "会员", "付费", "premium",
        "sign in", "authenticated", "accredited", "vip",
    ]
    if any(marker in lowered for marker in auth_markers):
        return "登录态失效或非VIP用户，请重新上传芒果TV的 cookies.txt"

    # DRM
    if any(m in lowered for m in ["drm", "widevine", "encrypted", "加密"]):
        return "此内容受DRM保护（Widevine加密），暂时无法下载"

    # Geo-restriction
    if "40005" in message or "geo" in lowered:
        return "该内容存在地区限制，当前网络环境无法访问"

    # Format unavailable
    if "requested format is not available" in lowered:
        if not has_ffmpeg():
            return "当前视频需要 ffmpeg 合并音视频，请先安装 ffmpeg 后重试"
        return "目标清晰度不可用，建议自动降级或重试"

    # No video formats
    if "no video formats" in lowered:
        return "未找到可用的视频流，可能需要VIP登录态或内容已下架"

    return message or "下载失败"


def classify_download_error(exc: Exception) -> str:
    """Return a short machine-friendly error code for task item results."""
    lowered = re.sub(r"\x1b\[[0-9;]*m", "", str(exc)).strip().lower()

    if any(m in lowered for m in ["drm", "widevine", "encrypted", "加密"]):
        return "drm_protected"

    if "40005" in lowered or "geo" in lowered:
        return "geo_restricted"

    if (
        "requested format is not available" in lowered
        or "清晰度不可用" in lowered
        or "格式不可用" in lowered
        or "no video formats" in lowered
    ):
        return "format_unavailable"

    if any(
        marker in lowered
        for marker in ["login", "cookie", "premium", "authenticated",
                       "登录态", "会员", "付费", "accredited", "vip"]
    ):
        return "auth_required"

    if any(
        marker in lowered
        for marker in ["timed out", "timeout", "network", "connection",
                       "http error 5", "超时", "网络"]
    ):
        return "network_error"

    if any(
        marker in lowered
        for marker in ["404", "not found", "unavailable", "removed",
                       "private", "下架", "不可用", "失效"]
    ):
        return "content_unavailable"

    return "unknown"


# ── Progress Callback ─────────────────────────────────────────────

class DownloadProgress:
    """yt-dlp progress callback wrapper."""

    def __init__(
        self,
        callback: Optional[Callable] = None,
        loop: Optional[asyncio.AbstractEventLoop] = None,
    ):
        self.callback = callback
        self.loop = loop
        self.current_file = ""
        self.percent = "0%"
        self.speed = ""
        self.eta = ""

    def _emit(self, payload: dict):
        if not self.callback or not self.loop or not self.loop.is_running():
            return
        self.loop.call_soon_threadsafe(
            lambda: asyncio.create_task(self.callback(payload))
        )

    def __call__(self, data: dict):
        if data["status"] == "downloading":
            self.current_file = data.get("filename", "")
            self.percent = data.get("_percent_str", "0%").strip()
            self.speed = data.get("_speed_str", "")
            self.eta = data.get("_eta_str", "")
            self._emit({
                "status": "downloading",
                "filename": self.current_file,
                "percent": self.percent,
                "speed": self.speed,
                "eta": self.eta,
            })
        elif data["status"] == "finished":
            self._emit({
                "status": "finished",
                "filename": self.current_file,
            })


# ── yt-dlp Options Builder ────────────────────────────────────────

async def make_ydl_opts(
    output_dir: str,
    quality: str,
    progress: Optional[DownloadProgress] = None,
    noplaylist: bool = False,
) -> dict:
    """Build shared yt-dlp options for MGTV downloads."""
    opts = {
        "format": build_format_spec(quality),
        "outtmpl": os.path.join(output_dir, "%(title)s.%(id)s.%(ext)s"),
        "restrictfilenames": False,
        "writethumbnail": True,
        "thumbnail_format": "jpg",
        # MGTV needs proper Referer header
        "http_headers": {
            "Referer": "https://www.mgtv.com/",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        },
    }
    if progress:
        opts["progress_hooks"] = [progress]
    if noplaylist:
        opts["noplaylist"] = True
    if has_ffmpeg():
        opts["merge_output_format"] = "mp4"
        opts["ffmpeg_location"] = os.path.dirname(find_ffmpeg())

    # VIP key: inject cookies for premium content access
    cookie_file = await get_cookie_file()
    if cookie_file:
        opts["cookiefile"] = cookie_file

    return opts


# ── Picker / Source Resolution ────────────────────────────────────

def build_picker_item(entry: dict, index: int) -> dict:
    """Normalize a yt-dlp entry into the picker item schema."""
    item_url = (
        entry.get("webpage_url")
        or entry.get("original_url")
        or entry.get("url")
        or ""
    )
    return {
        "order": index,
        "id": entry.get("id", "") or f"item-{index}",
        "title": entry.get("title", "") or f"第 {index + 1} 集",
        "url": item_url,
        "duration": int(entry.get("duration") or 0),
        "thumbnail": entry.get("thumbnail", ""),
    }


def normalize_source_type(info: dict) -> str:
    """Infer the picker source type from yt-dlp info dict for MGTV."""
    webpage_url = str(info.get("webpage_url") or "")
    extractor = str(info.get("extractor_key") or info.get("extractor") or "").lower()
    title = str(info.get("title") or "")

    if "album" in extractor or "/h/" in webpage_url:
        return "album"
    if "mgtv" in extractor and ("entries" in info):
        return "album"
    if "variety" in title.lower() or "综艺" in title:
        return "show"
    return "video"


async def resolve_picker_source(url: str) -> dict:
    """Resolve an MGTV URL into a standard picker model with episode list."""
    loop = asyncio.get_event_loop()

    # Handle /h/ album URLs — yt-dlp MGTVIE only supports /b/ and /v/ (single videos)
    album_match = re.search(r"mgtv\.com/h/(?P<album_id>\d+)\.html", url, re.IGNORECASE)
    if album_match:
        album_id = album_match.group("album_id")
        return await _resolve_album(album_id, url)

    async def _opts():
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": False,
            "skip_download": True,
        }
        cookie_file = await get_cookie_file()
        if cookie_file:
            ydl_opts["cookiefile"] = cookie_file
        return ydl_opts

    ydl_opts = await _opts()

    def _fetch():
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            return ydl.extract_info(url, download=False)

    try:
        info = await loop.run_in_executor(None, _fetch)
    except Exception as exc:
        raise RuntimeError(normalize_download_error(exc)) from exc

    if not info:
        raise RuntimeError("无法解析该链接，请检查链接是否正确")

    entries = [entry for entry in list(info.get("entries") or []) if entry]
    if entries:
        items = [build_picker_item(entry, index) for index, entry in enumerate(entries)]
    else:
        item_url = info.get("webpage_url") or url
        items = [{
            "order": 0,
            "id": info.get("id", "") or "single",
            "title": info.get("title", "") or "未命名视频",
            "url": item_url,
            "duration": int(info.get("duration") or 0),
            "thumbnail": info.get("thumbnail", ""),
        }]

    source_url = info.get("webpage_url") or url
    return {
        "source_type": normalize_source_type(info),
        "source_title": info.get("title", "") or "未命名来源",
        "source_url": source_url,
        "title": info.get("title", "") or "未命名来源",
        "thumbnail": info.get("thumbnail", "") or (items[0]["thumbnail"] if items else ""),
        "total": len(items),
        "items": items,
    }


async def _resolve_album(album_id: str, url: str) -> dict:
    """Fetch episode list for an MGTV album (/h/{album_id}.html) via the list/master API."""
    api = f"https://pcweb.api.mgtv.com/list/master?allowedRC=1&cid={album_id}&pn=1&ps=100&platform=4&src=mgtv&_support=10000000"
    loop = asyncio.get_event_loop()

    def _fetch():
        from urllib.request import Request, urlopen as _urlopen
        req = Request(
            api,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Referer": "https://www.mgtv.com/",
            },
        )
        with _urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8", errors="ignore"))

    try:
        payload = await loop.run_in_executor(None, _fetch)
    except Exception as exc:
        raise RuntimeError(f"无法获取剧集列表: {exc}") from exc

    data = payload.get("data", {})
    episode_list = data.get("list") or []

    # Also try the showlist API for variety shows
    if not episode_list:
        api2 = f"https://pcweb.api.mgtv.com/variety/showlist?allowedRC=1&collection_id={album_id}&page=1&_support=10000000"

        def _fetch2():
            from urllib.request import Request, urlopen as _urlopen
            req = Request(
                api2,
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                    "Referer": "https://www.mgtv.com/",
                },
            )
            with _urlopen(req, timeout=15) as resp:
                return json.loads(resp.read().decode("utf-8", errors="ignore"))

        try:
            payload2 = await loop.run_in_executor(None, _fetch2)
            data2 = payload2.get("data", {})
            episode_list = data2.get("list") or []
        except Exception:
            pass

    items: list[dict] = []
    for index, ep in enumerate(episode_list):
        video_id = str(ep.get("video_id") or ep.get("clip_id") or "")
        title = ep.get("t1") or ep.get("title") or f"第 {index + 1} 集"
        ep_url = ep.get("url", "")
        # Normalize relative URLs to absolute
        if ep_url and ep_url.startswith("/"):
            ep_url = f"https://www.mgtv.com{ep_url}"
        if not ep_url and video_id:
            ep_url = f"https://www.mgtv.com/b/{album_id}/{video_id}.html"
        img = ep.get("img") or ep.get("image") or ep.get("thumbnail") or ""
        # Duration: "111:37" → seconds
        duration_str = ep.get("time") or ep.get("duration") or "0"
        duration = seconds_from_duration(duration_str)

        items.append({
            "order": index,
            "id": video_id,
            "title": title,
            "url": ep_url,
            "duration": duration,
            "thumbnail": img,
        })

    if not items:
        raise RuntimeError("无法获取剧集列表，请确认链接是否正确")

    # Try to get album title — fall back to first episode's t3 (full title) or container name
    title = data.get("title") or data.get("t1") or ""
    if not title and episode_list:
        first = episode_list[0]
        title = first.get("t3") or first.get("t1") or ""
        if title:
            # "大侦探第十一季 14案：xxx" → extract "大侦探第十一季"
            title = title.split(" ")[0].split("：")[0].split(":")[0]
    if not title:
        title = f"芒果TV 剧集 {album_id}"

    return {
        "source_type": "album",
        "source_title": title,
        "source_url": url,
        "title": title,
        "thumbnail": items[0].get("thumbnail", ""),
        "total": len(items),
        "items": items,
    }


async def get_video_info(url: str) -> dict:
    """Backward-compatible video info endpoint payload."""
    resolved = await resolve_picker_source(url)
    if resolved["total"] == 1:
        item = resolved["items"][0]
        return {
            "type": "video",
            "id": item["id"],
            "title": item["title"],
            "duration": item["duration"],
            "thumbnail": item["thumbnail"],
            "url": item["url"],
        }
    return {
        "type": "playlist",
        "title": resolved["title"],
        "count": resolved["total"],
        "videos": resolved["items"],
    }


# ── Download ──────────────────────────────────────────────────────

async def download_video(
    url: str,
    output_dir: str,
    quality: str = "1080",
    progress_callback: Optional[Callable] = None,
    custom_title: str = "",
    episode_order: int = 0,
) -> dict:
    """Download a single MGTV video.

    Args:
        custom_title: Preferred title for the output file (e.g. from album episode list).
                      Falls back to yt-dlp's extracted title if empty.
        episode_order: Zero-based episode index, used for filename prefix like E01.
    """
    loop = asyncio.get_running_loop()
    os.makedirs(output_dir, exist_ok=True)
    progress = DownloadProgress(progress_callback, loop=loop)
    ydl_opts = await make_ydl_opts(output_dir, quality, progress=progress, noplaylist=True)

    def _sanitize_filename(name: str) -> str:
        """Replace characters invalid in Windows filenames."""
        for ch in r'<>:"/\|?*':
            name = name.replace(ch, '_')
        return name[:120]  # Keep reasonable length

    def _download():
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            ydl_title = info.get("title", "")
            filename = ydl.prepare_filename(info)
            # yt-dlp may add .mp4 extension when merging
            if not os.path.exists(filename) and has_ffmpeg():
                mp4_name = os.path.splitext(filename)[0] + ".mp4"
                if os.path.exists(mp4_name):
                    filename = mp4_name

            # Rename to include episode order + proper title
            if custom_title and os.path.exists(filename):
                ext = os.path.splitext(filename)[1] or ".mp4"
                dir_name = os.path.dirname(filename)
                safe_title = _sanitize_filename(custom_title)
                if episode_order > 0:
                    new_name = os.path.join(dir_name, f"E{episode_order:02d}_{safe_title}{ext}")
                else:
                    new_name = os.path.join(dir_name, f"{safe_title}{ext}")
                try:
                    os.rename(filename, new_name)
                    filename = new_name
                except OSError:
                    pass  # Keep original name if rename fails

            return {
                "title": custom_title or ydl_title,
                "video_id": info.get("id", ""),
                "file_path": filename,
                "thumbnail": info.get("thumbnail", ""),
                "quality_used": quality,
            }

    try:
        result = await loop.run_in_executor(None, _download)
    except Exception as exc:
        raise RuntimeError(normalize_download_error(exc)) from exc

    result["status"] = "completed"
    result["downloaded_at"] = datetime.now().isoformat()
    return result
