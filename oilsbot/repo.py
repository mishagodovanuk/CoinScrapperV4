from typing import List, Tuple, Optional, Dict, Any
import json
import aiosqlite
from datetime import datetime

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS users (
  chat_id TEXT PRIMARY KEY,
  username TEXT,
  first_name TEXT,
  last_name TEXT,
  language_code TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS subscribers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  chat_id TEXT NOT NULL,
  symbol TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  UNIQUE(chat_id, symbol)
);

CREATE TABLE IF NOT EXISTS last_signal (
  symbol TEXT PRIMARY KEY,
  ts_iso TEXT NOT NULL,
  state TEXT,
  action TEXT,
  price REAL,
  oi REAL,
  longs REAL,
  shorts REAL,
  oi_osc REAL,
  ls_osc REAL
);

CREATE TABLE IF NOT EXISTS user_config (
  chat_id TEXT PRIMARY KEY,
  json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS symbols_cache (
  symbol TEXT PRIMARY KEY,
  base TEXT,
  quote TEXT,
  status TEXT
);
"""

class Repo:
    def __init__(self, path: str):
        self.path = path

    async def init(self):
        async with aiosqlite.connect(self.path) as cx:
            await cx.executescript(SCHEMA_SQL)
            await cx.commit()

    async def upsert_user(self, chat_id: str, username: Optional[str], first: Optional[str],
                          last: Optional[str], lang: Optional[str]):
        now = datetime.utcnow().isoformat()
        async with aiosqlite.connect(self.path) as cx:
            await cx.execute(
                "INSERT INTO users(chat_id, username, first_name, last_name, language_code, created_at) "
                "VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(chat_id) DO UPDATE SET "
                "username=excluded.username, first_name=excluded.first_name, last_name=excluded.last_name, "
                "language_code=excluded.language_code",
                (chat_id, username, first, last, lang, now)
            )
            await cx.commit()

    # ----- Symbols cache -----
    async def upsert_symbols(self, rows: List[Dict[str, Any]]):
        async with aiosqlite.connect(self.path) as cx:
            await cx.executemany(
                "INSERT INTO symbols_cache(symbol, base, quote, status) VALUES(?,?,?,?) "
                "ON CONFLICT(symbol) DO UPDATE SET base=excluded.base, quote=excluded.quote, status=excluded.status",
                [(r["symbol"], r.get("base"), r.get("quote"), r.get("status")) for r in rows]
            )
            await cx.commit()

    async def search_symbols(self, q: str, limit: int = 50, offset: int = 0) -> List[str]:
        like = f"%{q.upper()}%"
        async with aiosqlite.connect(self.path) as cx:
            async with cx.execute(
                "SELECT symbol FROM symbols_cache "
                "WHERE status='TRADING' AND quote='USDT' AND (symbol LIKE ? OR base LIKE ?) "
                "ORDER BY symbol LIMIT ? OFFSET ?",
                (like, like, limit, offset)
            ) as cur:
                return [row[0] for row in await cur.fetchall()]

    async def list_symbols_page(self, limit: int = 50, offset: int = 0) -> List[str]:
        async with aiosqlite.connect(self.path) as cx:
            async with cx.execute(
                "SELECT symbol FROM symbols_cache "
                "WHERE status='TRADING' AND quote='USDT' "
                "ORDER BY symbol LIMIT ? OFFSET ?", (limit, offset)
            ) as cur:
                return [row[0] for row in await cur.fetchall()]

    # ----- Subscriptions / signals / config -----
    async def subscribe(self, chat_id: str, symbol: str):
        async with aiosqlite.connect(self.path) as cx:
            await cx.execute(
                "INSERT OR IGNORE INTO subscribers(chat_id, symbol, enabled) VALUES(?,?,1)",
                (chat_id, symbol.upper())
            )
            await cx.commit()

    async def unsubscribe(self, chat_id: str, symbol: str):
        async with aiosqlite.connect(self.path) as cx:
            await cx.execute(
                "DELETE FROM subscribers WHERE chat_id=? AND symbol=?",
                (chat_id, symbol.upper())
            )
            await cx.commit()

    async def list_subs(self, chat_id: Optional[str] = None) -> List[Tuple[str, str, int]]:
        q = "SELECT chat_id, symbol, enabled FROM subscribers"
        args: Tuple[Any, ...] = ()
        if chat_id:
            q += " WHERE chat_id=?"
            args = (chat_id,)
        async with aiosqlite.connect(self.path) as cx:
            async with cx.execute(q, args) as cur:
                return await cur.fetchall()

    async def save_last(self, symbol: str, payload: Dict[str, Any]):
        async with aiosqlite.connect(self.path) as cx:
            await cx.execute(
                """INSERT INTO last_signal(symbol, ts_iso, state, action, price, oi, longs, shorts, oi_osc, ls_osc)
                   VALUES(?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(symbol) DO UPDATE SET
                     ts_iso=excluded.ts_iso, state=excluded.state, action=excluded.action,
                     price=excluded.price, oi=excluded.oi, longs=excluded.longs, shorts=excluded.shorts,
                     oi_osc=excluded.oi_osc, ls_osc=excluded.ls_osc
                """,
                (symbol.upper(), payload["timestamp"], payload.get("state"), payload.get("action"),
                 payload.get("price"), payload.get("oi"), payload.get("longs"), payload.get("shorts"),
                 payload.get("oi_osc"), payload.get("ls_osc"))
            )
            await cx.commit()

    async def get_last(self, symbol: str) -> Optional[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as cx:
            async with cx.execute(
                "SELECT symbol, ts_iso, state, action, price, oi, longs, shorts, oi_osc, ls_osc "
                "FROM last_signal WHERE symbol=?",
                (symbol.upper(),)
            ) as cur:
                row = await cur.fetchone()
        if not row:
            return None
        keys = ["symbol","timestamp","state","action","price","oi","longs","shorts","oi_osc","ls_osc"]
        return dict(zip(keys, row))

    async def set_user_config(self, chat_id: str, cfg: Dict[str, Any]):
        async with aiosqlite.connect(self.path) as cx:
            await cx.execute(
                "INSERT INTO user_config(chat_id, json) VALUES(?,?) "
                "ON CONFLICT(chat_id) DO UPDATE SET json=excluded.json",
                (chat_id, json.dumps(cfg, ensure_ascii=False))
            )
            await cx.commit()

    async def get_user_config(self, chat_id: str) -> Optional[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as cx:
            async with cx.execute("SELECT json FROM user_config WHERE chat_id=?", (chat_id,)) as cur:
                row = await cur.fetchone()
        if not row:
            return None
        try:
            return json.loads(row[0])
        except Exception:
            return None

    async def all_symbols(self) -> List[str]:
        async with aiosqlite.connect(self.path) as cx:
            async with cx.execute("SELECT DISTINCT symbol FROM subscribers") as cur:
                rows = await cur.fetchall()
        return [r[0] for r in rows]
