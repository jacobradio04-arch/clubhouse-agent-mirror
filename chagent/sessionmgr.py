"""مدیریت سشنها — بر اساس REA/06 و قانون آهن:
- سشنها از ch-sessions.json (chmod 600) خوانده میشوند؛ هر اکانت DeviceId ثابت دارد.
- روی 401: ابتدا پراب /me (تفکیک throttle جعلی از مرگ واقعی — REA/08 بند ۳).
- مرگ واقعی → احیای خودکار با complete_password_auth (رمز از env فقط — هرگز در کد/لاگ/کامیت).
- هیچ write تأییدنشده و هیچ اکانت اضافه — قانون ۶ بندی.
"""
import json, os, threading, time, urllib.request
from . import config
from . import ch_api

SESSIONS_FILE = os.environ.get("CH_SESSIONS_FILE", "/root/persianclub/ch-sessions.json")
STATUS_FILE = "/root/persianclub/session-status.json"

# قفل سشن: probe/revive موقتاً config.CH_TOKEN را عوض میکنند؛ بدون این قفل،
# درخواستهای همزمان نخهای دیگر با توکن اکانت اشتباه به رله میروند.
_sess_lock = threading.Lock()

def _load():
    try:
        return json.load(open(SESSIONS_FILE))
    except Exception:
        return []

def _save(sessions):
    # نوشتن اتمیک: نوشتن در فایل موقت + os.replace — کرش وسط نوشتن هرگز
    # ch-sessions.json را خراب نمیکند و chmod 600 همیشه قبل از جایگزینی اعمال میشود.
    tmp = SESSIONS_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(sessions, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, 0o600)
    os.replace(tmp, SESSIONS_FILE)

def _find(uid):
    for s in _load():
        if str(s.get("uid")) == str(uid):
            return s
    return None

def _apply(s):
    """سشن فعال را در config میگذارد."""
    config.CH_TOKEN = s["token"]
    config.CH_UID = str(s["uid"])
    if s.get("device_id"):
        config.CH_DEVICE_ID = s["device_id"]

def active():
    """سشن اصلی بات (نام از env یا اولین)."""
    want = os.environ.get("CH_ACTIVE_SESSION", "acc2-main")
    sess = _load()
    for s in sess:
        if want in (s.get("name") or ""):
            return s
    return sess[0] if sess else None

def probe_alive(token=None, uid=None):
    """پراب /me — True یعنی سشن سالم (حتی اگر endpoint دیگر 401 جعلی داد)."""
    t = token or config.CH_TOKEN
    u = str(uid or config.CH_UID)
    old = (config.CH_TOKEN, config.CH_UID)
    with _sess_lock:  # توکن موقت — بدون قفل، نخهای دیگر با توکن اشتباه میروند
        config.CH_TOKEN, config.CH_UID = t, u
        try:
            r = ch_api.call("me", {"return_following_ids": False}, retries=1)
            return bool(r.get("success")), r
        finally:
            config.CH_TOKEN, config.CH_UID = old

def _notify(text):
    """گزارش فوری تلگرام به مالک — بدون لاگ کردن secret."""
    try:
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{config.BOT_TOKEN}/sendMessage",
            data=json.dumps({"chat_id": config.ADMIN_CHAT_ID, "text": text}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.urlopen(req, timeout=15).read()
    except Exception:
        pass

def revive(s):
    """احیای یک سشن با complete_password_auth + DeviceId ثابت (REA/06 بند ۴)."""
    pw = os.environ.get("CH_PASSWORD", "")
    if not pw:
        return {"success": False, "error_message": "no password in env"}
    if not s.get("phone"):
        return {"success": False, "error_message": "no phone in session record"}
    body = {"password": pw, "phone_number": s["phone"], "phoneNumber": s["phone"]}
    old_dev = config.CH_DEVICE_ID
    with _sess_lock:  # DeviceId + توکن حین احیا؛ همزمانی با probe/متدهای دیگر ممنوع
        if s.get("device_id"):
            config.CH_DEVICE_ID = s["device_id"]  # DeviceId ثابت — تصادفی = 400 ضدسوءاستفاده
        try:
            r = ch_api.call("complete_password_auth", body, retries=1)
        finally:
            config.CH_DEVICE_ID = old_dev
    if not r.get("success") or not r.get("auth_token"):
        _mark(s, "revive-failed", (r.get("error_message") or "")[:60])
        return r
    s["token"] = r["auth_token"]
    s["uid"] = str((r.get("user_profile") or {}).get("user_id") or s.get("uid"))
    s["since"] = time.strftime("%F %T")
    sessions = _load()
    for i, x in enumerate(sessions):
        if str(x.get("uid")) == str(s["uid"]):
            sessions[i] = s
    _save(sessions)
    _apply(s)
    _mark(s, "revived")
    _notify(f"🔑 سشن {s.get('name')} (uid {s.get('uid')}) به‌صورت خودکار احیا شد (complete_password_auth).")
    return r

def _mark(s, state, err=""):
    """وضعیت برای نگهبان کرونی — بدون توکن."""
    try:
        st = {"uid": s.get("uid"), "name": s.get("name"), "state": state,
              "err": err, "at": time.strftime("%F %T")}
        try:
            cur = json.load(open(STATUS_FILE))
        except Exception:
            cur = {}
        cur[str(s.get("uid"))] = st
        json.dump(cur, open(STATUS_FILE, "w"), ensure_ascii=False, indent=1)
    except Exception:
        pass

def smart_call(path, body=None, retries=2):
    """لایهٔ بالای call با تفکیک 401 جعلی throttle از مرگ واقعی + احیای خودکار."""
    r = ch_api.call(path, body, retries=retries)
    if r.get("success") or r.get("_code") != 401:
        return r
    # 401 — پراب /me: اگر 200 بود throttle جعلی است (REA/08)
    ok, me = probe_alive()
    if ok:
        return {"success": False, "error_message": "سرور موقتاً شلوغ است — چند لحظه بعد دوباره", "_throttle": True}
    # مرگ واقعی → احیا
    s = _find(config.CH_UID) or active()
    if not s:
        return r
    rv = revive(s)
    if not rv.get("success"):
        _notify(f"🚨 سشن {s.get('name')} (uid {s.get('uid')}) مرده است و احیا ناموفق: {rv.get('error_message')}")
        return rv | {"error_message": "سشن مرده و احیا ناموفق — " + (rv.get("error_message") or "")}
    # یک بار تلاش مجدد با سشن تازه
    return ch_api.call(path, body, retries=1)
