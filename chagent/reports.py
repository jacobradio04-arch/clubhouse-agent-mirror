"""کارنامهٔ عمومی کاربر + گزارش هاوس — عمیقترین گزارشهای مجاز از دیتای عمومی کلابهاوس.

ورودی فقط: @username / شناسهٔ کلاب / کد اتاق — بدون شناسهٔ عددی از کاربر.
"""
import time
from collections import defaultdict, Counter
from . import ch_api

def _fmt_dur(ms):
    s = int((ms or 0) / 1000)
    return f"{s//3600}h{(s%3600)//60:02d}m" if s >= 3600 else f"{s//60}m{s%60:02d}s"

def _uid_from(handle):
    """@username یا شناسهٔ کلاب یا عددی → user_id."""
    h = str(handle).strip().lstrip("@")
    d = ch_api.call("get_profile", {"username": h} if not h.isdigit() else {"user_id": int(h)})
    p = d.get("user_profile") or {}
    return p.get("user_id"), p

def user_report(handle, lang="fa"):
    """کارنامهٔ عمومی: پروفایل + ریپلیها + دقایق استیج + فالوها + الگوی فعالیت."""
    uid, p = _uid_from(handle)
    if not uid: return None
    name = p.get("name") or "—"
    lines = {"fa": [f"📇 کارنامهٔ عمومی «{name}» (@{p.get('username')})"],
             "en": [f"📇 Public report for “{name}” (@{p.get('username')})"]}
    L = lines[lang] if lang in lines else lines["en"]
    L.append(f"👥 {p.get('num_followers', 0)} / {p.get('num_following', 0)}  •  📅 {str(p.get('time_created'))[:10]}")
    # ریپلیها (تا ۵۰ مورد، ۳ صفحه)
    total_rooms, total_speech_ms, day_count = 0, 0, Counter()
    rooms = []
    for page in (1, 2, 3):
        d = ch_api.call(f"get_profile_replay_feed?user_id={uid}&page={page}&page_size=50")
        items = d.get("replays") or d.get("items") or []
        for r in items:
            rooms.append(r)
            ms = r.get("duration_ms") or 0
            total_speech_ms += int(ms or 0)
            ts = str(r.get("time_started") or r.get("created") or "")
            if len(ts) >= 10: day_count[ts[:10]] += 1
        if not (d.get("next_cursor") or (page == 1 and len(items) >= 50)): break
    total_rooms = len(rooms)
    if lang == "fa":
        L.append(f"🎙 ریپلیها: {total_rooms} اتاق • مجموع مدت: {_fmt_dur(total_speech_ms)}")
    else:
        L.append(f"🎙 Replays: {total_rooms} rooms • total {_fmt_dur(total_speech_ms)}")
    # فعالترین روزها
    top_days = "، ".join(f"{d} ({c})" for d, c in day_count.most_common(3)) or "—"
    L.append(("📅 فعالترین روزها: " if lang == "fa" else "📅 Most active days: ") + top_days)
    # نمونهٔ آخرین اتاقها با تیتر
    L.append(("🔻 آخرین اتاقها:" if lang == "fa" else "🔻 Latest rooms:"))
    for r in rooms[:6]:
        ch = r.get("channel_obj") or r
        topic = (ch.get("topic") or r.get("topic") or "—")[:44]
        code = ch.get("channel") or ""
        L.append(f"  • {topic} [{code}] {_fmt_dur(ch.get('duration_ms') or r.get('duration_ms') or 0)}")
    return "\n".join(L)

# ── 👤 «پروفایل من» کاربر در بات + تحلیل کامل اکانت ──
def my_profile_card(tg_id, ch_handle, lang="fa"):
    """کارت شخصی کاربر داخل بات: زبان، پلن، سهمیه، کلیدواژههای دیدهبانی + کارنامهٔ CH اگر متصل کرده باشد."""
    from . import db, config
    pl = db.plan_name(tg_id)
    today = __import__("time").strftime("%Y-%m-%d")
    left = db.quota_left(tg_id, config.FREE_DAILY_DOWNLOADS)
    watches = db.q("SELECT kind,target FROM watches WHERE tg_id=?", (tg_id,), fetch=True)
    dl_total = db.q("SELECT COUNT(*) FROM downloads WHERE tg_id=? AND status='done'", (tg_id,), fetch=True)[0][0]
    head = {"fa": "👤 پروفایل من در Clubhouse Agent", "en": "👤 My Clubhouse Agent profile"}.get(lang,
           "👤 My profile")
    lines = [head,
             f"🆔 Telegram: {tg_id}",
             ("💎 پلن: " + pl[0] + " — تا " + pl[1]) if pl else ("🎁 پلن: رایگان — سهمیهٔ امروز: " + str(left)),
             "⬇️ کل دانلودها: " + str(dl_total)]
    if watches:
        lines.append("🔔 دیدهبانیها: " + ", ".join(f"{k}:{t}" for k, t in watches[:6]))
    return "\n".join(lines)

def account_analysis(handle, lang="fa"):
    """تحلیل جامع اکانت (فقط دیتای عمومی): ریپلیها، دقایق، الگوی فعالیت، فالوها، مقایسه."""
    uid, p = _uid_from(handle)
    if not uid: return None
    name = p.get("name") or "—"
    L = {"fa": [f"📊 تحلیل اکانت «{name}» (@{p.get('username')})"],
         "en": [f"📊 Account analysis — “{name}” (@{p.get('username')})"]}
    L = L["fa"] if lang == "fa" else L["en"]
    L.append(f"👤 بیو: {(p.get('bio') or '—')[:220]}")
    L.append(f"📅 عضویت: {str(p.get('time_created'))[:10]} | 🌐 {p.get('url') or '—'}")
    # فالوها — get_following روی upstream 404 است؛ فقط شمارندههای پروفایل معتبر
    L.append(f"👥 فالوور: {p.get('num_followers', 0)} | فالووینگ: {p.get('num_following', 0)} | متقابل: {p.get('mutual_follows_count', 0)}")
    # پرچمهای محدودیت/حفاظت (عمومی)
    flags = []
    if p.get("has_protected_profile"): flags.append("🔒 ریپلیها مخفی (Protected)")
    if p.get("is_blocked_by_network"): flags.append("⛔ محدودشده در شبکه")
    if p.get("is_guest_user"): flags.append("👤 مهمان")
    if not p.get("can_dm"): flags.append("✉️ DM بسته")
    if not p.get("can_wave"): flags.append("👋 موج بسته")
    if flags: L.append("🚩 وضعیت: " + " | ".join(flags))
    else: L.append("🚩 وضعیت: بدون پرچم محدودیت عمومی")
    cl = p.get("social_clubs") or []
    if cl: L.append("🏛 هاوسها: " + ", ".join((c.get("name") or "?") for c in cl[:6]))
    # ریپلیها و الگو (POST — نسخهٔ GET همیشه خالی برمیگرداند)
    rooms, total_ms, days = 0, 0, __import__("collections").Counter()
    latest = []
    d = ch_api.call("get_profile_replay_feed", {"user_id": int(uid)})
    rs = d.get("replays") or d.get("items") or []
    rooms = len(rs)
    for r in rs:
        ch = r.get("channel_obj") or r
        total_ms += int(ch.get("duration_ms") or 0)
        ts = str(ch.get("time_created") or r.get("time_started") or "")
        if len(ts) >= 10: days[ts[:10]] += 1
        if len(latest) < 5: latest.append(ch)
    hours = round(total_ms / 3600000, 1)
    langs = __import__("collections").Counter((ch.get("language") or "?") for ch in rs)
    if langs:
        L.append("🌐 زبان اتاقها: " + ", ".join(f"{k}×{v}" for k, v in langs.most_common(4)))
    private = sum(1 for ch in rs if ch.get("is_private"))
    L.append(f"🔒 اتاقهای خصوصی: {private} از {rooms}")
    L.append(f"🎙 ریپلیها: {rooms} اتاق | مجموع پخش: {hours} ساعت")
    if days:
        L.append("📅 فعالترین روزها: " + ", ".join(f"{d} ({c})" for d, c in days.most_common(4)))
    if latest:
        L.append("🔻 آخرین اتاقها:")
        for ch in latest:
            L.append(f"  • {(ch.get('topic') or '—')[:44]} [{ch.get('channel')}]")
    return "\n".join(L)

def house_deep_report(club_id, lang="fa"):
    """گزارش عمیق هاوس: اتاقها، گویندههای برتر، دقایق، رشد."""
    spk = Counter(); rooms, listeners = 0, 0
    for page in (1, 2, 3, 4):
        d = ch_api.call(f"get_replays?page={page}&page_size=100&social_club_id={club_id}&full=true")
        rs = d.get("replays") or []
        rooms += len(rs)
        for r in rs:
            try: listeners += int(r.get("num_listeners") or 0)
            except (TypeError, ValueError): pass
            for s in (r.get("speakers") or []):
                spk[s.get("name") or "؟"] += 1
        if not d.get("next_cursor"): break
    top = "\n".join(f"  {i+1}. {n} — {c} rooms" for i, (n, c) in enumerate(spk.most_common(8)))
    if lang == "fa":
        return (f"🏢 گزارش عمیق هاوس {club_id}\n🎙 اتاقهای ریپلیدار: {rooms}\n"
                f"👥 مجموع شنوندهها: {listeners}\n⭐ گویندههای برتر:\n{top}")
    return (f"🏢 House deep report {club_id}\n🎙 Replay rooms: {rooms}\n"
            f"👥 Total listeners: {listeners}\n⭐ Top speakers:\n{top}")
