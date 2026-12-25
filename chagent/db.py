"""SQLite: کاربران، سهمیه، صف کار، دیدهبانها (هر کاربر میتواند هر اتاق/هاوس/کاربری را دنبال کند)."""
import sqlite3, threading, time
from . import config

_lock = threading.Lock()
_db = None

def init():
    global _db
    _db = sqlite3.connect(config.DB_PATH, check_same_thread=False, timeout=30)
    _db.execute("PRAGMA busy_timeout=30000")
    _db.executescript("""
    CREATE TABLE IF NOT EXISTS users(
      tg_id INTEGER PRIMARY KEY, lang TEXT DEFAULT 'fa',
      premium INTEGER DEFAULT 0, joined TEXT DEFAULT (datetime('now')));
    CREATE TABLE IF NOT EXISTS downloads(
      id INTEGER PRIMARY KEY AUTOINCREMENT, tg_id INTEGER, channel TEXT,
      status TEXT DEFAULT 'queued', error TEXT, file TEXT, size INTEGER,
      created TEXT DEFAULT (datetime('now')), done TEXT);
    CREATE TABLE IF NOT EXISTS quota(
      day TEXT, tg_id INTEGER, n INTEGER DEFAULT 0, PRIMARY KEY(day,tg_id));
    CREATE TABLE IF NOT EXISTS watches(
      id INTEGER PRIMARY KEY AUTOINCREMENT, tg_id INTEGER,
      kind TEXT,             /* 'club' | 'user' | 'channel' */
      target TEXT,           /* social_club_id | user_id | channel */
      last_seen TEXT, UNIQUE(tg_id, kind, target));
    CREATE TABLE IF NOT EXISTS queue(
      id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, payload TEXT,
      status TEXT DEFAULT 'new', result TEXT, created TEXT DEFAULT (datetime('now')));
    CREATE TABLE IF NOT EXISTS subs(
      tg_id INTEGER PRIMARY KEY, plan TEXT, expires TEXT, created TEXT DEFAULT (datetime('now')));
    CREATE TABLE IF NOT EXISTS payments(
      id INTEGER PRIMARY KEY AUTOINCREMENT, tg_id INTEGER, plan TEXT, txid TEXT,
      status TEXT DEFAULT 'pending', created TEXT DEFAULT (datetime('now')));
    """)
    _db.commit()

def q(sql, args=(), fetch=False):
    with _lock:
        cur = _db.execute(sql, args)
        if fetch: return cur.fetchall()
        _db.commit()
        return cur.lastrowid

def quota_left(tg_id, limit):
    today = time.strftime("%Y-%m-%d")
    row = q("SELECT n FROM quota WHERE day=? AND tg_id=?", (today, tg_id), fetch=True)
    used = row[0][0] if row else 0
    return max(0, limit - used)

def quota_bump(tg_id):
    today = time.strftime("%Y-%m-%d")
    q("INSERT INTO quota(day,tg_id,n) VALUES(?,?,1) ON CONFLICT(day,tg_id) DO UPDATE SET n=n+1", (today, tg_id))

def is_premium(tg_id):
    r = q("SELECT expires FROM subs WHERE tg_id=? AND plan!='Free'", (tg_id,), fetch=True)
    if not r: return False
    import datetime as _dt
    try: return _dt.date.fromisoformat(r[0][0]) >= _dt.date.today()
    except ValueError: return False

def daily_limit(tg_id):
    """سهمیهٔ دانلود روزانه — پرمیوم نامحدود، رایگان FREE_DAILY_DOWNLOADS."""
    from . import config
    return 10**9 if is_premium(tg_id) else config.FREE_DAILY_DOWNLOADS

def can_download(tg_id):
    """True اگر سهمیهٔ امروز اجازه دهد — برای gate دانلود/کلیپ/گوینده."""
    used = q("SELECT n FROM quota WHERE day=? AND tg_id=?",
             (time.strftime("%Y-%m-%d"), tg_id), fetch=True)
    return (used[0][0] if used else 0) < daily_limit(tg_id)

def grant_sub(tg_id, plan, days=30):
    """اعطای پلن توسط ادمین — ثبت در subs با انقضا از امروز."""
    import datetime as _dt
    exp = (_dt.date.today() + _dt.timedelta(days=days)).isoformat()
    q("INSERT INTO subs(tg_id,plan,expires) VALUES(?,?,?) ON CONFLICT(tg_id) DO UPDATE SET plan=?, expires=?",
      (tg_id, plan, exp, plan, exp))
    return exp

def plan_name(tg_id):
    r = q("SELECT plan, expires FROM subs WHERE tg_id=?", (tg_id,), fetch=True)
    return (r[0] if r else None)

def add_job(kind, payload):
    return q("INSERT INTO queue(kind,payload) VALUES(?,?)", (kind, payload))

def next_job():
    # اتمیک: SELECT+UPDATE زیر یک قفل — دو worker هرگز یک job را نمیتوانند بگیرند
    with _lock:
        cur = _db.execute("SELECT id,kind,payload FROM queue WHERE status='new' ORDER BY id LIMIT 1")
        r = cur.fetchone()
        if not r: return None
        _db.execute("UPDATE queue SET status='running' WHERE id=?", (r[0],))
        _db.commit()
        return r

def finish_job(jid, result, status="done"):
    q("UPDATE queue SET status=?, result=? WHERE id=?", (status, result, jid))
