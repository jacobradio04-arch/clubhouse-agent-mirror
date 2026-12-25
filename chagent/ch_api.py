"""کلاینت رله — GET/POST با هدرهای سشن تستی، بکوف نمایی روی 503/429، فقط jacobradio.cv."""
import json, time, urllib.request, urllib.error
from . import config

def _headers():
    return {
        "Content-Type": "application/json",
        "X-CH-Token": config.CH_TOKEN,
        "X-CH-UID": config.CH_UID,
        "X-CH-DeviceId": config.CH_DEVICE_ID,
        "User-Agent": config.USER_AGENT,
    }

def call(path, body=None, method=None, timeout=35, retries=3):
    """درخواست به رله. GET وقتی body=None و method=None. خروجی dict؛ خطا dict با success:false.
    401 → تفکیک throttle جعلی از مرگ سشن (sessionmgr.smart_call)."""
    if method is None:
        method = "GET" if body is None else "POST"
        path = "/" + path.lstrip("/")  # نرمالسازی — رله همیشه با / کار میکند
        url = path if path.startswith("http") else config.RELAY.rstrip("/") + path
    data = json.dumps(body).encode() if body is not None else None
    wait = 3
    for i in range(retries):
        req = urllib.request.Request(url, data=data, headers=_headers(), method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode("utf-8", "ignore")
                try: return json.loads(raw)
                except ValueError: return {"success": True, "raw": raw}
        except urllib.error.HTTPError as e:
            if e.code in (503, 429) and i < retries - 1:   # توقف و backoff — قانون رله
                time.sleep(wait); wait *= 2; continue
            if e.code == 401 and body is not None:
                return _smart(path, body)   # فقط برای POSTهای اکانتی
            return {"success": False, "error_message": f"HTTP {e.code}", "_code": e.code}
        except Exception as e:
            if i < retries - 1:
                time.sleep(wait); wait *= 2; continue
            return {"success": False, "error_message": str(e)}
    return {"success": False, "error_message": "retry exhausted"}

import contextlib, threading
_401_lock = threading.Lock()  # دو 401 همزمان = دو revive با رمز — جلوگیری با قفل

def search(q, page_size=20, types=("LiveChannel",)):
    """جستجو — بدون limit_to_object_types سرور 400 میدهد (کشف زندهٔ ۲۰۲۶-۱۲-۲۵)."""
    return call("search", {"query": q, "limit_to_object_types": list(types), "page_size": page_size}, retries=2)

def _smart(path, body):
    """هندل 401 بدون بازگشت بازگشتی: probe /me → throttle جعلی یا احیا + retry."""
    if not _401_lock.acquire(blocking=False):
        # یک نخ دیگر همین الان درحال probe/revive است — منتظر نمان (deadlock با قفل سشن)
        return {"success": False, "error_message": "HTTP 401", "_code": 401}
    try:
        from . import sessionmgr
        ok, _ = sessionmgr.probe_alive()
        if ok:
            return {"success": False, "error_message": "سرور موقتاً شلوغ است — چند لحظه بعد دوباره", "_throttle": True}
        from . import config as _c
        s = sessionmgr._find(_c.CH_UID) or sessionmgr.active()
        if not s:
            return {"success": False, "error_message": "HTTP 401", "_code": 401}
        rv = sessionmgr.revive(s)
        if not rv.get("success"):
            sessionmgr._notify(f"🚨 سشن {s.get('name')} (uid {s.get('uid')}) مرده و احیا ناموفق: {rv.get('error_message')}")
            return rv | {"_code": 401}
        # با سشن تازه یک تلاش
        url = config.RELAY.rstrip("/") + "/" + path.lstrip("/")
        req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=_headers(), method="POST")
        try:
            with urllib.request.urlopen(req, timeout=35) as r:
                raw = r.read().decode("utf-8", "ignore")
                return json.loads(raw)
        except urllib.error.HTTPError as e:
            return {"success": False, "error_message": f"HTTP {e.code}", "_code": e.code}
    finally:
        _401_lock.release()  # قفل همیشه آزاد میشود تا 401های بعدی هم هندل شوند
