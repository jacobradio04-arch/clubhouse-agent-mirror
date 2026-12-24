"""آپلود به upload.am — برای فایلهای بزرگتر از حد تلگرام. پس از ارسال، آرشیو لوکال پاک میشود.
پروتکل: POST /upload/token → PUT bytes → POST /upload/confirm → لینک عمومی."""
import json
import urllib.request

BASE = "https://upload.am/api/v1"

def upload(file_path: str, name: str = None):
    """خروجی: (public_url, None) یا (None, error)."""
    import os
    tok = os.environ.get("UPLOAD_AM_TOKEN", "")
    if not tok:
        return None, "UPLOAD_AM_TOKEN تنظیم نشده"
    size = os.path.getsize(file_path)
    name = name or os.path.basename(file_path)
    # 1) presigned URL
    req = urllib.request.Request(f"{BASE}/upload/token",
        data=json.dumps({"file_name": name, "file_size": size}).encode(),
        headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}, method="POST")
    d = json.loads(urllib.request.urlopen(req, timeout=30).read().decode())
    up, key, uuid = d.get("upload_url"), d.get("object_key"), d.get("public_uuid")
    if not up:
        return None, "presigned URL نگرفتیم: " + str(d)[:120]
    # 2) PUT bytes (بدون هدر auth — امضای آماده)
    with open(file_path, "rb") as f:
        put = urllib.request.Request(up, data=f.read(), method="PUT")
        r = urllib.request.urlopen(put, timeout=600)
        etag = r.headers.get("ETag", "")
    # 3) confirm
    body = {"object_key": key, "public_uuid": uuid, "node_id": 1,
            "original_name": name, "size_bytes": size}
    req = urllib.request.Request(f"{BASE}/upload/confirm",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}, method="POST")
    d2 = json.loads(urllib.request.urlopen(req, timeout=30).read().decode())
    url = d2.get("public_url") or d2.get("url") or d2.get("link")
    if not url:
        return None, "confirm پاسخ لینک نداد: " + str(d2)[:150]
    return url, None
