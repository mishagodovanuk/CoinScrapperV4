import pandas as pd
import httpx
from .config import BINANCE_FAPI, BINANCE_TRDATA

class DataClient:
    def __init__(self, http: httpx.AsyncClient):
        self.http = http

    async def exchange_info(self):
        r = await self.http.get(f"{BINANCE_FAPI}/fapi/v1/exchangeInfo", timeout=15)
        r.raise_for_status()
        data = r.json()
        symbols = []
        for s in data.get("symbols", []):
            symbols.append({
                "symbol": s.get("symbol"),
                "base": s.get("baseAsset"),
                "quote": s.get("quoteAsset"),
                "status": s.get("status"),
            })
        return symbols

    async def klines_2h(self, symbol: str, limit: int = 200) -> pd.DataFrame:
        params = {"symbol": symbol.upper(), "interval": "2h", "limit": limit}
        r = await self.http.get(f"{BINANCE_FAPI}/fapi/v1/klines", params=params, timeout=15)
        r.raise_for_status()
        rows = r.json()
        df = pd.DataFrame(rows, columns=[
            "openTime","open","high","low","close","volume",
            "closeTime","qav","trades","taker_base","taker_quote","ignore"
        ])
        df["timestamp"] = pd.to_datetime(df["closeTime"], unit="ms", utc=True)
        df["close"] = df["close"].astype(float)
        return df[["timestamp","close"]]

    async def open_interest_2h(self, symbol: str, limit: int = 200) -> pd.DataFrame:
        params = {"symbol": symbol.upper(), "period": "2h", "limit": limit}
        r = await self.http.get(f"{BINANCE_TRDATA}/futures/data/openInterestHist", params=params, timeout=15)
        r.raise_for_status()
        rows = r.json()
        df = pd.DataFrame(rows)
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
        df["oi"] = pd.to_numeric(df["sumOpenInterest"], errors="coerce")
        return df[["timestamp","oi"]]

    async def ls_ratio_2h(self, symbol: str, limit: int = 200) -> pd.DataFrame:
        params = {"symbol": symbol.upper(), "period": "2h", "limit": limit}
        r = await self.http.get(f"{BINANCE_TRDATA}/futures/data/globalLongShortAccountRatio", params=params, timeout=15)
        r.raise_for_status()
        rows = r.json()
        df = pd.DataFrame(rows)
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
        df["ls_ratio"] = pd.to_numeric(df["longShortRatio"], errors="coerce")
        df["longs"] = df["ls_ratio"]
        df["shorts"] = 1.0
        return df[["timestamp","longs","shorts","ls_ratio"]]

    async def merged(self, symbol: str, limit: int = 200) -> pd.DataFrame:
        k = await self.klines_2h(symbol, limit)
        oi = await self.open_interest_2h(symbol, limit)
        ls = await self.ls_ratio_2h(symbol, limit)
        df = pd.merge_asof(
            pd.merge_asof(k.sort_values("timestamp"), oi.sort_values("timestamp"), on="timestamp"),
            ls.sort_values("timestamp"),
            on="timestamp"
        )
        df[["oi","longs","shorts"]] = df[["oi","longs","shorts"]].fillna(method="ffill")
        df = df.dropna(subset=["oi","longs","shorts","close"])
        return df.reset_index(drop=True)
