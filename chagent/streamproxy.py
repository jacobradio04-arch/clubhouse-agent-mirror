"""پراکسی استریم m3u8 — VLC/mpv کاربر هدر Clubhouse نمیزند؛ ما واسطه میشویم.
GET /stream/<code>/play.m3u8        → پلیلیست بازنویسیشده
GET /stream/<code>/u/<b64url>       → سگمنت/زیرپلیلیست پراکسیشده
"""
import base64
import urllib.request
from pathlib import Path
from aiohttp import web
from . import ch_api, config, liveaud

UA = {"User-Agent": config.USER_AGENT}

def _b64e(s: str) -> str:
    return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")

def _b64d(s: str) -> str:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4)).decode()

async def playlist(request: web.Request):
    code = request.match_info["code"]
    base = f"/stream/{code}/u/"
    jr = ch_api.call("join_replay_channel", {"channel": code, "reason": "listen"})
    url = jr.get("audio_m3u8_url")
    if not url:
        return web.Response(status=404, text="replay unavailable")
    try:
        raw = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25).read()
    except Exception as e:
        return web.Response(status=502, text=f"upstream: {e}")
    prefix = url.rsplit("/", 1)[0] + "/"
    lines = []
    for line in raw.decode("utf-8", "ignore").splitlines():
        t = line.strip()
        if not t:
            lines.append(""); continue
        if t.startswith("#"):
            lines.append(t)
        elif t.startswith("http"):
            lines.append(base + _b64e(t))
        else:
            lines.append(base + _b64e(prefix + t))
    return web.Response(text="\n".join(lines) + "\n", content_type="application/vnd.apple.mpegurl")

async def segment(request: web.Request):
    try:
        target = _b64d(request.match_info["b64"])
        if not target.startswith("http"):
            return web.Response(status=400, text="bad target")
        raw = urllib.request.urlopen(urllib.request.Request(target, headers=UA), timeout=60).read()
        ctype = "video/mp2t" if target.endswith(".ts") else "application/vnd.apple.mpegurl"
        return web.Response(body=raw, content_type=ctype)
    except Exception as e:
        return web.Response(status=502, text=f"upstream: {e}")

async def livechunk(request: web.Request):
    """چانک webm از listener.html → ffmpeg stdin (حالت append)."""
    from chagent import liveaud as _la
    code = request.match_info["code"]
    if "status" in request.rel_url.query:
        st = _la._proc.get(code)
        if st:
            try: st["logf"](request.rel_url.query["status"])
            except Exception: pass
        return web.Response(text="status-noted")
    st = _la._proc.get(code)
    if not st or not st["ff"].stdin:
        # چانک بدون ffmpeg زنده — دور بریز ولی پاسخ بده تا rec کرش نکند
        return web.Response(text="no-fmpeg")
    try:
        st["ff"].stdin.write(await request.read())
        st["ff"].stdin.flush()
    except Exception as e:
        return web.Response(status=502, text=str(e)[:80])
    return web.Response(text="ok")

async def serve_hls(request: web.Request):
    path = (liveaud.hls_dir(request.match_info["code"]) / request.match_info.get("tail", "live.m3u8"))
    if not path.is_file():
        return web.Response(status=404, text="not yet")
    ctype = "application/vnd.apple.mpegurl" if path.suffix == ".m3u8" else "video/mp2t"
    return web.Response(body=path.read_bytes(), content_type=ctype)

async def serve_listener(request: web.Request):
    f = (Path(__file__).parent / "live" / "listener.html")
    return web.Response(body=f.read_bytes(), content_type="text/html")

async def serve_live_static(request: web.Request):
    """فایلهای static پوشهٔ live (SDK آگورا و ...)."""
    name = request.match_info.get("tail", "")
    f = (Path(__file__).parent / "live" / name).resolve()
    if not f.is_file() or not str(f).startswith(str(Path(__file__).parent / "live")):
        return web.Response(status=404, text="no")
    return web.Response(body=f.read_bytes())

def setup(app_runner_host="127.0.0.1", port=3210):
    """خروجی: AppRunner برای mount در event loop بات."""
    from pathlib import Path
    globals()["Path"] = Path
    app = web.Application()
    app.router.add_get("/stream/{code}/play.m3u8", playlist)
    app.router.add_get("/stream/{code}/u/{b64}", segment)
    app.router.add_post("/livechunk/{code}", livechunk)
    app.router.add_get("/live/listener.html", serve_listener)
    app.router.add_get("/live/{code}/{tail:.*}", serve_hls)
    app.router.add_get("/live/{tail:.*}", serve_live_static)
    app.router.add_get("/live/{code}", serve_hls)
    runner = web.AppRunner(app)
    return runner, app_runner_host, port
