"""Remote version gate.

A tiny JSON file on the web can retire an old build:

    {"min_version": "4.1.5", "latest": "4.3.4", "message": "请更新到 4.3.4"}

The answer is cached in the user config directory, so a machine that has seen
the manifest once keeps enforcing it while offline.  Nothing is fetched while
ENDPOINT is empty, so an unreleased build never phones home.
"""
import json
import os
import threading
import time
import urllib.request

import bpy

ENDPOINT = os.environ.get("MIKUMIKUTOON_VERSION_URL", "")
#: Ordered by freshness, not speed: jsDelivr caches the branch for hours and was
#: serving a stale 4.1.0 while the repo already had 4.1.2 (measured 2026-11-21),
#: so the authoritative raw file goes first and jsDelivr only as a last resort.
ENDPOINTS = (
    "https://raw.githubusercontent.com/zhouhanjue/MikuMikuToon/refs/heads/main/version.json",
    "https://api.github.com/repos/zhouhanjue/MikuMikuToon/contents/version.json?ref=main",
    "https://ghproxy.net/https://raw.githubusercontent.com/zhouhanjue/MikuMikuToon/refs/heads/main/version.json",
    "https://fastly.jsdelivr.net/gh/zhouhanjue/MikuMikuToon@main/version.json",
)
CACHE_NAME = "mikumikutoon_version.json"
ENDPOINT_PAGE = "https://extensions.blender.org/add-ons/miku-miku-toon/"
TIMEOUT = 5.0
INTERVAL = 6 * 3600.0
STATE = {"result": None, "fresh": False, "done": False}
_LOCK = threading.Lock()


def _path():
    try:
        base = bpy.utils.user_resource("CONFIG", create=True)
    except Exception:
        base = os.path.expanduser("~")
    return os.path.join(base, CACHE_NAME)


def _load():
    try:
        with open(_path(), "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save(data):
    try:
        with open(_path(), "w", encoding="utf-8") as handle:
            json.dump(data, handle)
    except Exception as error:
        print("[MikuMikuToon] version cache not written: %s" % error)


def parse(text):
    parts = []
    for chunk in str(text or "").replace("-", ".").split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts)


def current_text():
    try:
        from . import _VERSION
        return _VERSION
    except Exception:
        return "0"


def data():
    """Newest of the in-memory snapshot and the file on disk.

    Another Blender instance (or an updated manifest written while this session
    runs) can retire the build mid-session; the disk copy wins when it is newer,
    otherwise a long-running session would keep honouring its startup snapshot.
    """
    stored = _load()
    cached = STATE.get("result")
    if not isinstance(cached, dict) or not cached:
        return stored
    try:
        newer = float(stored.get("checked", 0) or 0) > float(cached.get("checked", 0) or 0)
    except (TypeError, ValueError):
        newer = False
    if newer:
        STATE["result"] = stored
        return stored
    return cached


def clear_cache():
    """\u5220\u6389\u7248\u672c\u7f13\u5b58\uff0c\u8ba9\u672c\u6b21\u542f\u52a8\u91cd\u65b0\u8054\u7f51\u67e5\u3002"""
    removed = 0
    try:
        path = _path()
        if os.path.isfile(path):
            os.remove(path)
            removed = 1
    except Exception:
        removed = 0
    STATE["result"] = None
    return removed


def latest():
    """The newest published version, or None when the cache holds none."""
    return parse(data().get("latest", "")) or None


def wanted():
    """Highest version this build must reach, or None when it may run.

    ``min_version`` retires a bad build; ``force`` turns ``latest`` into a hard
    floor, so "the newest release is the only one allowed" is one flag away.
    """
    stored = data()
    if stored.get("block") is False:
        return None
    floor = parse(stored.get("min_version", ""))
    if stored.get("force") is True:
        newest = parse(stored.get("latest", ""))
        if newest and (not floor or newest > floor):
            floor = newest
    if not floor:
        return None
    if parse(current_text()) < floor:
        return floor
    return None


def minimum():
    """The version this build must reach, or None when it may keep running."""
    return wanted()


def check_now():
    """Fetch the manifest right now (the panel button), no thread involved."""
    parsed = fetch_any()
    with _LOCK:
        _save(parsed)
        STATE["result"] = parsed
        STATE["fresh"] = False
    return parsed


def message():
    wanted = minimum()
    if wanted is None:
        return ""
    note = data().get("message") or ""
    if not note:
        note = "MikuMikuToon %s 已停止工作，请更新到 %s" % (current_text(), ".".join(str(part) for part in wanted))
    return note


def enforce():
    """Raise when this build is retired; the operators call this first."""
    wanted = minimum()
    if wanted is None:
        return
    raise RuntimeError(message())


def _fetch(url):
    headers = {"User-Agent": "MikuMikuToon/%s" % current_text(), "Cache-Control": "no-cache"}
    if "api.github.com" in url:
        headers["Accept"] = "application/vnd.github.raw"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
        payload = answer.read(65536).decode("utf-8", "replace")
    parsed = json.loads(payload)
    if not isinstance(parsed, dict):
        raise ValueError("manifest is not an object")
    parsed["checked"] = time.time()
    return parsed


def candidates():
    """Endpoints to try, in order; the env override short-circuits the list."""
    if ENDPOINT:
        return (ENDPOINT,)
    return tuple(ENDPOINTS)


def fetch_any():
    """First endpoint that answers wins; every failure is reported in one line."""
    errors = []
    for url in candidates():
        try:
            parsed = _fetch(url)
            parsed["source"] = url.split("/")[2]
            return parsed
        except Exception as error:
            errors.append("%s: %s" % (url.split("/")[2], error))
    raise RuntimeError("; ".join(errors))


def _worker():
    try:
        parsed = fetch_any()
    except Exception as error:
        print("[MikuMikuToon] version check skipped: %s" % error)
        return
    with _LOCK:
        _save(parsed)
        STATE["result"] = parsed
        STATE["fresh"] = True


def _popup():
    """只打一条提示 + 面板红条，不再自动弹模态对话框。

    模态对话框会抢焦点，渲染中/渲染后出现会让 Blender 看起来像卡死；
    真想看详情点面板上的红条（mikumikutoon.outdated_notice）就行。
    """
    note = message()
    if not note or STATE.get("shown"):
        return
    STATE["shown"] = True
    print("[MikuMikuToon] %s" % note)


def _poll():
    if STATE.get("fresh"):
        STATE["fresh"] = False
    _popup()
    if STATE.get("shown") or not message():
        return None
    return 5.0


def start():
    if not candidates():
        return
    stored = data()
    STATE["result"] = stored or None
    _popup()
    # Every Blender start asks the server again: the gate has to notice a release
    # that happened while the editor was closed, so the cache age is not consulted.
    threading.Thread(target=_worker, daemon=True).start()
    try:
        if not bpy.app.timers.is_registered(_poll):
            bpy.app.timers.register(_poll, first_interval=5.0, persistent=True)
    except Exception as error:
        print("[MikuMikuToon] update watcher not started: %s" % error)


def stop():
    try:
        if bpy.app.timers.is_registered(_poll):
            bpy.app.timers.unregister(_poll)
    except Exception:
        pass
