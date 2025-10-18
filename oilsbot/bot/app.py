import logging
import asyncio
import httpx
from aiogram import Bot, Dispatcher
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.client.default import DefaultBotProperties
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.triggers.cron import CronTrigger

from .handlers import router
from .keyboards import main_menu_kb
from ..config import (
    BOT_TOKEN, ADMIN_CHAT_ID, DB_PATH, POLL_SECONDS,
    MAX_SYMBOLS_PER_TICK, FETCH_CONCURRENCY, default_strategy_config
)
from ..repo import Repo
from ..data import DataClient
from ..service import EvaluationService
from ..strategy import StrategyFactory

log = logging.getLogger("oils-bot")

class App:
    def __init__(self):
        if not BOT_TOKEN:
            raise RuntimeError("BOT_TOKEN is not set")

        # aiogram >= 3.7.0: use DefaultBotProperties instead of parse_mode=...
        self.bot = Bot(
            BOT_TOKEN,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML)
        )
        self.dp = Dispatcher(storage=MemoryStorage())
        self.dp.include_router(router)

        self.http = httpx.AsyncClient(http2=True, headers={"User-Agent": "oils-bot/1.0"})
        self.repo = Repo(DB_PATH)
        self.data = DataClient(self.http)
        self.svc = EvaluationService(self.repo, self.data)

        # DI for handlers
        self.dp["repo"] = self.repo
        self.dp["svc"] = self.svc

        self.scheduler = AsyncIOScheduler(timezone="UTC")

    async def start(self):
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s | %(levelname)s | %(name)s | %(message)s"
        )

        await self.repo.init()
        await self.bot.delete_webhook(drop_pending_updates=True)

        # Refresh symbol catalog at startup + daily
        await self._refresh_symbols_cache()
        self.scheduler.add_job(self._refresh_symbols_cache, CronTrigger(hour=3, minute=0))

        # schedule periodic evaluation
        interval = POLL_SECONDS
        self.scheduler.add_job(self._tick_all, IntervalTrigger(seconds=interval))
        self.scheduler.start()

        if ADMIN_CHAT_ID:
            try:
                await self.bot.send_message(ADMIN_CHAT_ID, f"✅ OI+LS bot started (interval {interval}s)\nOpen menu: /start")
            except Exception:
                pass

        await self.dp.start_polling(self.bot, allowed_updates=["message","callback_query"])

    async def _refresh_symbols_cache(self):
        try:
            rows = await self.data.exchange_info()
            await self.repo.upsert_symbols(rows)
            usdt = [r for r in rows if r.get("quote") == "USDT" and r.get("status") == "TRADING"]
            log.info(f"Refreshed symbols cache: {len(usdt)} USDT-M TRADING")
        except Exception as e:
            log.error(f"refresh symbols failed: {e}")

    async def _tick_all(self):
        symbols = await self.repo.all_symbols()
        if not symbols:
            return

        # Limit how many we process this tick
        symbols = symbols[:MAX_SYMBOLS_PER_TICK]

        default_cfg = default_strategy_config()
        strat = StrategyFactory.create("oils", default_cfg)

        sem = asyncio.Semaphore(FETCH_CONCURRENCY)

        async def process_symbol(sym: str):
            async with sem:
                try:
                    prev = await self.repo.get_last(sym)
                    meta = await self.svc.evaluate_symbol(sym, strat)

                    changed = True
                    if prev:
                        prev_key = (prev.get("state"), prev.get("action"))
                        new_key = (meta.get("state"), meta.get("action"))
                        changed = (prev_key != new_key)

                    if not changed:
                        return

                    rows = await self.repo.list_subs(None)
                    targets = [chat for chat, s, en in rows if s == sym and en]
                    if not targets:
                        return
                    txt = EvaluationService.fmt_alert(sym, meta)
                    for chat_id in targets:
                        try:
                            await self.bot.send_message(chat_id, txt, reply_markup=main_menu_kb())
                        except Exception:
                            pass
                except Exception as e:
                    log.error(f"tick error for {sym}: {e}")

        await asyncio.gather(*(process_symbol(s) for s in symbols))

    async def shutdown(self):
        try:
            await self.http.aclose()
        except Exception:
            pass
        await self.bot.session.close()
        self.scheduler.shutdown(wait=False)
