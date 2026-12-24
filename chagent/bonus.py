"""۸ قابلیت بونوس فقط-خواندنی (get_*/search_*) — هیچ عملیات نوشتنی کلابهاوس از بات.
هر تابع ورودی متنی کاربر را میگیرد و متن تلگرامی برمیگرداند؛ خطا همیشه فارسی/انگلیسی راهنما."""
import json, csv, io
from collections import Counter
from . import ch_api, config

def _room(txt):
    """کد اتاق از لینک/متن."""
    import re
    m = re.search(r"clubhouse\.com/(?:room|i)/[^?&/]*?([A-Za-z0-9]{5,32})(?:\?|$)", txt or "")
    if m: return m.group(1)
    m = re.search(r"clubhouse\.com/room/([A-Za-z0-9]{5,32})", txt or "")
    if m: return m.group(1)
    m = re.search(r"[?&]channel=([A-Za-z0-9]{5,32})", txt or "")
    if m: return m.group(1)
    t = (txt or "").strip()
    return t if re.fullmatch(r"[A-Za-z0-9]{5,32}", t) else None

def _user(txt):
    import re
    m = re.search(r"clubhouse\.com/@([A-Za-z0-9_.]{2,40})", txt or "")
    if m: return m.group(1)
    t = (txt or "").strip().lstrip("@")
    return t if re.fullmatch(r"[A-Za-z0-9_.]{2,40}", t) else None

def _err(e, fa, en):
    return f"❌ {fa}\n(❌ {en}: {e})"

# 1️⃣ اتاقهای لایو الان + گویندهها
def live_now(txt, lang="fa"):
    try:
        q = (txt or "").strip() or "a"
        d = ch_api.call("search", {"query": q, "limit_to_object_types": ["LiveChannel"], "page_size": 10})
        items = d.get("items") or []
        if not items: return "«%s» — اتاق لایویی پیدا نشد. کلیدواژهٔ دیگری بفرست." % q
        lines = ["🔴 اتاقهای لایو الان:"]
        for it in items:
            ch = it.get("channel_obj") or it.get("channel") or {}
            spks = ", ".join((s.get("name") or "") for s in (ch.get("speakers") or [])[:4]) or "—"
            lines.append(f"• 🎙 {ch.get('topic') or '—'}\n  👥 {(ch.get('num_all') or ch.get('num_listeners') or '?')} شنونده | 🎤 {spks or '—'}\n  کد: {ch.get('channel')}")
        return "\n".join(lines)
    except Exception as e:
        return _err(e, "خطا در گرفتن اتاقهای لایو", "live rooms error")

# 2️⃣ حاضران و نقشهای اتاق
def audience(txt, lang="fa"):
    try:
        code = _room(txt)
        if not code: return "کد یا لینک اتاق معتبر بفرست."
        d = ch_api.call("join_channel", {"channel": code, "attribute": "listener"})
        ch = d if d.get("channel") else {}
        if not ch: return "اتاق پیدا نشد یا تمام شده است."
        sp = ch.get("speakers") or [u for u in (ch.get("users") or []) if u.get("is_speaker")]
        others = [u for u in (ch.get("users") or []) if not u.get("is_speaker")]
        lines = [f"👥 حاضران اتاق {code}:", f"🎤 گویندهها ({len(sp)}):"]
        lines += [f"  • {s.get('name')}" for s in sp[:12]]
        lines.append(f"🙋 سایر حاضران ({len(others)}):")
        lines += [f"  • {u.get('name')}" for u in others[:12]]
        return "\n".join(lines)
    except Exception as e:
        return _err(e, "خطا در حاضران اتاق", "audience error")

# 3️⃣ لایک/واکنش پیامهای اتاق
def likes(txt, lang="fa"):
    try:
        code = _room(txt)
        if not code: return "کد یا لینک اتاق معتبر بفرست."
        d = ch_api.call("get_channel_messages?channel=" + code)
        msgs = d.get("messages") or []
        cnt = Counter()
        for m in msgs:
            for r in (m.get("reactions") or m.get("likes") or []):
                cnt[(r.get("reaction") or "❤️")] += 1
        if not msgs: return "پیامی در چت این اتاق نیست."
        if not cnt: return "در پیامهای این اتاق واکنشی ثبت نشده (یا رله واکنشها را نمیدهد)."
        lines = [f"❤️ واکنشهای اتاق {code} (در {len(msgs)} پیام اخیر):"]
        lines += [f"  • {k}: {v}" for k, v in cnt.most_common(8)]
        return "\n".join(lines)
    except Exception as e:
        return _err(e, "خطا در واکنشها", "likes error")

# 4️⃣ بجها، هاوسها و گراف اجتماعی عمومی کاربر
def badges(txt, lang="fa"):
    try:
        uh = _user(txt)
        if not uh: return "@username یا لینک پروفایل معتبر بفرست."
        body = {"username": uh} if not uh.isdigit() else {"user_id": int(uh)}
        d = ch_api.call("get_profile", body)
        p = d.get("user_profile") or {}
        if not p.get("name"): return "پروفایل پیدا نشد."
        lines = [f"🏅 {p.get('name')} (@{p.get('username')})"]
        bs = p.get("badges") or []
        if bs: lines.append("• بجها: " + ", ".join(str(b.get("name") or b) for b in bs[:10]))
        cl = p.get("clubs") or p.get("social_clubs") or []
        if cl: lines.append("• هاوسها: " + ", ".join(str(c.get("name") or c) for c in cl[:10]) + (f" (+{len(cl)-10})" if len(cl) > 10 else ""))
        lines.append(f"• فالوور: {p.get('num_followers') or 0} | فالووینگ: {p.get('num_following') or 0}")
        if p.get("num_followers") and p.get("num_following"):
            ratio = int(p["num_following"]) and round(int(p["num_followers"]) / max(1, int(p["num_following"])), 1)
            lines.append(f"• نسبت فالوور/فالووینگ: {ratio}")
        return "\n".join(lines)
    except Exception as e:
        return _err(e, "خطا در بجها و هاوسها", "badges error")

# 5️⃣ پیشنهاد هاوس / مرور موضوعی
def discover(txt, lang="fa"):
    try:
        q = (txt or "").strip()
        if not q: return "یک موضوع بفرست (مثلاً موسیقی، استارتاپ، فوتبال) تا هاوسهای مرتبط را پیدا کنم."
        d = ch_api.call("search", {"query": q, "limit_to_object_types": ["SocialClub"], "page_size": 10})
        items = d.get("items") or []
        if not items: return f"هاوسی برای «{q}» پیدا نشد."
        lines = [f"🏢 هاوسهای مرتبط با «{q}»:"]
        for it in items:
            sc = it.get("social_club") or {}
            lines.append(f"• {sc.get('name') or '—'}\n  👥 {(sc.get('num_members') or '?')} عضو | id: {sc.get('social_club_id')}")
        return "\n".join(lines)
    except Exception as e:
        return _err(e, "خطا در کشف هاوسها", "discover error")

# 6️⃣ تاریخچه اقدامات مودر (خوانشی از چت اتاق)
def modlog(txt, lang="fa"):
    try:
        code = _room(txt)
        if not code: return "کد یا لینک اتاق معتبر بفرست."
        d = ch_api.call("get_channel_messages?channel=" + code)
        msgs = d.get("messages") or []
        evs = []
        for m in msgs:
            t = (m.get("text") or "")
            u = (m.get("user_profile") or {}).get("name") or "؟"
            if any(k in t.lower() for k in ["muted", "unmuted", "kicked", "banned", "made moderator", "added speaker", "removed speaker"]):
                evs.append(f"• {u}: {t[:80]}")
        if not evs: return "در پیامهای این اتاق ردپای اقدام مودر پیدا نشد (یا در ۲۰ پیام آخر نیست)."
        return f"🛡 اقدامات مودری که در چت اتاق {code} دیده شد:\n" + "\n".join(evs[:15])
    except Exception as e:
        return _err(e, "خطا در تاریخچه مودر", "modlog error")

# 7️⃣ خروجی CSV/JSON زمان صحت گویندهها
def talkcsv(txt, lang="fa"):
    try:
        code = _room(txt)
        if not code: return "کد یا لینک اتاق ریپلی معتبر بفرست."
        from . import features
        jr = ch_api.call("join_replay_channel", {"channel": code, "reason": "listen"})
        url = jr.get("primary_speaker_list_url")
        if not url: return "این ریپلی تایملاین گویندهها ندارد."
        from urllib.request import Request, urlopen
        raw = urlopen(Request(url, headers={"X-CH-Token": config.CH_TOKEN, "X-CH-UID": config.CH_UID,
              "X-CH-DeviceId": config.CH_DEVICE_ID, "User-Agent": config.USER_AGENT}), timeout=25).read().decode()
        data = json.loads(raw)
        trans = data.get("speaker_transitions") if isinstance(data, dict) else data
        names = {str(u.get("user_id") or u.get("id")): (u.get("name") or "؟")
                 for u in (jr.get("all_primary_speaker_user_profiles") or [])}
        total_ms = int((jr.get("source_channel") or {}).get("duration_ms") or jr.get("duration_ms") or 0)
        evs = [(int(t), str(u)) for t, u in trans]
        from collections import defaultdict
        dur = defaultdict(int)
        for i, (t, u) in enumerate(evs):
            end = evs[i + 1][0] if i + 1 < len(evs) else (total_ms or evs[-1][0])
            dur[u] += max(0, end - t)
        buf = io.StringIO(); w = csv.writer(buf)
        w.writerow(["speaker", "user_id", "minutes", "seconds", "percent"])
        ranked = sorted(dur.items(), key=lambda x: -x[1])
        tot = sum(dur.values()) or 1
        for u, s in ranked:
            w.writerow([names.get(u, u), u, s // 60000, int(s % 60000 / 1000), round(100 * s / tot, 1)])
        from pathlib import Path
        out = config.WORKDIR / f"talk_{code}.csv"
        out.write_text(buf.getvalue(), encoding="utf-8")
        return f"📄 فایل CSV زمان صحت گویندههای اتاق {code} ساخته شد — در پیام بعدی میآید.\n{out}"
    except Exception as e:
        return _err(e, "خطا در ساخت CSV", "talk csv error")

# 8️⃣ لینک استریم m3u8 بدون دانلود کامل
def m3u8(txt, lang="fa"):
    try:
        code = _room(txt)
        if not code: return "کد یا لینک اتاق ریپلی معتبر بفرست."
        jr = ch_api.call("join_replay_channel", {"channel": code, "reason": "listen"})
        url = jr.get("audio_m3u8_url")
        if not url: return "ریپلی در دسترس نیست."
        sc = jr.get("source_channel") or {}
        return (f"🎧 لینک استریم مستقیم اتاق {code}\n"
                f"🎙 {(sc.get('topic') or '—')}\n"
                f"(در VLC/mpv باز کن: Media → Open Network Stream)\n\n{url}")
    except Exception as e:
        return _err(e, "خطا در گرفتن لینک استریم", "m3u8 error")

RUNNERS = {"live": live_now, "audience": audience, "likes": likes, "badges": badges,
           "discover": discover, "modlog": modlog, "talkcsv": talkcsv, "m3u8": m3u8}

def run(which, txt, lang="fa"):
    f = RUNNERS.get(which)
    if not f: return "🚧 این قابلیت هنوز وصل نشده."
    return f(txt, lang)
