"""هندلرهای تلگرام — چندزبانه (fa/en/ar/ru/hi/zh). اول اجرا: انتخاب زبان."""
import json, re
from pathlib import Path
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command
from . import db, replays, config, features, i18n, reports, bonus, uploadam
from . import ch_api

router = Router()
AWAIT = {}  # tg_id -> mode

def _lang(tg_id):
    r = db.q("SELECT lang FROM users WHERE tg_id=?", (tg_id,), fetch=True)
    return (r[0][0] if r and r[0][0] in i18n.LANGS else "en")  # پیشفرض: انگلیسی

def _kb(lang):
    L = lambda k: i18n.t(lang, k)
    rows = [[InlineKeyboardButton(text=L("menu_search"), callback_data="m:search"),
             InlineKeyboardButton(text=L("menu_code"), callback_data="m:code")],
            [InlineKeyboardButton(text=L("menu_clip"), callback_data="m:clip"),
             InlineKeyboardButton(text=L("menu_profile"), callback_data="m:profile")],
            [InlineKeyboardButton(text=L("menu_chat"), callback_data="m:chat"),
             InlineKeyboardButton(text=L("menu_watch"), callback_data="m:watch")],
            [InlineKeyboardButton(text=L("menu_report"), callback_data="m:report"),
             InlineKeyboardButton(text=L("menu_house"), callback_data="m:house")],
            [InlineKeyboardButton(text=L("menu_talk"), callback_data="m:talk"),
             InlineKeyboardButton(text=L("menu_replays"), callback_data="m:replays")],
            [InlineKeyboardButton(text=L("menu_speaker") + " 🆕", callback_data="m:speaker"),
             InlineKeyboardButton(text=L("menu_live_now"), callback_data="b:live")],
            [InlineKeyboardButton(text=L("menu_audience"), callback_data="b:audience"),
             InlineKeyboardButton(text=L("menu_m3u8"), callback_data="b:m3u8")],
            [InlineKeyboardButton(text=L("menu_badges"), callback_data="b:badges"),
             InlineKeyboardButton(text=L("menu_discover"), callback_data="b:discover")],
            [InlineKeyboardButton(text=L("menu_talkcsv"), callback_data="b:talkcsv"),
             InlineKeyboardButton(text=L("menu_modlog"), callback_data="b:modlog")],
            [InlineKeyboardButton(text=L("menu_transcript"), callback_data="soon"),
             InlineKeyboardButton(text=L("menu_summary"), callback_data="soon")],
            [InlineKeyboardButton(text=L("menu_translate"), callback_data="soon"),
             InlineKeyboardButton(text=L("menu_stream"), callback_data="soon")],
            [InlineKeyboardButton(text=L("menu_v2t"), callback_data="soon"),
             InlineKeyboardButton(text=L("menu_admin"), callback_data="soon")],
            [InlineKeyboardButton(text=L("menu_schedule"), callback_data="soon"),
             InlineKeyboardButton(text=L("menu_help"), callback_data="m:help")]]
    return InlineKeyboardMarkup(inline_keyboard=rows)

def _back(lang):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text=i18n.t(lang, "back"), callback_data="m:main")]])

@router.message(Command("start"))
async def start(m: Message):
    db.q("INSERT OR IGNORE INTO users(tg_id) VALUES(?)", (m.from_user.id,))
    lang = db.q("SELECT lang FROM users WHERE tg_id=?", (m.from_user.id,), fetch=True)
    lang = lang[0][0] if lang and lang[0][0] in i18n.LANGS else None
    if not lang:
        # اول اجرا: انتخاب زبان — اگر نزند، همهچیز انگلیسی است
        await m.answer(i18n.t("en", "choose_lang"), reply_markup=i18n.lang_kb())
        return
    await m.answer(i18n.t(lang, "welcome"), parse_mode="Markdown", reply_markup=_kb(lang))

@router.callback_query(F.data.startswith("lang:"))
async def set_lang(c: CallbackQuery):
    lang = c.data.split(":", 1)[1]
    if lang in i18n.LANGS:
        db.q("UPDATE users SET lang=? WHERE tg_id=?", (lang, c.from_user.id))
        await c.message.answer(i18n.t(lang, "lang_saved") + "\n\n" + i18n.t(lang, "welcome"),
                               parse_mode="Markdown", reply_markup=_kb(lang))
    await c.answer()

@router.callback_query(F.data == "m:main")
async def main(c: CallbackQuery):
    lang = _lang(c.from_user.id) or "en"
    await c.message.edit_reply_markup(reply_markup=_kb(lang))
    await c.answer()

def _set(mode, c):
    AWAIT[c.from_user.id] = mode

def _room_code(txt):
    """کد اتاق از لینک clubhouse.com/room/XXX یا /i/<slug>/XXX یا ?channel=XXX یا خود کد."""
    m = re.search(r"clubhouse\.com/(?:room|i)/[^/]*?/([A-Za-z0-9]{5,32})", txt or "")
    if m: return m.group(1)
    m = re.search(r"clubhouse\.com/room/([A-Za-z0-9]{5,32})", txt or "")
    if m: return m.group(1)
    m = re.search(r"[?&]channel=([A-Za-z0-9]{5,32})", txt or "")
    if m: return m.group(1)
    if re.fullmatch(r"[A-Za-z0-9]{5,32}", (txt or "").strip()): return txt.strip()
    return None

def _resolve_live_from_slug(txt):
    """لینکهای i/<slug>/<code> کد دعوتی دارند نه کد اصلی؛ با اسلاگ فارسی جستجو و کد لایو واقعی."""
    import urllib.parse as up
    m = re.search(r"clubhouse\.com/i/([^/?]+)", txt or "")
    if not m: return None
    slug = up.unquote(m.group(1))
    slug = slug.replace("-", " ").replace("_", " ").strip()
    words = [w for w in slug.split() if len(w) > 2]
    for q in [slug, " ".join(words[:4]), " ".join(words[:2])] if words else [slug]:
        if not q: continue
        d = ch_api.call("search", {"query": q, "limit_to_object_types": ["LiveChannel"], "page_size": 5})
        for it in (d.get("items") or []):
            ch = it.get("channel") or it.get("channel_obj") or {}
            code = str(ch.get("channel") or "")
            if code and re.fullmatch(r"[A-Za-z0-9]{5,32}", code):
                jc = ch_api.call("join_channel", {"channel": code, "attribute": "listener"})
                if jc.get("channel"):
                    return code
    return None

def _resolve_channel_from_html(link):
    """لینک i/<slug>/<code> کد دعوتی است؛ کد واقعی داخل HTML صفحه است (کانال واقعی با regex)."""
    import urllib.request, urllib.parse, gzip as _gz
    try:
        p = urllib.parse.urlsplit(link)
        link2 = urllib.parse.urlunsplit((p.scheme, p.netloc, urllib.parse.quote(p.path, safe="/"), p.query, ""))
        req = urllib.request.Request(link2, headers={"User-Agent": "Mozilla/5.0 (Android; Mobile)"})
        r = urllib.request.urlopen(req, timeout=20)
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip": raw = _gz.decompress(raw)
        html = raw.decode("utf-8", "ignore")
        m = re.search(r'channel["\']?\s*[:=]\s*["\']([A-Za-z0-9]{5,32})["\']', html)
        if not m:
            m = re.search(r"/room/([A-Za-z0-9]{5,32})", html)
        return m.group(1) if m else None
    except Exception:
        return None

def _club_id(txt):
    """شناسهٔ هاوس از لینک clubhouse.com/club/<slug> یا /house/<slug> یا نام — با جستجوی SocialClub."""
    t = txt or ""
    m = re.search(r"clubhouse\.com/(?:club|house)/([^?&]+)", t)
    if m:
        import urllib.parse as up
        slug = up.unquote(m.group(1))
        words = re.split(r"[\-_\s]+", slug)
        cands = [slug.replace("-", " ").replace("_", " ").strip(),
                 " ".join(w for w in words if w.strip()),
                 words[0] if words else slug]
        for q in [c for c in cands if c]:
            d = replays.ch_api.call("search", {"query": q, "limit_to_object_types": ["SocialClub"], "page_size": 5})
            for it in (d.get("items") or []):
                sc = it.get("social_club") or {}
                cid = str(sc.get("social_club_id") or sc.get("club_id") or it.get("social_club_id") or "")
                if cid.isdigit(): return cid
        return None
    return txt.strip() if (txt or "").strip().isdigit() else None

def _user_handle(txt):
    """@username یا لینک پروفایل clubhouse.com/@user → username."""
    t = (txt or "").strip()
    m = re.search(r"clubhouse\.com/@([A-Za-z0-9_.]{2,40})", t)
    if m: return m.group(1)
    if re.fullmatch(r"@[A-Za-z0-9_.]{2,40}", t): return t[1:]
    return None

def _house_card(txt):
    """کارت هاوس: نام + تعداد اعضا (get_social_club) — از جستجوی SocialClub."""
    cid = _club_id(txt)
    if not cid: return None
    sc = ch_api.call("get_social_club", {"social_club_id": int(cid)}, retries=1)
    o = (sc.get("social_club") or {})
    name = (o.get("name") or "?")
    mem = o.get("num_members")
    desc = ((o.get("description") or "") or (o.get("rules") or ""))[:120]
    line = f"🏛 {name}\n👥 اعضا: {mem}" if mem is not None else f"🏛 {name}"
    if desc: line += f"\n📝 {desc}"
    return line, cid

def _house_replay_list(club, page=1):
    d = replays.club_replays(club, page=page, page_size=10)
    return d.get("replays") or [], bool(d.get("next_cursor"))

def _house_replay_kb(lang, items, club, page, has_next):
    rows = []
    for r in items[:10]:
        ch = (r.get("channel_obj") or r.get("channel") or r)
        if not isinstance(ch, dict): continue
        code = str(ch.get("channel") or "")
        topic = (ch.get("topic") or "—")[:38]
        dur = r.get("duration_ms") or ch.get("duration_ms") or 0
        mins = int((dur or 0) / 60000)
        if code and re.fullmatch(r"[A-Za-z0-9]{5,32}", code):
            rows.append([InlineKeyboardButton(text=f"🎙 {topic} ({mins}m)"[:64], callback_data=f"dl:{code}")])
    nav = []
    if page > 1:
        nav.append(InlineKeyboardButton(text="«", callback_data=f"hr:{club}:{page-1}"))
    if has_next:
        nav.append(InlineKeyboardButton(text=i18n.t(lang, "more_btn"), callback_data=f"hr:{club}:{page+1}"))
    if nav: rows.append(nav)
    rows.append([InlineKeyboardButton(text=i18n.t(lang, "back"), callback_data="m:main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

async def handle_room_link(m, lang, code, raw=None):
    """لینک اتاق: ریپلی → فایل؛ لایو/بدون ریپلی → دیدهبانی خودکار تا انتشار."""
    import logging as _lg; _lg.getLogger(__name__).info("room-link code=%s raw=%s", code, (raw or "")[:60])
    jr = replays.join_replay(code)
    url = jr.get("audio_m3u8_url")
    if url:
        sc = jr.get("source_channel") or {}
        await m.answer(f"🎙 {sc.get('topic') or code}")
        return await _start_download(m, lang, code)
    # تشخیص لایو فقط با شاهد مثبت: join_channel جواب داد → اتاق لایو است
    jc = ch_api.call("join_channel", {"channel": code, "attribute": "listener"})
    is_live = bool(jc.get("channel"))
    # نکته: is_private برای لانژها هم true است ولی join موفق یعنی دسترسی مجاز — فقط رد شدنِ join محرمانه است
    if not is_live and url is None:
        # کد لینک ممکن است کد دعوتی باشد — resolver HTML (قطعی)، بعد جستجوی اسلاگ
        resolved = _resolve_channel_from_html(raw) if raw else None
        if not resolved:
            resolved = _resolve_live_from_slug(raw) if raw else None
        if resolved and resolved != code:
            _lg.getLogger(__name__).info("resolved %s -> %s", code, resolved)
            code = resolved
            jr = replays.join_replay(code)
            url = jr.get("audio_m3u8_url")
            if url:
                sc = jr.get("source_channel") or {}
                await m.answer(f"🎙 {sc.get('topic') or code}")
                return await _start_download(m, lang, code)
            jc = ch_api.call("join_channel", {"channel": code, "attribute": "listener"})
            is_live = bool(jc.get("channel"))
        if resolved:
            code = resolved
            jc = ch_api.call("join_channel", {"channel": code, "attribute": "listener"})
            is_live = bool(jc.get("channel"))
    db.q("INSERT OR IGNORE INTO watches(tg_id,kind,target) VALUES(?,?,?)", (m.from_user.id, "channel", code))
    if is_live:
        chd = (jc.get("channel") or {})
        return await m.answer(
            "🔴 این اتاق الان لایو است:\n🎙 " + ((chd.get("topic") or "")[:70] or code) +
            f"\n🗣 گویندهها: {len(chd.get('speaker_ids') or [])} | 👂 شنوندهها: {len(chd.get('audience_ids') or [])}" +
            "\n⏳ دیدهبانی روشن شد — به محض انتشار ریپلی، فایل میآید.",
            reply_markup=_back(lang))
    # تشخیص صادقانهٔ اتاق تمامشده (الگوی مستند: 400) در برابر شلوغی سرور
    g = ch_api.call("get_channel", {"channel": code}, retries=1)
    if g.get("_code") == 400 and not g.get("_throttle") and not g.get("rate_limited"):
        return await m.answer("⛔ این اتاق دیگر لایو نیست (تمام شده) و ریپلی از آن ذخیره نشده بود.\n"
                              "لینک اتاق لایو دیگری بفرست تا دیدهبانی برایش بگذارم.", reply_markup=_back(lang))
    return await m.answer(i18n.t(lang, "replay_wait").format(code=code), reply_markup=_back(lang))

@router.callback_query(F.data == "m:search")
async def search_cb(c: CallbackQuery):
    lang = _lang(c.from_user.id) or "en"
    await c.message.answer(i18n.t(lang, "ex_search"))
    await c.message.answer(i18n.t(lang, "ask_search"))
    _set("search", c); await c.answer()

@router.callback_query(F.data == "m:code")
async def code_cb(c: CallbackQuery):
    lang = _lang(c.from_user.id) or "en"
    await c.message.answer(i18n.t(lang, "ex_code"))
    await c.message.answer(i18n.t(lang, "ask_code"))
    _set("code", c); await c.answer()

@router.callback_query(F.data == "m:clip")
async def clip_cb(c: CallbackQuery):
    lang = _lang(c.from_user.id) or "en"
    await c.message.answer(i18n.t(lang, "ex_clip"))
    await c.message.answer(i18n.t(lang, "ask_clip"))
    _set("clip", c); await c.answer()

@router.callback_query(F.data == "m:profile")
async def profile_cb(c: CallbackQuery):
    lang = _lang(c.from_user.id) or "en"
    await c.message.answer(reports.my_profile_card(c.from_user.id, None, lang), reply_markup=_back(lang))
    await c.message.answer(i18n.t(lang, "ex_profile"))
    await c.message.answer(i18n.t(lang, "ask_profile"))
    _set("profile", c); await c.answer()

@router.callback_query(F.data == "m:chat")
async def chat_cb(c: CallbackQuery):
    lang = _lang(c.from_user.id) or "en"
    await c.message.answer(i18n.t(lang, "ex_chat"))
    await c.message.answer(i18n.t(lang, "ask_chat"))
    _set("chat", c); await c.answer()

@router.callback_query(F.data == "m:watch")
async def watch_cb(c: CallbackQuery):
    lang = _lang(c.from_user.id) or "en"
    await c.message.answer(i18n.t(lang, "ex_watch"))
    await c.message.answer(i18n.t(lang, "ask_watch"))
    _set("watch", c); await c.answer()

@router.callback_query(F.data == "m:report")
async def report_cb(c: CallbackQuery):
    lang = _lang(c.from_user.id) or "en"
    await c.message.answer(i18n.t(lang, "ex_report"))
    await c.message.answer(i18n.t(lang, "ask_report"))
    _set("report", c); await c.answer()

@router.callback_query(F.data == "m:house")
async def house_cb(c: CallbackQuery):
    lang = _lang(c.from_user.id) or "en"
    await c.message.answer(i18n.t(lang, "ex_house"))
    await c.message.answer(i18n.t(lang, "ask_house"))
    _set("house", c); await c.answer()

@router.callback_query(F.data == "m:speaker")
async def spk_cb(c: CallbackQuery):
    lang = _lang(c.from_user.id) or "en"
    await c.message.answer(i18n.t(lang, "ex_talk"))
    await c.message.answer(i18n.t(lang, "ask_talk"))
    _set("speaker", c); await c.answer()

@router.callback_query(F.data == "m:replays")
async def replays_cb(c: CallbackQuery):
    lang = _lang(c.from_user.id) or "en"
    await c.message.answer(i18n.t(lang, "ex_replays"))
    await c.message.answer(i18n.t(lang, "ask_replays"))
    _set("replays", c); await c.answer()

@router.callback_query(F.data.startswith("hr:"))
async def hr_page(c: CallbackQuery):
    """صفحهٔ بعدی فهرست ریپلیهای هاوس."""
    lang = _lang(c.from_user.id) or "en"
    try:
        club, page = c.data.split(":")[1], int(c.data.split(":")[2])
    except (IndexError, ValueError):
        return await c.answer()
    items, has_next = _house_replay_list(club, page)
    kb = _house_replay_kb(lang, items, club, page, has_next)
    try:
        await c.message.edit_reply_markup(reply_markup=kb)
    except Exception:
        pass
    await c.answer()

def _wallets_text(lang):
    lines = []
    for name, addr in config.WALLETS.items():
        if addr:
            lines.append(f"• {name}: `{addr}`")
    return "\n".join(lines) or config.CRYPTO_WALLET

@router.callback_query(F.data.startswith("b:"))
async def bonus_cb(c: CallbackQuery):
    """۸ قابلیت بونوس فقط-خواندنی — متن فارسی پیشفرض با fallback انگلیسی."""
    lang = _lang(c.from_user.id) or "en"
    which = c.data.split(":", 1)[1]
    ask = {"live": i18n.t(lang, "ask_bonus_live"), "audience": i18n.t(lang, "ask_bonus_room"),
           "m3u8": i18n.t(lang, "ask_bonus_room"), "badges": i18n.t(lang, "ask_bonus_user"),
           "discover": i18n.t(lang, "ask_bonus_topic"), "talkcsv": i18n.t(lang, "ask_talk"),
           "modlog": i18n.t(lang, "ask_bonus_room")}
    await c.message.answer(ask.get(which, i18n.t(lang, "soon")))
    _set("bonus:" + which, c); await c.answer()

@router.callback_query(F.data == "soon")
async def soon_cb(c: CallbackQuery):
    lang = _lang(c.from_user.id) or "en"
    await c.message.answer(i18n.t(lang, "soon"))
    await c.answer()

@router.callback_query(F.data == "m:talk")
async def talk_cb(c: CallbackQuery):
    lang = _lang(c.from_user.id) or "en"
    await c.message.answer(i18n.t(lang, "ex_talk"))
    await c.message.answer(i18n.t(lang, "ask_talk"))
    _set("talk", c); await c.answer()

@router.callback_query(F.data == "m:help")
async def help_cb(c: CallbackQuery):
    lang = _lang(c.from_user.id) or "en"
    q = {"fa": "✅ همهٔ امکانات این نسخه رایگان است.\n\n🚧 بهزودی: زیرنویس چندزبانه، خلاصهٔ هوشمند، ترجمه",
         "en": "✅ All features are free in this build.\n\n🚧 Soon: subtitles, AI summaries, translation",
         "ar": "✅ كل الميزات مجانية.", "ru": "✅ Все функции бесплатны.",
         "hi": "✅ सभी सुविधाएँ मुफ़्त हैं।", "zh": "✅ 全部功能免费。"}
    await c.message.answer(i18n.t(lang, "welcome") + "\n\n" + q[lang],
                           parse_mode="Markdown", reply_markup=_back(lang))
    await c.answer()

def _search_kb(lang, items):
    rows = []
    for it in items[:8]:
        ch = (it.get("channel_obj") or it)
        code = str(ch.get("channel") or "")
        topic = (ch.get("topic") or "—")[:40]
        # تلگرام: callback_data فقط تا ۶۴ بایت و باید امن باشد — فقط کدهای استاندارد
        if code and re.fullmatch(r"[A-Za-z0-9]{5,32}", code):
            rows.append([InlineKeyboardButton(text=f"🎙 {topic}"[:64], callback_data=f"dl:{code}")])
    rows.append([InlineKeyboardButton(text=i18n.t(lang, "back"), callback_data="m:main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

async def _start_download(m, lang, channel):
    if not re.fullmatch(r"[A-Za-z0-9]{5,32}", channel or ""):
        return await m.answer(i18n.t(lang, "invalid_code"))
    # 🚦 gate سهمیه — رایگان: FREE_DAILY_DOWNLOADS در روز؛ پرمیوم: نامحدود
    tg = m.from_user.id
    if not db.can_download(tg):
        pl = db.plan_name(tg) or ("Free", "-")
        return await m.answer(
            (f"⛔ سهمیهٔ امروز ({config.FREE_DAILY_DOWNLOADS} دانلود) تمام شد.\n"
             f"پلن فعلی: {pl[0]} — برای نامحدود: /plan")
            if lang == "fa" else
            f"⛔ Daily quota ({config.FREE_DAILY_DOWNLOADS} downloads) reached.\n"
            f"Plan: {pl[0]} — for unlimited: /plan",
            reply_markup=_back(lang))
    did = db.q("INSERT INTO downloads(tg_id,channel) VALUES(?,?)", (tg, channel))
    db.quota_bump(tg)
    db.add_job("download", json.dumps({"channel": channel, "tg": tg, "did": did}))
    await m.answer(i18n.t(lang, "queued"))

@router.message(F.text)
async def on_text(m: Message):
    lang = _lang(m.from_user.id) or "en"
    txt = (m.text or "").strip()
    # 👤 لینک پروفایل یا @username در هر حالتی → کارت پروفایل
    uh = _user_handle(txt)
    if uh and not _room_code(txt):
        try:
            return await m.answer(features.profile(uh), parse_mode="Markdown", reply_markup=_back(lang))
        except Exception:
            return await m.answer(i18n.t(lang, "notfound"))
    # 🔗 لینک clubhouse همیشه نیت صریح است — حتی اگر در یک حالت انتظار باشیم
    if "clubhouse.com/" in txt:
        uh0 = _user_handle(txt)
        if uh0 and not _room_code(txt):
            try:
                return await m.answer(features.profile(uh0), parse_mode="Markdown", reply_markup=_back(lang))
            except Exception:
                return await m.answer(i18n.t(lang, "notfound"))
        code = _room_code(txt)
        if code:
            return await handle_room_link(m, lang, code, txt)
        # لینک هاوس بدون کد اتاق → کارت هاوس + ریپلیها (بدون نیاز به انتخاب منو)
        if "clubhouse.com/club/" in txt or "clubhouse.com/house/" in txt:
            hc = _house_card(txt)
            if hc:
                line, club = hc
                items, has_next = _house_replay_list(club, 1)
                if items:
                    await m.answer(line)
                    return await m.answer(i18n.t(lang, "list_head") + f" {club}",
                                          reply_markup=_house_replay_kb(lang, items, club, 1, has_next))
                return await m.answer(line + "\n(ریپلی ذخیرهشدهای برای این هاوس نداریم)", reply_markup=_back(lang))
    # ⚡ اولویت: حالت درانتظار (AWAIT) بر سایر ورودیها — باگ ربودن ورودی
    mode = AWAIT.pop(m.from_user.id, None)
    if not mode:
        # 🔗 بدون حالت: لینک اتاق/دعوتنامه → استخراج کد و مسیر ریپلی خودکار
        code = _room_code(txt)
        if code:
            return await handle_room_link(m, lang, code, txt)
        return await m.answer(i18n.t(lang, "welcome"), parse_mode="Markdown", reply_markup=_kb(lang))
    if mode == "search":
        # جستجوی لایو با بخشی از تیتر: کل عبارت، سپس بدون فاصلهها (رفتار fuzzy سرور)
        items = replays.search(txt) or replays.search(txt.replace(" ", ""))
        if not items: return await m.answer(i18n.t(lang, "notfound"))
        await m.answer(i18n.t(lang, "results"), reply_markup=_search_kb(lang, items))
    elif mode == "code":
        code = _room_code(txt)
        if not code: return await m.answer(i18n.t(lang, "invalid_code"))
        return await handle_room_link(m, lang, code, txt)
    elif mode == "clip":
        parts = txt.split()
        if len(parts) < 3 or not re.fullmatch(r"[A-Za-z0-9]{5,32}", parts[0]):
            return await m.answer(i18n.t(lang, "invalid_code"))
        if not db.can_download(m.from_user.id):
            return await m.answer("⛔ سهمیهٔ روزانه تمام شد — ارتقا: /plan" if lang == "fa" else "⛔ Daily quota reached — upgrade: /plan")
        did = db.q("INSERT INTO downloads(tg_id,channel) VALUES(?,?)", (m.from_user.id, parts[0]))
        db.quota_bump(m.from_user.id)
        db.add_job("clip", json.dumps({"channel": parts[0], "offset": int(parts[1] or 0),
                                       "dur": int(parts[2] or 30), "tg": m.from_user.id, "did": did}))
        await m.answer(i18n.t(lang, "queued"))
    elif mode == "profile":
        uh = _user_handle(txt) or txt.lstrip("@")
        try:
            await m.answer(reports.account_analysis(uh, lang) or i18n.t(lang, "notfound"),
                           parse_mode="Markdown", reply_markup=_back(lang))
        except Exception:
            await m.answer(i18n.t(lang, "notfound"))
    elif mode == "chat":
        parts = txt.split(maxsplit=1)
        await m.answer(features.chat_stats(parts[0], parts[1] if len(parts) > 1 else None))
    elif mode == "speaker":
        code = _room_code(txt)
        if not code: return await m.answer(i18n.t(lang, "invalid_code"))
        if not db.can_download(m.from_user.id):
            return await m.answer("⛔ سهمیهٔ روزانه تمام شد — ارتقا: /plan" if lang == "fa" else "⛔ Daily quota reached — upgrade: /plan")
        did = db.q("INSERT INTO downloads(tg_id,channel) VALUES(?,?)", (m.from_user.id, code))
        db.quota_bump(m.from_user.id)
        db.add_job("speaker", json.dumps({"channel": code, "tg": m.from_user.id, "did": did}))
        await m.answer(i18n.t(lang, "queued"))
    elif mode == "talk":
        code = _room_code(txt)
        if not code: return await m.answer(i18n.t(lang, "invalid_code"))
        await m.answer(features.talk_time(code, lang), reply_markup=_back(lang))
    elif mode == "report":
        rep = reports.user_report(txt, lang)
        await m.answer(rep or i18n.t(lang, "notfound"), reply_markup=_back(lang))
    elif mode == "replays":
        club = _club_id(txt)
        if not club: return await m.answer(i18n.t(lang, "notfound"))
        items, has_next = _house_replay_list(club, 1)
        if not items: return await m.answer(i18n.t(lang, "notfound"))
        await m.answer(i18n.t(lang, "list_head") + f" {club}", reply_markup=_house_replay_kb(lang, items, club, 1, has_next))
    elif mode == "house":
        club = _club_id(txt)
        if not club: return await m.answer(i18n.t(lang, "notfound"))
        await m.answer(reports.house_deep_report(club, lang), reply_markup=_back(lang))
    elif mode and mode.startswith("bonus:"):
        rep = bonus.run(mode.split(":", 1)[1], txt, lang)
        await m.answer(rep.split("\nTALKCSV:")[0], reply_markup=_back(lang))
        # تحویل واقعی فایل CSV زمان صحت گویندهها (تا پیش از این فقط ساخته میشد و هرگز ارسال نمیشد)
        if "\nTALKCSV:" in rep:
            from pathlib import Path as _P
            try:
                fp = _P(rep.split("\nTALKCSV:", 1)[1].strip())
                with open(fp, "rb") as fh:
                    await m.answer_document(fh, caption=f"📊 talk-time {fp.stem.replace('talk_', '')}")
            except Exception as _e:
                await m.answer(f"⚠ ارسال فایل شکست خورد: {_e}")
    elif mode == "watch":
        if txt.isdigit() and len(txt) > 10:
            db.q("INSERT OR IGNORE INTO watches(tg_id,kind,target) VALUES(?,?,?)", (m.from_user.id, "club", txt))
            await m.answer(i18n.t(lang, "watched_club"))
        else:
            db.q("INSERT OR IGNORE INTO watches(tg_id,kind,target) VALUES(?,?,?)", (m.from_user.id, "user", txt))
            await m.answer(i18n.t(lang, "watched_user"))

@router.callback_query(F.data.startswith("dl:"))
async def dl_cb(c: CallbackQuery):
    lang = _lang(c.from_user.id) or "en"
    await _start_download(c.message, lang, c.data.split(":", 1)[1])
    await c.answer()

def send_job_result(bot, jid, kind, payload, status, result):
    """تحویل فایل/کلیپ پس از worker — به زبان کاربر."""
    try:
        p = json.loads(payload); tg = p["tg"]
        lang = _lang(tg) or "en"
        if status == "failed":
            bot.send_message(tg, f"{i18n.t(lang,'failed')} {json.loads(result).get('error','')}")
            return
        if "speaker_files" in (r := json.loads(result)):
            cap = i18n.t(lang, "caption")
            for sf in r["speaker_files"][:10]:
                with open(sf["file"], "rb") as fh:
                    bot.send_audio(tg, fh, title=f"🎤 {sf['name']}"[:60], caption=cap)
            if r.get("tmp"):
                import shutil as _sh; _sh.rmtree(r["tmp"], ignore_errors=True)  # پاکسازی فایلهای موقت گوینده
            return
        f = Path(r["file"])
        if f.stat().st_size > config.TELEGRAM_MAX_MB * 1024 * 1024:
            import os as _os
            _os.environ.setdefault("UPLOAD_AM_TOKEN", config.UPLOAD_AM_TOKEN)
            url, err = uploadam.upload(str(f))
            if url:
                bot.send_message(tg, f"📦 فایل بزرگ بود ({f.stat().st_size // 1048576}MB) — لینک دانلود:\n{url}")
            else:
                bot.send_message(tg, i18n.t(lang, "big_file") + f"\n({err})")
            try: f.unlink(missing_ok=True)
            except Exception: pass
            return
        with open(f, "rb") as fh:
            cap = i18n.t(lang, "caption")
            if kind == "clip":
                bot.send_audio(tg, fh, title=i18n.t(lang, "clip_done")[:60], caption=cap)
            else:
                bot.send_audio(tg, fh, title=r.get("topic", "room")[:60], caption=cap)
        db.q("UPDATE downloads SET status='done', file=?, size=?, done=datetime('now') WHERE id=?",
             (str(f), f.stat().st_size, p.get("did")))
        replays.cleanup(f)
    except Exception:
        # بلع بیصدا ممنوع — کاربر باید بداند چیزی نیامده و لاگ هم داشته باشیم
        import logging
        logging.getLogger(__name__).exception("job %s delivery failed", jid)
        try:
            bot.send_message(p["tg"], "⚠ تحویل فایل به مشکل خورد — دوباره تلاش کن یا به ادمین خبر بده.")
        except Exception:
            pass

@router.message(Command("stats"))
async def stats(m: Message):
    if m.from_user.id != config.ADMIN_CHAT_ID: return
    rows = db.q("SELECT status, COUNT(*) FROM downloads GROUP BY status", fetch=True)
    jobs = db.q("SELECT status, COUNT(*) FROM queue GROUP BY status", fetch=True)
    await m.answer("📊 " + ", ".join(f"{s}={n}" for s, n in rows) + "\n⚙️ " +
                   ", ".join(f"{s}={n}" for s, n in jobs))

@router.message(Command("plan"))
async def plan_cmd(m: Message):
    """کاربر: وضعیت پلن و سهمیه + پلنهای موجود."""
    tg = m.from_user.id
    pl = db.plan_name(tg) or ("Free", "-")
    if db.is_premium(tg):
        cur = (f"⭐ پلن فعلی: {pl[0]} (تا {pl[1]}) — دانلود نامحدود"
               if pl[0] != "Free" else f"پلن فعلی: Free (تا {pl[1]})")
    else:
        cur = f"پلن فعلی: Free — باقیماندهٔ امروز: {db.quota_left(tg, config.FREE_DAILY_DOWNLOADS)}/{config.FREE_DAILY_DOWNLOADS} دانلود"
    txt = (cur + "\n\n💳 پلنها:\n"
           "• Free — ۳ دانلود در روز\n"
           "• Premium — ۲۵۰,۰۰۰ تومان/ماه: دانلود نامحدود، کلیپ ۹۰ث، ترنسکریپت\n"
           "• B2B (مدیر هاوس) — ۹۰۰,۰۰۰ تومان/ماه: همهٔ پرمیوم + گزارش هفتگی\n\n"
           "برای ارتقا با ادمین صحیح کن یا پرداخت را انجام بده و رسید را بفرست.")
    await m.answer(txt)

@router.message(Command("grant"))
async def grant_cmd(m: Message):
    """ادمین: /grant <tg_id> <Premium|B2B> [روز] — اعطای پلن."""
    if m.from_user.id != config.ADMIN_CHAT_ID: return
    parts = (m.text or "").split()
    if len(parts) < 3 or not parts[1].lstrip("-").isdigit():
        return await m.answer("فرمت: /grant <tg_id> <Premium|B2B> [روز=۳۰]")
    tg, plan = int(parts[1]), parts[2]
    if plan not in ("Free", "Premium", "B2B"):
        return await m.answer("پلن باید Free/Premium/B2B باشد.")
    days = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 30
    exp = db.grant_sub(tg, plan, days)
    await m.answer(f"✅ پلن {plan} تا {exp} برای کاربر {tg} فعال شد.")

@router.message(Command("takedown"))
async def takedown(m: Message):
    if m.from_user.id != config.ADMIN_CHAT_ID: return
    parts = (m.text or "").split()
    if len(parts) < 2: return await m.answer("استفاده: /takedown <channel>")
    db.q("UPDATE downloads SET status='taken-down' WHERE channel=?", (parts[1],))
    await m.answer(f"✅ {parts[1]}")

