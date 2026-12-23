"""نقطهٔ ورود — polling تلگرام + worker صف + دیدهبان. سرویس systemd: chagent.service."""
import asyncio, logging
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from . import config, db, worker, notify, handlers

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

async def main():
    db.init()
    bot = Bot(token=config.BOT_TOKEN, default=DefaultBotProperties(parse_mode=None))
    dp = Dispatcher()
    dp.include_router(handlers.router)
    worker.start(bot_send=handlers.send_job_result)
    notify.start(bot)
    logging.info("chagent started — polling + worker + watcher")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
