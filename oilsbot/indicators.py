import numpy as np
import pandas as pd

def rsi(series: pd.Series, length: int = 14) -> pd.Series:
    s = series.astype(float)
    delta = s.diff()
    up = np.where(delta > 0, delta, 0.0)
    down = np.where(delta < 0, -delta, 0.0)
    roll_up = pd.Series(up, index=s.index).ewm(alpha=1/length, adjust=False).mean()
    roll_down = pd.Series(down, index=s.index).ewm(alpha=1/length, adjust=False).mean()
    rs = roll_up / roll_down.replace(0, np.nan)
    out = 100 - (100 / (1 + rs))
    return out.fillna(method="bfill").clip(0, 100)

def stoch_rsi(series: pd.Series, rsi_len: int = 14, stoch_len: int = 14, smooth_k: int = 3) -> pd.Series:
    r = rsi(series, rsi_len)
    lowest = r.rolling(stoch_len, min_periods=1).min()
    highest = r.rolling(stoch_len, min_periods=1).max()
    stoch = (r - lowest) / (highest - lowest + 1e-12) * 100.0
    k = stoch.rolling(smooth_k, min_periods=1).mean()
    return k.fillna(method="bfill").clip(0, 100)
