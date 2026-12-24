"""نقطهٔ ورود — polling تلگرام + worker صف + دیدهبان + پراکسی استریم (پورت 3210)."""
import asyncio, logging
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from . import config, db, worker, notify, handlers, streamproxy

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

async def main():
    db.init()
    bot = Bot(token=config.BOT_TOKEN, default=DefaultBotProperties(parse_mode=None))
    dp = Dispatcher()
    dp.include_router(handlers.router)
    worker.start(bot_send=handlers.send_job_result)
    notify.start(bot)
    # پراکسی استریم: پخش ریپلی در VLC بدون هدر
    try:
        runner, host, port = streamproxy.setup("0.0.0.0", 3210)
        await runner.setup()
        from aiohttp import web
        await web.TCPSite(runner, host, port).start()
        logging.info("stream proxy on %s:%s", host, port)
    except Exception as e:
        logging.warning("stream proxy failed: %s", e)
    logging.info("chagent started — polling + worker + watcher + streamproxy")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
