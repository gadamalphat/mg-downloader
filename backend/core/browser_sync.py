"""Helpers for managed browser cookie sync."""
import json
import os
import shutil
import subprocess
import urllib.request
from http.cookiejar import Cookie, MozillaCookieJar
from typing import List, Optional

BACKEND_DIR = os.path.dirname(os.path.dirname(__file__))
BROWSER_SYNC_PORT = 9333
BROWSER_PROFILE_DIR = os.path.join(BACKEND_DIR, "browser-login-profile")
CDP_HELPER = os.path.join(BACKEND_DIR, "core", "cdp_cookie_helper.mjs")
LOGIN_URL = "https://www.mgtv.com"


def find_browser_executable() -> Optional[str]:
    """Find a usable Chromium-based browser executable."""
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    ]
    for candidate in candidates:
        if os.path.exists(candidate):
            return candidate
    return None


def browser_debug_alive() -> bool:
    """Check whether the managed browser debugging port is available."""
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{BROWSER_SYNC_PORT}/json/version",
            timeout=1.5,
        ) as response:
            return response.status == 200
    except Exception:
        return False


def open_managed_browser() -> dict:
    """Open or reuse the dedicated login browser."""
    browser_exe = find_browser_executable()
    if not browser_exe:
        raise RuntimeError("No supported Chromium browser was found on this machine.")

    os.makedirs(BROWSER_PROFILE_DIR, exist_ok=True)

    if not browser_debug_alive():
        args = [
            browser_exe,
            f"--remote-debugging-port={BROWSER_SYNC_PORT}",
            f"--user-data-dir={BROWSER_PROFILE_DIR}",
            "--no-first-run",
            "--no-default-browser-check",
            "--new-window",
            LOGIN_URL,
        ]
        subprocess.Popen(
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return {
            "opened": True,
            "reused": False,
            "port": BROWSER_SYNC_PORT,
            "url": LOGIN_URL,
        }

    _run_cdp_helper("open", LOGIN_URL)
    return {
        "opened": True,
        "reused": True,
        "port": BROWSER_SYNC_PORT,
        "url": LOGIN_URL,
    }


def _run_cdp_helper(action: str, target_url: str = "") -> dict:
    """Run the JS CDP helper and return parsed JSON output."""
    if not os.path.exists(CDP_HELPER):
        raise RuntimeError("Browser cookie helper script is missing.")

    node_executable = shutil.which("node")
    if not node_executable:
        raise RuntimeError("Node.js is required for managed cookie sync, but `node` was not found in PATH.")

    command = [
        node_executable,
        CDP_HELPER,
        action,
        str(BROWSER_SYNC_PORT),
    ]
    if target_url:
        command.append(target_url)

    completed = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raw_error = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(raw_error or "Failed to run browser cookie helper.")

    output = (completed.stdout or "").strip()
    if not output:
        return {}
    return json.loads(output)


def read_managed_browser_cookies() -> List[dict]:
    """Read cookies from the dedicated login browser via DevTools."""
    if not browser_debug_alive():
        raise RuntimeError("Open the login browser first.")

    payload = _run_cdp_helper("cookies")
    cookies = payload.get("cookies") or []
    return [cookie for cookie in cookies if "mgtv.com" in (cookie.get("domain") or "").lower()]


def save_cookies_to_file(cookies: List[dict], cookie_file: str) -> int:
    """Persist cookies to a Netscape cookie file."""
    jar = MozillaCookieJar(cookie_file)
    for item in cookies:
        domain = item.get("domain") or ""
        expires = item.get("expires")
        if isinstance(expires, float):
            expires = int(expires)
        cookie = Cookie(
            version=0,
            name=item.get("name") or "",
            value=item.get("value") or "",
            port=None,
            port_specified=False,
            domain=domain,
            domain_specified=bool(domain),
            domain_initial_dot=domain.startswith("."),
            path=item.get("path") or "/",
            path_specified=True,
            secure=bool(item.get("secure")),
            expires=expires,
            discard=expires is None,
            comment=None,
            comment_url=None,
            rest={"HttpOnly": item.get("httpOnly", False)},
            rfc2109=False,
        )
        jar.set_cookie(cookie)

    jar.save(ignore_discard=True, ignore_expires=True)
    return len(cookies)
