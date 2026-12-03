"""GitHub release update checker for MyAlgo IDE."""
import json
import re
import threading
import urllib.parse
import urllib.request
from PyQt6.QtCore import QObject, pyqtSignal

APP_VERSION = "1.2"
GITHUB_RELEASES_URL = "https://github.com/aymenchraf/MyAlgo/releases"
GITHUB_LATEST_URL = f"{GITHUB_RELEASES_URL}/latest"
GITHUB_API_LATEST_URL = "https://api.github.com/repos/aymenchraf/MyAlgo/releases/latest"
_USER_AGENT = "MyAlgo-UpdateChecker"


def parse_version(version_str):
    """Parse a version or release tag string (e.g. 'V1.0', 'v1.2.3') into a comparable tuple."""
    if not version_str:
        return ()
    m = re.search(r'(\d+(?:\.\d+)*)', str(version_str))
    if not m:
        return ()
    parts = [int(p) for p in m.group(1).split('.')]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def is_newer_version(latest_str, current_str=APP_VERSION):
    """Return True if latest_str represents a strictly newer version than current_str."""
    latest = parse_version(latest_str)
    current = parse_version(current_str)
    if not latest or not current:
        return False
    return latest > current


def _extract_tag_from_url(url):
    marker = "/releases/tag/"
    if marker not in url:
        return ""
    tag_part = url.split(marker, 1)[1].split("?", 1)[0].split("#", 1)[0].strip("/")
    return urllib.parse.unquote(tag_part)


def fetch_latest_release(timeout=6.0, urlopen_func=None):
    """Fetch the latest release tag and its GitHub page URL.

    Returns (tag_name, release_url) or None if unavailable.
    """
    opener = urlopen_func or urllib.request.urlopen

    # 1. Lightweight HEAD redirect check (avoids GitHub REST API rate limits)
    try:
        req = urllib.request.Request(
            GITHUB_LATEST_URL,
            method="HEAD",
            headers={"User-Agent": _USER_AGENT},
        )
        with opener(req, timeout=timeout) as resp:
            final_url = resp.geturl() or ""
            tag = _extract_tag_from_url(final_url)
            if tag:
                return tag, final_url
    except Exception:
        pass

    # 2. GitHub REST API fallback
    try:
        req = urllib.request.Request(
            GITHUB_API_LATEST_URL,
            headers={
                "User-Agent": _USER_AGENT,
                "Accept": "application/vnd.github+json",
            },
        )
        with opener(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            tag = (data.get("tag_name") or data.get("name") or "").strip()
            html_url = (data.get("html_url") or GITHUB_LATEST_URL).strip()
            if tag:
                return tag, html_url
    except Exception:
        pass

    # 3. Releases page HTML fallback
    try:
        req = urllib.request.Request(
            GITHUB_RELEASES_URL,
            headers={"User-Agent": _USER_AGENT},
        )
        with opener(req, timeout=timeout) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
            m = re.search(r'href="(/aymenchraf/MyAlgo/releases/tag/([^"/?#]+))"', html)
            if m:
                rel_path, raw_tag = m.group(1), m.group(2)
                return urllib.parse.unquote(raw_tag), f"https://github.com{rel_path}"
    except Exception:
        pass

    return None


def check_for_updates(current_version=APP_VERSION, timeout=6.0, urlopen_func=None):
    """Check GitHub releases and compare the latest version with current_version.

    Returns a dict with keys 'latest_version', 'release_url', 'update_available',
    or None if the check could not be completed.
    """
    info = fetch_latest_release(timeout=timeout, urlopen_func=urlopen_func)
    if not info:
        return None
    latest_version, release_url = info
    return {
        "latest_version": latest_version,
        "release_url": release_url,
        "update_available": is_newer_version(latest_version, current_version),
    }


class UpdateChecker(QObject):
    """Non-blocking background update checker emitting Qt signals on completion."""

    update_found = pyqtSignal(str, str)
    check_finished = pyqtSignal(bool, str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cancelled = False
        self._thread = None

    def cancel(self):
        self._cancelled = True

    def start_check(self, current_version=APP_VERSION, timeout=6.0):
        self._cancelled = False

        def _worker():
            result = check_for_updates(current_version=current_version, timeout=timeout)
            if self._cancelled:
                return
            if not result:
                self.check_finished.emit(False, "", "")
                return
            has_update = bool(result["update_available"])
            latest_ver = result["latest_version"]
            release_url = result["release_url"]
            self.check_finished.emit(has_update, latest_ver, release_url)
            if has_update:
                self.update_found.emit(latest_ver, release_url)

        self._thread = threading.Thread(target=_worker, daemon=True)
        self._thread.start()
