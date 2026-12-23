"""هندلرهای تلگرام — چندزبانه (fa/en/ar/ru/hi/zh). اول اجرا: انتخاب زبان."""
import json, re
from pathlib import Path
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command
from . import db, replays, config, worker, features, i18n, reports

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
             InlineKeyboardButton(text=L("menu_premium"), callback_data="m:premium")],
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
    """کد اتاق از لینک clubhouse.com/room/XXX یا ?channel=XXX یا خود کد."""
    m = re.search(r"clubhouse\.com/room/([A-Za-z0-9]{5,32})", txt or "")
    if m: return m.group(1)
    m = re.search(r"[?&]channel=([A-Za-z0-9]{5,32})", txt or "")
    if m: return m.group(1)
    if re.fullmatch(r"[A-Za-z0-9]{5,32}", (txt or "").strip()): return txt.strip()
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

def _house_replay_list(club, page=1):
    d = replays.club_replays(club, page=page, page_size=10)
    return d.get("replays") or [], bool(d.get("next_cursor"))

def _house_replay_kb(lang, items, club, page, has_next):
    rows = []
    for r in items[:10]:
        ch = (r.get("channel_obj") or r)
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
    jr = replays.join_replay(code)
    url = jr.get("audio_m3u8_url")
    if url:
        sc = jr.get("source_channel") or {}
        await m.answer(f"🎙 {sc.get('topic') or code}")
        return await _start_download(m, lang, code)
    err = str(jr.get("error_message") or "")
    if "ended" in err.lower() or "replay" in err.lower():
        db.q("INSERT OR IGNORE INTO watches(tg_id,kind,target) VALUES(?,?,?)", (m.from_user.id, "channel", code))
        return await m.answer(i18n.t(lang, "replay_wait").format(code=code), reply_markup=_back(lang))
    db.q("INSERT OR IGNORE INTO watches(tg_id,kind,target) VALUES(?,?,?)", (m.from_user.id, "channel", code))
    return await m.answer(i18n.t(lang, "live_wait").format(code=code), reply_markup=_back(lang))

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

@router.callback_query(F.data == "m:premium")
async def premium_cb(c: CallbackQuery):
    lang = _lang(c.from_user.id) or "en"
    pl = db.plan_name(c.from_user.id)
    txt = i18n.t(lang, "price_list")
    if pl:
        txt += "\n\n" + i18n.t(lang, "premium_ok").format(exp=pl[1])
    await c.message.answer(txt)
    await c.message.answer(i18n.t(lang, "pay_addr").format(addr=_wallets_text(lang)), parse_mode="Markdown")
    _set("txid", c); await c.answer()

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
    left = db.quota_left(c.from_user.id, config.FREE_DAILY_DOWNLOADS)
    q = {"fa": f"🎁 سهمیهٔ امروز: {left} دانلود\n\n🚧 بهزودی: زیرنویس چندزبانه، خلاصهٔ هوشمند، ترجمه، صدای جداگانهٔ گویندهها",
         "en": f"🎁 Today's quota: {left} downloads\n\n🚧 Soon: multilingual subtitles, AI summaries, translation, per-speaker audio",
         "ar": f"🎁 حصتك اليوم: {left}", "ru": f"🎁 Лимит на сегодня: {left}",
         "hi": f"🎁 आज का कोटा: {left}", "zh": f"🎁 今日额度：{left}"}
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
    if not db.is_premium(m.from_user.id) and db.quota_left(m.from_user.id, config.FREE_DAILY_DOWNLOADS) <= 0:
        return await m.answer(i18n.t(lang, "quota_out"))
    did = db.q("INSERT INTO downloads(tg_id,channel) VALUES(?,?)", (m.from_user.id, channel))
    db.add_job("download", json.dumps({"channel": channel, "tg": m.from_user.id, "did": did}))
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
    # 🔗 لینک اتاق/دعوتنامه → استخراج کد و مسیر ریپلی خودکار
    code = _room_code(txt)
    if code:
        return await handle_room_link(m, lang, code, txt)
    mode = AWAIT.pop(m.from_user.id, None)
    if not mode:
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
        did = db.q("INSERT INTO downloads(tg_id,channel) VALUES(?,?)", (m.from_user.id, parts[0]))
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
        did = db.q("INSERT INTO downloads(tg_id,channel) VALUES(?,?)", (m.from_user.id, code))
        db.add_job("speaker", json.dumps({"channel": code, "tg": m.from_user.id, "did": did}))
        await m.answer(i18n.t(lang, "queued"))
    elif mode == "talk":
        code = _room_code(txt)
        if not code: return await m.answer(i18n.t(lang, "invalid_code"))
        await m.answer(features.talk_time(code, lang), reply_markup=_back(lang))
    elif mode == "report":
        rep = reports.user_report(txt, lang)
        await m.answer(rep or i18n.t(lang, "notfound"), reply_markup=_back(lang))
    elif mode == "txid":
        tx = txt if re.fullmatch(r"[A-Za-z0-9]{16,80}", txt) else None
        if not tx: return await m.answer(i18n.t(lang, "notfound"))
        db.q("INSERT INTO payments(tg_id,plan,txid) VALUES(?,?,?)", (m.from_user.id, "manual", tx))
        await m.answer(i18n.t(lang, "txid_sent"))
        try:
            await m.bot.send_message(config.ADMIN_CHAT_ID, f"💰 TXID from {m.from_user.id}:\n{tx}\n/approve {m.from_user.id} Pro 1")
        except Exception:
            pass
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
            return
        f = Path(r["file"])
        if f.stat().st_size > config.TELEGRAM_MAX_MB * 1024 * 1024:
            bot.send_message(tg, i18n.t(lang, "big_file")); return
        with open(f, "rb") as fh:
            cap = i18n.t(lang, "caption")
            if kind == "clip":
                bot.send_audio(tg, fh, title=i18n.t(lang, "clip_done")[:60], caption=cap)
            else:
                bot.send_audio(tg, fh, title=r.get("topic", "room")[:60], caption=cap)
        db.q("UPDATE downloads SET status='done', file=?, size=?, done=datetime('now') WHERE id=?",
             (str(f), f.stat().st_size, p.get("did")))
        if not db.is_premium(tg): db.quota_bump(tg)
        replays.cleanup(f)
    except Exception:
        pass

@router.message(Command("stats"))
async def stats(m: Message):
    if m.from_user.id != config.ADMIN_CHAT_ID: return
    rows = db.q("SELECT status, COUNT(*) FROM downloads GROUP BY status", fetch=True)
    jobs = db.q("SELECT status, COUNT(*) FROM queue GROUP BY status", fetch=True)
    await m.answer("📊 " + ", ".join(f"{s}={n}" for s, n in rows) + "\n⚙️ " +
                   ", ".join(f"{s}={n}" for s, n in jobs))

@router.message(Command("takedown"))
async def takedown(m: Message):
    if m.from_user.id != config.ADMIN_CHAT_ID: return
    parts = (m.text or "").split()
    if len(parts) < 2: return await m.answer("استفاده: /takedown <channel>")
    db.q("UPDATE downloads SET status='taken-down' WHERE channel=?", (parts[1],))
    await m.answer(f"✅ {parts[1]}")

@router.message(Command("approve"))
async def approve(m: Message):
    """ادمین: /approve <tg_id> <Plan> <months> — فعالسازی اشتراک پس از پرداخت"""
    if m.from_user.id != config.ADMIN_CHAT_ID: return
    parts = (m.text or "").split()
    if len(parts) < 3: return await m.answer("usage: /approve <tg_id> <Plan> <months>")
    tg, plan = int(parts[1]), parts[2]
    months = int(parts[3]) if len(parts) > 3 else 1
    import datetime as dt
    cur = db.q("SELECT expires FROM subs WHERE tg_id=?", (tg,), fetch=True)
    base = dt.date.fromisoformat(cur[0][0]) if cur and cur[0][0] else dt.date.today()
    exp = (base + dt.timedelta(days=30 * months)).isoformat()
    db.q("INSERT INTO subs(tg_id,plan,expires) VALUES(?,?,?) ON CONFLICT(tg_id) DO UPDATE SET plan=?, expires=?",
         (tg, plan, exp, plan, exp))
    db.q("UPDATE payments SET status='approved' WHERE tg_id=?", (tg,))
    await m.answer(f"✅ {tg} → {plan} until {exp}")
    try: await m.bot.send_message(tg, i18n.t(_lang(tg) or "en", "premium_ok").format(exp=exp))
    except Exception: pass
