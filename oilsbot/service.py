from typing import Dict, Any
from .strategy import Strategy
from .data import DataClient
from .repo import Repo

class EvaluationService:
    def __init__(self, repo: Repo, data: DataClient):
        self.repo = repo
        self.data = data

    async def evaluate_symbol(self, symbol: str, strategy: Strategy) -> Dict[str, Any]:
        df = await self.data.merged(symbol)
        df_norm = df[["timestamp","oi","longs","shorts","close"]].copy()
        action, meta = await strategy.evaluate_latest(df_norm)
        await self.repo.save_last(symbol, meta)  # upsert
        return meta

    @staticmethod
    def fmt_alert(symbol: str, meta: Dict[str, Any]) -> str:
        return (
            f"⏱ <b>{meta['timestamp']}</b>\n"
            f"🎯 <b>{symbol}</b> | Price: <b>{meta['price']:.2f}</b>\n"
            f"OI: {meta['oi']:.0f} | Longs: {meta['longs']:.2f} | Shorts: {meta['shorts']:.2f}\n"
            f"OI-osc: {meta['oi_osc']:.1f} | LS-osc: {meta['ls_osc']:.1f}\n"
            f"State: <code>{meta['state']}</code>\n"
            f"➡️ Action: <b>{meta['action']}</b>"
        )
