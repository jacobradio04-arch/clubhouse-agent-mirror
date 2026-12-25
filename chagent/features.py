"""قابلیتهای 🟢 — پروفایل، چت اتاق، آمار هاوس، خط زمانی گویندهها، کلیپ (همهٔ اتاقهای کلابهاوس)."""
import json, subprocess, tempfile, re
from pathlib import Path
from collections import defaultdict, Counter
from urllib.request import Request, urlopen
from . import ch_api, config

def _hdrs():
    return {"X-CH-Token": config.CH_TOKEN, "X-CH-UID": config.CH_UID,
            "X-CH-DeviceId": config.CH_DEVICE_ID, "User-Agent": config.USER_AGENT}

# ── 👤 کارت پروفایل ──
def profile(uid_or_username):
    body = ({"user_id": int(uid_or_username)} if str(uid_or_username).isdigit()
            else {"username": str(uid_or_username).lstrip("@")})
    d = ch_api.call("get_profile", body)
    p = d.get("user_profile") or {}
    if not p.get("name") and d.get("success") is False:
        return "پروفایل پیدا نشد."
    f = lambda k: p.get(k) if p.get(k) not in (None, "") else "—"
    return (f"👤 *{f('name')}* (@{f('username')})\n"
            f"🆔 `{f('user_id')}`\n"
            f"📝 {f('bio')}\n"
            f"👥 فالوور: {f('num_followers')} | فالووینگ: {f('num_following')}\n"
            f"📅 عضویت: {str(f('time_created'))[:10]}\n"
            f"📸 اینستا: {f('instagram')} | توییتر: {f('twitter')}")

# ── 💬 چت اتاق: آمار + جستجو ──
def chat_stats(channel, query=None):
    d = ch_api.call("get_channel_messages?channel=" + channel)
    msgs = d.get("messages") or []
    if not msgs: return "پیامی در چت این اتاق نیست."
    cnt = Counter()
    hits = []
    for m in msgs:
        u = m.get("user_profile") or {}
        name = u.get("name") or "؟"
        cnt[name] += 1
        if query and query.lower() in (m.get("text") or "").lower():
            hits.append(f"• {name}: {(m.get('text') or '')[:80]}")
    top = "، ".join(f"{n} ({c})" for n, c in cnt.most_common(5))
    out = f"💬 چت اتاق {channel}: آخرین {len(msgs)} پیام (مجموع واقعی ممکن است بیشتر باشد)\n🏆 پرحرفترین: {top}"
    if query:
        out += f"\n\n🔎 نتایج «{query}»:\n" + ("\n".join(hits[:10]) or "چیزی پیدا نشد")
    return out

# ── 📊 آمار هاوس ──
def house_stats(club_id):
    from collections import Counter
    spk, rooms, listeners = Counter(), 0, 0
    cursor, page = None, 1
    while page <= 3:
        d = ch_api.call(f"get_replays?page={page}&page_size=100&social_club_id={club_id}&full=true")
        rs = d.get("replays") or []
        rooms += len(rs)
        for r in rs:
            try: listeners += int(r.get("num_listeners") or 0)
            except (TypeError, ValueError): pass
            for s in (r.get("speakers") or []):
                spk[s.get("name") or "؟"] += 1
        cursor = d.get("next_cursor"); page += 1
        if not cursor: break
    top = "، ".join(f"{n} ({c} اتاق)" for n, c in spk.most_common(5)) or "—"
    return (f"📊 آمار هاوس {club_id}\n"
            f"🎙 اتاقهای دارای ریپلی: {rooms}\n"
            f"👥 مجموع شنوندهها (ریپلیها): {listeners}\n"
            f"⭐ فعالترین گویندهها: {top}")

# ── 👀 چه کسی بیشترین حرف را زد (خط زمانی گویندهها) ──
def talk_time(channel, lang="fa"):
    jr = ch_api.call("join_replay_channel", {"channel": channel, "reason": "listen"})
    url = jr.get("primary_speaker_list_url")
    if not url: return "خط زمانی گویندهها برای این ریپلی موجود نیست."
    total_ms = int((jr.get("source_channel") or {}).get("duration_ms") or jr.get("duration_ms") or 0)
    names = {}
    for u in (jr.get("all_primary_speaker_user_profiles") or []):
        names[str(u.get("user_id") or u.get("id") or "")] = u.get("name") or "؟"
    req = Request(url, headers=_hdrs())
    d = json.loads(urlopen(req, timeout=25).read().decode())
    trans = d.get("speaker_transitions") if isinstance(d, dict) else d
    if not trans: return "خط زمانی خالی بود."
    try:
        evs = [(int(t), str(uid)) for t, uid in trans]
    except (TypeError, ValueError):
        return "خط زمانی گویندهها فرمت غیرمنتظره داشت — گزارش به ادمین ارسال شد."
    from collections import defaultdict
    dur = defaultdict(int)
    for i, (t, uid) in enumerate(evs):
        end = evs[i + 1][0] if i + 1 < len(evs) else (total_ms or evs[-1][0])  # آخرین گوینده تا پایان ریپلی
        dur[uid] += max(0, end - t)
    rank = sorted(dur.items(), key=lambda x: -x[1])[:8]
    mm = lambda ms: f"{ms//60000}m{int(ms%60000/1000):02d}s"
    head = "⏱ چه کسی بیشترین حرف را زد — اتاق " + channel + ":" if lang == "fa" else f"⏱ Talk time — room {channel}:"
    lines = [head]
    lines += [f"{i+1}. {names.get(u, 'کاربر ' + u)}: {mm(s)}" for i, (u, s) in enumerate(rank)]
    return "\n".join(lines)



# ── 🎤 صدای جداگانهٔ هر گوینده (از تایملاین عمومی ریپلی + ffmpeg) ──
def per_speaker_audio(channel, progress=None):
    """خروجی: ([(نام, مسیر), ...], topic, meta) — برش صدای هر سخنران از ریپلی."""
    import concurrent.futures as cf
    import urllib.request
    jr = ch_api.call("join_replay_channel", {"channel": channel, "reason": "listen"})
    url = jr.get("audio_m3u8_url")
    st = jr.get("primary_speaker_list_url")
    if not url or not st:
        raise RuntimeError("این ریپلی تایملاین گویندهها ندارد")
    names = {str(u.get("user_id") or u.get("id") or ""): (u.get("name") or "speaker") 
             for u in (jr.get("all_primary_speaker_user_profiles") or [])}
    sc = jr.get("source_channel") or {}
    topic = (sc.get("topic") or channel).strip()[:50]
    tmp = Path(tempfile.mkdtemp(dir=config.WORKDIR, prefix="spk_"))
    pl = tmp / "p.m3u8"
    pl.write_bytes(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT}), timeout=30).read())
    segs = [l.strip() for l in pl.read_text().splitlines() if l.strip() and not l.startswith("#")]
    seg_urls = [x if x.startswith("http") else url.rsplit("/", 1)[0] + "/" + x for x in segs]
    seg_files = [tmp / ("%05d.ts" % i) for i in range(len(seg_urls))]
    def grab(iu):
        i, u = iu
        seg_files[i].write_bytes(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": config.USER_AGENT}), timeout=60).read())
    with cf.ThreadPoolExecutor(10) as ex:
        list(ex.map(grab, enumerate(seg_urls)))
    cat = tmp / "cat.ts"
    with open(cat, "wb") as f:
        for sf in seg_files: f.write(sf.read_bytes())
    # تایملاین: [t_ms, uid] — هر ورودی یعنی این کاربر تا ورودی بعدی روی صحنه است
    raw = json.loads(urllib.request.urlopen(urllib.request.Request(st, headers=_hdrs()), timeout=25).read().decode())
    trans = raw.get("speaker_transitions") if isinstance(raw, dict) else raw
    evs = sorted([(int(t), str(uid)) for t, uid in trans])
    # مدت واقعی صدا با ffprobe — برای برش دقیق آخرین بازه
    import subprocess as _sp
    pr = _sp.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                  "-of", "default=nw=1:nk=1", str(cat)], capture_output=True, text=True)
    total_s = float(pr.stdout.strip() or 0) or (len(segs) * 5)
    intervals = defaultdict(list)
    for i, (t, uid) in enumerate(evs):
        end = evs[i + 1][0] if i + 1 < len(evs) else int(total_s * 1000)
        if end > t:
            intervals[uid].append((t / 1000.0, (end - t) / 1000.0))
    results = []
    for uid, ivs in intervals.items():
        name = names.get(uid, "speaker_" + uid[-4:])
        outs = []
        for j, (ss, dt) in enumerate(ivs):
            seg = tmp / ("c_%s_%02d.mp3" % (uid[-6:], j))
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "%.3f" % ss,
                            "-t", "%.3f" % dt, "-i", str(cat), "-vn",
                            "-acodec", "libmp3lame", "-b:a", "64k", str(seg)],
                           check=True, timeout=300)
            outs.append(seg)
        lst = tmp / ("lst_%s.txt" % uid[-6:])
        lst.write_text("\n".join("file '%s'" % o for o in outs))
        final = tmp / ("%s.mp3" % _safe(name)[:40])
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                        "-i", str(lst), "-c", "copy", str(final)], check=True, timeout=600)
        if final.stat().st_size > 20000:
            results.append((name, final))
    return results, topic, tmp

# ── 🎬 کلیپ ۳۰ تا ۹۰ ثانیهای (فقط همان چانکِ لحظه) ──
def build_clip(channel, offset_s, dur_s):
    dur_s = max(15, min(90, int(dur_s or 30)))
    jr = ch_api.call("join_replay_channel", {"channel": channel, "reason": "listen"})
    url = jr.get("audio_m3u8_url")
    if not url: raise RuntimeError("ریپلی در دسترس نیست")
    sc = jr.get("source_channel") or {}
    topic = (sc.get("topic") or channel).strip()[:50]
    tmp = Path(tempfile.mkdtemp(dir=config.WORKDIR, prefix="clip_"))
    out = tmp / f"clip_{_safe(topic)}_{offset_s}s.mp3"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-ss", str(int(offset_s)),
           "-t", str(dur_s), "-i", url, "-vn", "-acodec", "libmp3lame", "-b:a", "96k", str(out)]
    subprocess.run(cmd, check=True, timeout=600)
    return out, f"🎬 کلیپ «{topic}» — ثانیهٔ {offset_s} تا {offset_s + dur_s}"

def _safe(name):
    return re.sub(r'[\\/:*?"<>|\s]+', "_", name).strip("_")[:60] or "clip"

# ── ⏰ یادآور اتاق زمانبندیشده ──
def scheduled_rooms(club_id=None):
    """اتاقهای زمانبندیشدهٔ آینده (برای یادآور) — کاوش جهانی با هر کلیدواژه."""
    d = ch_api.call("search", {"query": club_id or "", "limit_to_object_types": ["LiveChannel"], "page_size": 20})
    return d.get("items") or []
