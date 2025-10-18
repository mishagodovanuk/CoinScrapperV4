from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple, Any
import pandas as pd
from .indicators import rsi, stoch_rsi

class Action(str):
    LONG = "LONG"
    SHORT = "SHORT"
    EXIT = "EXIT"
    NONE = "NONE"

class State(str):
    OI_UP_LONGS_HIGH    = "OI_UP_LONGS_HIGH"
    OI_UP_SHORTS_HIGH   = "OI_UP_SHORTS_HIGH"
    OI_DOWN_LONGS_HIGH  = "OI_DOWN_LONGS_HIGH"
    OI_DOWN_SHORTS_HIGH = "OI_DOWN_SHORTS_HIGH"

@dataclass
class OILSConfig:
    oscillator: str = "stoch_rsi"
    oi_up_threshold: float = 60.0
    oi_down_threshold: float = 40.0
    ls_longs_threshold: float = 60.0
    ls_shorts_threshold: float = 40.0
    rsi_len: int = 14
    stoch_len: int = 14
    smooth_k: int = 3
    state_actions: Dict[str, str] = field(default_factory=lambda: {
        State.OI_UP_LONGS_HIGH:    Action.SHORT,
        State.OI_UP_SHORTS_HIGH:   Action.LONG,
        State.OI_DOWN_LONGS_HIGH:  Action.EXIT,
        State.OI_DOWN_SHORTS_HIGH: Action.LONG,
    })

class Strategy:
    async def evaluate_latest(self, df: pd.DataFrame) -> Tuple[str, Dict[str, Any]]:
        raise NotImplementedError

class OILSStrategy(Strategy):
    def __init__(self, cfg: OILSConfig):
        self.cfg = cfg

    def _osc(self, series: pd.Series) -> pd.Series:
        if self.cfg.oscillator == "rsi":
            return rsi(series, self.cfg.rsi_len)
        return stoch_rsi(series, self.cfg.rsi_len, self.cfg.stoch_len, self.cfg.smooth_k)

    async def evaluate_latest(self, df: pd.DataFrame) -> Tuple[str, Dict[str, Any]]:
        req = {'timestamp','oi','longs','shorts','close'}
        if not req.issubset(set(map(str.lower, df.columns))):
            raise ValueError(f"DataFrame must include {sorted(req)}")

        cols = {c.lower(): c for c in df.columns}
        ts = df[cols['timestamp']]
        oi = pd.to_numeric(df[cols['oi']], errors='coerce')
        longs = pd.to_numeric(df[cols['longs']], errors='coerce')
        shorts = pd.to_numeric(df[cols['shorts']], errors='coerce')
        price = pd.to_numeric(df[cols['close']], errors='coerce')

        ls_ratio = (longs / shorts.replace(0, float('nan'))).fillna(method="bfill")
        oi_rate = oi.pct_change().fillna(0.0)

        oi_osc = self._osc(oi_rate)
        ls_osc = self._osc(ls_ratio)

        last = {
            "timestamp": pd.to_datetime(ts.iloc[-1], utc=True).isoformat(),
            "price": float(price.iloc[-1]),
            "oi": float(oi.iloc[-1]),
            "longs": float(longs.iloc[-1]),
            "shorts": float(shorts.iloc[-1]),
            "ls_ratio": float(ls_ratio.iloc[-1]),
            "oi_osc": float(oi_osc.iloc[-1]),
            "ls_osc": float(ls_osc.iloc[-1]),
        }

        oi_up = last["oi_osc"] >= self.cfg.oi_up_threshold
        oi_down = last["oi_osc"] <= self.cfg.oi_down_threshold
        many_longs = last["ls_osc"] >= self.cfg.ls_longs_threshold
        many_shorts = last["ls_osc"] <= self.cfg.ls_shorts_threshold

        state: Optional[str] = None
        if oi_up and many_longs:
            state = State.OI_UP_LONGS_HIGH
        elif oi_up and many_shorts:
            state = State.OI_UP_SHORTS_HIGH
        elif oi_down and many_longs:
            state = State.OI_DOWN_LONGS_HIGH
        elif oi_down and many_shorts:
            state = State.OI_DOWN_SHORTS_HIGH

        action = self.cfg.state_actions.get(state, Action.NONE)
        meta = {**last, "state": state, "action": action}
        return action, meta

class StrategyFactory:
    @staticmethod
    def create(name: str, config: Optional[Dict[str, Any]] = None) -> Strategy:
        n = (name or "").lower()
        if n in ("oils", "oi_ls", "oi+ls"):
            cfg = OILSConfig(**(config or {}))
            return OILSStrategy(cfg)
        raise ValueError(f"Unknown strategy: {name}")
