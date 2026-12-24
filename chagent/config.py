"""تنظیمات از env فقط — هیچ secret در کد/لاگ/کامیت."""
import os
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent

BOT_TOKEN = os.environ["BOT_TOKEN"]                # از /workspace/bot-secrets/bot.env
CH_TOKEN = os.environ["CH_TOKEN"]                  # اکانت تستی ۱ — از /workspace/bot-secrets/ch.env
CH_UID = os.environ["CH_UID"]
CH_DEVICE_ID = os.environ["CH_DEVICE_ID"]
ADMIN_CHAT_ID = int(os.environ.get("ADMIN_CHAT_ID", "7097323789"))

RELAY = os.environ.get("RELAY_BASE", "https://jacobradio.cv/api/")  # فقط رله — هرگز clubhouseapi.com
DEFAULT_CLUB_ID = os.environ.get("DEFAULT_CLUB_ID", "5337802944492314526")  # Radio Jacob

DB_PATH = os.environ.get("CHAGENT_DB", str(BASE / "chagent.db"))
WORKDIR = Path(os.environ.get("CHAGENT_WORK", str(BASE / "work"))); WORKDIR.mkdir(exist_ok=True)

# صف سخت: بین دو کارِ متوالی حداقل این‌قدر فاصله (داخل یک دانلود، فاصلهٔ چانکها جدا و کوتاه است)
JOB_GAP_S = int(os.environ.get("JOB_GAP_S", "60"))
# سقف پیشفرض دانلود در روز برای هر کاربر (پلن رایگان)
FREE_DAILY_DOWNLOADS = int(os.environ.get("FREE_DAILY_DOWNLOADS", "3"))
WATCH_POLL_S = int(os.environ.get("WATCH_POLL_S", "600"))  # اعلان ریپلی جدید: هر ۱۰ دقیقه

USER_AGENT = "Clubhouse/26.12.08 (build 1039613); Android 26.12.08/1039613"

CRYPTO_WALLET = os.environ.get("CRYPTO_WALLET", "SET-YOUR-USDT-TRC20-ADDRESS")

WALLETS = {
    "USDT (TRC20)": os.environ.get("CRYPTO_WALLET_USDT_TRC20", ""),
    "Bitcoin (BTC)": os.environ.get("CRYPTO_WALLET_BTC", ""),
    "BNB (BSC)": os.environ.get("CRYPTO_WALLET_BNB_BSC", ""),
    "Dogecoin": os.environ.get("CRYPTO_WALLET_DOGE", ""),
    "Toncoin (TON)": os.environ.get("CRYPTO_WALLET_TON", ""),
    "Litecoin (LTC)": os.environ.get("CRYPTO_WALLET_LTC", ""),
}

MAX_FILE_MB = 60           # بالای این به کاربر فایل نمیفرستیم (محدودیت تلگرام ۵۰MB واقعی)
TELEGRAM_MAX_MB = 49
UPLOAD_AM_TOKEN = os.environ.get("UPLOAD_AM_TOKEN", "")
