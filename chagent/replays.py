"""سرویس ریپلی و جستجو — همهٔ اتاقهای کلابهاوس (نه فقط یک هاوس)."""
import re, subprocess, tempfile, time, shutil
from pathlib import Path
from . import ch_api, config

def search(query, limit=10):
    """جستجوی عمومی: اتاقها/هاوسها/کاربران با کلیدواژه — همهٔ کلابهاوس."""
    d = ch_api.call("search", {"query": query, "limit_to_object_types": ["LiveChannel"],
                               "page_size": limit})
    return d.get("items") or []

def search_users(query, limit=10):
    d = ch_api.call("search", {"query": query, "limit_to_object_types": ["User"],
                               "page_size": limit})
    return d.get("items") or []

def club_replays(club_id, page=1, page_size=50, cursor=None):
    """ریپلیهای یک هاوس (GET فقط). برای دیدهبان اعلان ریپلی جدید."""
    qs = f"page={page}&page_size={page_size}&social_club_id={club_id}&full=true"
    if cursor: qs += f"&next_cursor={cursor}"
    d = ch_api.call("get_replays?" + qs)
    return {"replays": d.get("replays") or [], "next_cursor": d.get("next_cursor")}

def join_replay(channel):
    return ch_api.call("join_replay_channel", {"channel": channel, "reason": "listen"})

def download_replay_fast(channel, progress=None, out_ext="ogg", q="5"):
    """دانلود سریع: همهٔ سگمنتهای m3u8 موازی (۱۰ رشته) → یکگذر ffmpeg → OGG VBR (حجم کم، کیفیت حفظ).
    خروجی: (Path, topic, meta)."""
    import concurrent.futures as cf
    import urllib.request
    jr = join_replay(channel)
    url = jr.get("audio_m3u8_url")
    if not url: raise RuntimeError(jr.get("error_message") or "ریپلی در دسترس نیست")
    sc = jr.get("source_channel") or {}
    topic = (sc.get("topic") or channel).strip()[:60]
    tmp = Path(tempfile.mkdtemp(dir=config.WORKDIR, prefix="dl_"))
    pl = tmp / "p.m3u8"
    req = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT})
    pl.write_bytes(urllib.request.urlopen(req, timeout=30).read())
    segs = [l.strip() for l in pl.read_text().splitlines()
            if l.strip() and not l.startswith("#")]
    if not segs: raise RuntimeError("پلیلیست خالی بود")
    seg_urls = [s if s.startswith("http") else url.rsplit("/", 1)[0] + "/" + s for s in segs]
    seg_files = [tmp / f"{i:05d}.ts" for i in range(len(seg_urls))]
    t0 = time.time()
    def grab(iu):
        i, u = iu
        data = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": config.USER_AGENT}), timeout=60).read()
        seg_files[i].write_bytes(data)
    with cf.ThreadPoolExecutor(10) as ex:
        list(ex.map(grab, enumerate(seg_urls)))
    dl_s = time.time() - t0
    concat = tmp / "cat.ts"
    with open(concat, "wb") as f:
        for sf in seg_files: f.write(sf.read_bytes())
    out = tmp / f"{_safe(topic)}.{out_ext}"
    codec = ["-c:a", "libmp3lame", "-q:a", "2"] if out_ext == "mp3" else ["-c:a", "libvorbis", "-q:a", q]
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(concat), "-vn"] + codec + [str(out)],
                   check=True, timeout=1800)
    if progress: progress("done")
    return out, topic, sc, {"segments": len(segs), "download_s": round(dl_s, 1)}

def download_replay(channel, progress=None):
    """سازگاری قدیمی — حالا مسیر سریع OGG را صدا میزند."""
    out, topic, sc, _ = download_replay_fast(channel, progress)
    return out, topic, sc

def _safe(name):
    return re.sub(r'[\\/:*?"<>|\s]+', "_", name).strip("_")[:80] or "replay"

def cleanup(path: Path):
    shutil.rmtree(path.parent, ignore_errors=True)

def room_messages(channel):
    d = ch_api.call("get_channel_messages?channel=" + channel)
    return d.get("messages") or []
