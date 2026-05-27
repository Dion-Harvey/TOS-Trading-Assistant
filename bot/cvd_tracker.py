"""
Cumulative Volume Delta (CVD) Tracker

Tracks the running net difference between aggressive buy volume and sell volume,
per symbol and per time-bar.  The CVD is the core Bookmap "order flow" metric —
it shows whether real money is hitting bids or lifting asks over time.

Bookmap-style signals produced:
  BULLISH DIVERGENCE  — price falling but CVD rising (buyers absorbing the drop)
  BEARISH DIVERGENCE  — price rising but CVD falling (sellers absorbing the rally)
  CVD SPIKE           — one-bar delta is 3× the recent average (aggressive entry)
"""

import threading
from collections import deque
from datetime import datetime


# ── Tuneable constants ─────────────────────────────────────────────────────────
_SPIKE_MULTIPLE      = 3.0    # bar delta must be N× avg to be flagged as spike
_DIV_PRICE_MIN_PCT   = 0.001  # minimum price move (0.1%) needed to flag divergence
_DIV_CVD_MIN_PCT     = 0.10   # CVD change must be >10% of period volume to count
_DEFAULT_BAR_MINUTES = 1
_DEFAULT_HISTORY     = 60     # bars to keep


class CVDTracker:
    """Tracks Cumulative Volume Delta (CVD) per symbol with divergence detection."""

    def __init__(self, bar_minutes=_DEFAULT_BAR_MINUTES, history_bars=_DEFAULT_HISTORY):
        """
        Args:
            bar_minutes:   Bar size for per-bar delta bucketing (default: 1 minute).
            history_bars:  How many closed bars to retain per symbol.
        """
        self.bar_minutes  = bar_minutes
        self.history_bars = history_bars
        self._lock        = threading.Lock()

        # symbol -> {
        #   'cvd':          float   — running cumulative delta
        #   'buy_vol':      int     — total aggressive buy volume (session)
        #   'sell_vol':     int     — total aggressive sell volume (session)
        #   'bars':         deque   — closed bar dicts
        #   'current_bar':  dict|None
        # }
        self._data: dict = {}

    # ── Public API ─────────────────────────────────────────────────────────────

    def update(self, symbol: str, trades: list) -> None:
        """
        Process a list of tape trade dicts and update the CVD.

        Each trade dict is expected to have:
            'price'     : float
            'size'      : int
            'condition' : 'BUY' | 'SELL' | 'NEUTRAL'
            'timestamp' : datetime
        """
        sym = symbol.upper()
        with self._lock:
            if sym not in self._data:
                self._data[sym] = {
                    "cvd":         0,
                    "buy_vol":     0,
                    "sell_vol":    0,
                    "bars":        deque(maxlen=self.history_bars),
                    "current_bar": None,
                }
            d = self._data[sym]

            for trade in trades:
                condition = trade.get("condition", "NEUTRAL")
                size      = trade.get("size", 0)
                price     = trade.get("price", 0.0)
                ts        = trade.get("timestamp", datetime.now())

                if isinstance(ts, str):
                    try:
                        ts = datetime.fromisoformat(ts)
                    except Exception:
                        ts = datetime.now()

                delta = size if condition == "BUY" else (-size if condition == "SELL" else 0)
                d["cvd"] += delta
                if condition == "BUY":
                    d["buy_vol"] += size
                elif condition == "SELL":
                    d["sell_vol"] += size

                # ── Bar management ──────────────────────────────────────────
                bar_start = ts.replace(second=0, microsecond=0)
                if self.bar_minutes > 1:
                    bar_start = bar_start.replace(
                        minute=(ts.minute // self.bar_minutes) * self.bar_minutes
                    )

                cur = d["current_bar"]
                if cur is None or cur["time"] != bar_start:
                    if cur is not None:
                        cur["cvd_close"] = d["cvd"] - delta  # value at bar close
                        d["bars"].append(cur)
                    d["current_bar"] = {
                        "time":       bar_start,
                        "delta":      0,
                        "buy_vol":    0,
                        "sell_vol":   0,
                        "cvd_open":   d["cvd"] - delta,
                        "cvd_close":  d["cvd"],
                        "price_open": price,
                        "price_high": price,
                        "price_low":  price,
                        "price_close":price,
                    }
                    cur = d["current_bar"]

                cur["delta"]      += delta
                cur["cvd_close"]   = d["cvd"]
                cur["price_close"] = price
                cur["price_high"]  = max(cur["price_high"], price)
                cur["price_low"]   = min(cur["price_low"],  price)
                if condition == "BUY":
                    cur["buy_vol"]  += size
                elif condition == "SELL":
                    cur["sell_vol"] += size

    def get_cvd(self, symbol: str) -> float:
        """Return the current running CVD for a symbol (0 if no data)."""
        sym = symbol.upper()
        with self._lock:
            d = self._data.get(sym)
            return d["cvd"] if d else 0.0

    def get_bar_history(self, symbol: str) -> list:
        """Return a list of closed CVD bars (oldest first)."""
        sym = symbol.upper()
        with self._lock:
            d = self._data.get(sym)
            return list(d["bars"]) if d else []

    def get_delta_stats(self, symbol: str, window_bars: int = 5) -> dict | None:
        """
        Return recent delta statistics for *symbol*.

        Returns:
            dict: {
                'cvd':          float   — running total
                'delta_recent': float   — sum of last N bar deltas
                'buy_vol':      int     — session aggressive buy volume
                'sell_vol':     int     — session aggressive sell volume
                'buy_pct':      float   — buy share of session volume (0–1)
                'sell_pct':     float   — sell share
                'spike':        bool    — last bar was a volume spike
                'spike_side':   str|None — 'BUY' | 'SELL' | None
            }
            Returns None if no data exists for the symbol.
        """
        sym = symbol.upper()
        with self._lock:
            d = self._data.get(sym)
            if not d:
                return None
            bars     = list(d["bars"])[-window_bars:]
            cvd      = d["cvd"]
            buy_vol  = d["buy_vol"]
            sell_vol = d["sell_vol"]

        total_vol = buy_vol + sell_vol
        buy_pct   = buy_vol / total_vol if total_vol > 0 else 0.5

        delta_recent = sum(b["delta"] for b in bars)

        spike      = False
        spike_side = None
        if len(bars) >= 3:
            avg_abs = sum(abs(b["delta"]) for b in bars[:-1]) / max(len(bars) - 1, 1)
            last_d  = bars[-1]["delta"] if bars else 0
            if avg_abs > 0 and abs(last_d) >= avg_abs * _SPIKE_MULTIPLE:
                spike      = True
                spike_side = "BUY" if last_d > 0 else "SELL"

        return {
            "cvd":          cvd,
            "delta_recent": delta_recent,
            "buy_vol":      buy_vol,
            "sell_vol":     sell_vol,
            "buy_pct":      buy_pct,
            "sell_pct":     1.0 - buy_pct,
            "spike":        spike,
            "spike_side":   spike_side,
        }

    def detect_divergence(
        self, symbol: str, price_now: float, lookback_bars: int = 10
    ) -> dict | None:
        """
        Detect price/CVD divergence over the last *lookback_bars* closed bars.

        Returns:
            dict: {
                'type':        'BULLISH' | 'BEARISH'
                'description': str
                'strength':    float  0–1
            }
            or None if no significant divergence detected.
        """
        sym = symbol.upper()
        with self._lock:
            d = self._data.get(sym)
            if not d or len(d["bars"]) < lookback_bars:
                return None
            bars    = list(d["bars"])[-lookback_bars:]
            cvd_now = d["cvd"]

        price_old  = bars[0].get("price_open", price_now)
        cvd_old    = bars[0].get("cvd_open", cvd_now)

        price_chg     = price_now - price_old
        cvd_chg       = cvd_now - cvd_old
        price_chg_pct = abs(price_chg / price_old) if price_old != 0 else 0.0

        if price_chg_pct < _DIV_PRICE_MIN_PCT:
            return None

        total_vol = sum(b.get("buy_vol", 0) + b.get("sell_vol", 0) for b in bars)
        if total_vol < 50:
            return None

        threshold = total_vol * _DIV_CVD_MIN_PCT

        # Bearish: price rising but CVD falling
        if price_chg > 0 and cvd_chg < -threshold:
            strength = min(abs(cvd_chg) / max(total_vol, 1), 1.0)
            return {
                "type":        "BEARISH",
                "description": (
                    f"Price +{price_chg_pct:.1%} but CVD falling "
                    f"({cvd_chg:+,.0f}) — hidden selling"
                ),
                "strength": strength,
            }

        # Bullish: price falling but CVD rising
        if price_chg < 0 and cvd_chg > threshold:
            strength = min(cvd_chg / max(total_vol, 1), 1.0)
            return {
                "type":        "BULLISH",
                "description": (
                    f"Price -{price_chg_pct:.1%} but CVD rising "
                    f"(+{cvd_chg:,.0f}) — hidden buying / absorption"
                ),
                "strength": strength,
            }

        return None

    def format_cvd_bar(self, symbol: str, bar_width: int = 30) -> str:
        """
        Return a one-line ASCII representation of current CVD status.

        Example:
            CVD: +12,450  [████████████░░░░░░░░░░░░░░░░░░]  Buy 64% / Sell 36%
        """
        stats = self.get_delta_stats(symbol)
        if not stats:
            return "CVD: no data"

        cvd      = stats["cvd"]
        buy_pct  = stats["buy_pct"]
        sell_pct = stats["sell_pct"]

        filled   = int(buy_pct * bar_width)
        bar      = "█" * filled + "░" * (bar_width - filled)
        spike_tag = f"  ⚡ {stats['spike_side']} SPIKE" if stats["spike"] else ""

        sign     = "+" if cvd >= 0 else ""
        return (
            f"CVD: {sign}{cvd:,.0f}  [{bar}]  "
            f"Buy {buy_pct:.0%} / Sell {sell_pct:.0%}{spike_tag}"
        )
