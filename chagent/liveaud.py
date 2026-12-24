"""گوش دادن زندهٔ اتاق لایو — headless Chrome + AgoraRTC → webm چانک → ffmpeg → HLS.
start_live(code, appid, token, channel_id) → True/False | stop_live(code) | status."""
import os, shutil, subprocess, threading, time
from pathlib import Path

WORK = Path(os.environ.get("CHAGENT_WORK", "/root/persianclub/work"))
LISTEN_DIR = Path(__file__).resolve().parent / "live"
_proc = {}   # code -> dict(chrome, ffmpeg, stdin)

def hls_dir(code):
    d = WORK / "hls" / code
    d.mkdir(parents=True, exist_ok=True)
    return d

def _ffmpeg(code):
    d = hls_dir(code)
    out = d / "live.m3u8"
    p = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", "pipe:0",
         "-c:a", "aac", "-b:a", "64k", "-f", "hls",
         "-hls_time", "4", "-hls_list_size", "6", "-hls_flags", "delete_segments+append_list",
         str(out)],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return p

def _chrome(appid, token, channel, uid, port, logf):
    logf(f"appid={appid[:12] if appid else None} uid={uid}")
    from playwright.sync_api import sync_playwright
    pw = sync_playwright().start()
    b = pw.chromium.launch(args=["--no-sandbox", "--autoplay-policy=no-user-gesture-required",
                                 "--disable-web-security"])
    pg = b.new_page()
    pg.on("console", lambda m: logf(m.text))
    pg.goto(f"http://127.0.0.1:{port}/live/listener.html"
            f"?appid={appid}&token={token}&channel={channel}&uid={uid or ''}")
    return pw, b, pg

def start_live(code, appid, token, channel_id=None, port=3210):
    if code in _proc:
        return True, "already-running"
    def run():
        logs = []
        def logf(t):
            logs.append(str(t))
            (hls_dir(code) / "status.txt").write_text(" | ".join(logs[-6:]))
        try:
            pw, b, pg = _chrome(appid, token, code, channel_id, port, logf)
            ff = _ffmpeg(code)
            _proc[code] = {"pw": pw, "b": b, "pg": pg, "ff": ff, "logs": logs, "logf": logf}
        except Exception as e:
            logf("startFail:" + str(e)[:120])
    threading.Thread(target=run, daemon=True).start()
    return True, "starting"

def stop_live(code):
    s = _proc.pop(code, None)
    if not s: return False
    try:
        s["ff"].terminate()
        s["b"].close(); s["pw"].stop()
    except Exception: pass
    return True

def is_live_listening(code):
    s = _proc.get(code)
    if not s: return False
    try:
        return "recStarted" in " | ".join(s["logs"])
    except Exception:
        return False
