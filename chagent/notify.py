"""دیدهبان: اعلان ریپلی جدید/لایو شدن — برای هر اتاق/هاوس/کاربری که کاربر دنبال کرده."""
import time, threading
from . import db, ch_api, config

def poll_loop(bot):
    while True:
        try:
            rows = db.q("SELECT DISTINCT kind,target FROM watches", fetch=True)
            for kind, target in rows:
                if kind == "club":
                    _poll_club(bot, target)
                elif kind == "user":
                    _poll_user(bot, target)
                elif kind == "channel":
                    _poll_channel(bot, target)
                time.sleep(2)  # فاصلهٔ مهربان بین پولینگها
        except Exception:
            pass
        time.sleep(config.WATCH_POLL_S)

def _poll_club(bot, club_id):
    d = ch_api.call(f"get_replays?page=1&page_size=10&social_club_id={club_id}&full=true")
    replays_list = d.get("replays") or []
    latest = (replays_list[0].get("channel") if replays_list else None)
    if not latest: return
    seen = db.q("SELECT last_seen FROM watches WHERE kind='club' AND target=?", (str(club_id),), fetch=True)
    last = seen[0][0] if seen else None
    if last and last != str(latest):
        # ریپلی جدید! به همهٔ دنبالکنندهها خبر بده + دکمهٔ دانلود آنی
        r = replays_list[0]
        topic = ((r.get("channel_obj") or {}).get("topic")) or r.get("topic") or "اتاق"
        subs = db.q("SELECT tg_id FROM watches WHERE kind='club' AND target=? AND tg_id IS NOT NULL", (str(club_id),), fetch=True)
        sent = 0
        for (tg,) in subs:
            try:
                bot.send_message(tg, f"🎬 ریپلی جدید منتشر شد!\n🎙 {topic}\nکد: {latest}",
                                 reply_markup=_dl_kb(latest))
                sent += 1
            except Exception: pass
        # last_seen فقط بعد از لااقل یک اعلان موفق جلو میرود — وگرنه ریپلی گم میشود
        if sent or not subs:
            db.q("UPDATE watches SET last_seen=? WHERE kind='club' AND target=?", (str(latest), str(club_id)))
    elif not last:
        # اولین مشاهده — فقط ثبت، بدون اعلان
        db.q("UPDATE watches SET last_seen=? WHERE kind='club' AND target=?", (str(latest), str(club_id)))

def _poll_channel(bot, channel):
    """واچ اتاق: لایو → پس از پایان و انتشار ریپلی، اعلان + دکمهٔ دانلود."""
    jc = ch_api.call("join_channel", {"channel": channel, "attribute": "listener"})
    ch = jc if jc.get("channel") else {}
    if ch:
        return  # هنوز لایو است — صبر
    jr = ch_api.call("join_replay_channel", {"channel": channel, "reason": "listen"})
    if not jr.get("audio_m3u8_url"):
        return  # ریپلی هنوز منتشر نشده
    subs = db.q("SELECT tg_id FROM watches WHERE kind='channel' AND target=?", (channel,), fetch=True)
    for (tg,) in subs:
        try: bot.send_message(tg, f"🎬 ریپلی اتاق منتشر شد!\n🎙 {(ch.get('topic') or channel)}",
                              reply_markup=_dl_kb(channel))
        except Exception: pass
    db.q("DELETE FROM watches WHERE kind='channel' AND target=?", (channel,))

def _poll_user(bot, user_id):
    # get_profile_replay_feed فقط POST جواب میدهد
    d = ch_api.call("get_profile_replay_feed", {"user_id": int(user_id) if str(user_id).isdigit() else user_id,
                                                "page": 1, "page_size": 5})
    items = d.get("replays") or d.get("items") or []
    if not items: return
    latest = str((items[0].get("channel") or (items[0].get("channel_obj") or {}).get("channel") or ""))
    if not latest: return
    seen = db.q("SELECT last_seen FROM watches WHERE kind='user' AND target=?", (str(user_id),), fetch=True)
    last = seen[0][0] if seen else None
    if last and last != latest:
        subs = db.q("SELECT tg_id FROM watches WHERE kind='user' AND target=?", (str(user_id),), fetch=True)
        for (tg,) in subs:
            try: bot.send_message(tg, f"🎙 ریپلی جدید از کاربر دنبالشده ({user_id})\nکد: {latest}",
                                  reply_markup=_dl_kb(latest))
            except Exception: pass
        db.q("UPDATE watches SET last_seen=? WHERE kind='user' AND target=?", (latest, str(user_id)))
    elif not last:
        db.q("UPDATE watches SET last_seen=? WHERE kind='user' AND target=?", (latest, str(user_id)))

def _dl_kb(channel):
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text="⬇️ دانلود صوت", callback_data=f"dl:{channel}")]])

def start(bot):
    threading.Thread(target=poll_loop, args=(bot,), daemon=True).start()
