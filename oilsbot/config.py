import os
import json
import logging
from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger("oils-bot")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_CHAT_ID = os.getenv("ADMIN_CHAT_ID", "").strip() or None
DB_PATH = os.getenv("DB_PATH", "./oils_bot.db").strip()
POLL_SECONDS = max(int(os.getenv("POLL_SECONDS", "600")), 60)

# Scheduler scaling
MAX_SYMBOLS_PER_TICK = max(int(os.getenv("MAX_SYMBOLS_PER_TICK", "50")), 1)
FETCH_CONCURRENCY = max(int(os.getenv("FETCH_CONCURRENCY", "10")), 1)

# Endpoints
BINANCE_FAPI = "https://fapi.binance.com"
BINANCE_TRDATA = "https://www.binance.com"

# Strategy env config
OILS_CONFIG_JSON = os.getenv("OILS_CONFIG_JSON", "").strip()

def default_strategy_config() -> dict:
    if OILS_CONFIG_JSON:
        try:
            return json.loads(OILS_CONFIG_JSON)
        except Exception:
            log.warning("Invalid OILS_CONFIG_JSON; fallback to per-field env vars.")

    def _get(name: str, default, cast=float):
        v = os.getenv(name)
        if v is None or v == "":
            return default
        try:
            return cast(v)
        except Exception:
            return default

    return {
        "oscillator": os.getenv("OILS_OSCILLATOR", "stoch_rsi"),
        "oi_up_threshold": _get("OILS_OI_UP", 60.0),
        "oi_down_threshold": _get("OILS_OI_DOWN", 40.0),
        "ls_longs_threshold": _get("OILS_LS_LONGS", 60.0),
        "ls_shorts_threshold": _get("OILS_LS_SHORTS", 40.0),
        "rsi_len": int(_get("OILS_RSI_LEN", 14, int)),
        "stoch_len": int(_get("OILS_STOCH_LEN", 14, int)),
        "smooth_k": int(_get("OILS_SMOOTH_K", 3, int)),
    }
