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
    """درخواست به رله. GET وقتی body=None و method=None. خروجی dict؛ خطا dict با success:false."""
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
            return {"success": False, "error_message": f"HTTP {e.code}", "_code": e.code}
        except Exception as e:
            if i < retries - 1:
                time.sleep(wait); wait *= 2; continue
            return {"success": False, "error_message": str(e)}
    return {"success": False, "error_message": "retry exhausted"}
