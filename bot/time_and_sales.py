"""
Time and Sales (Tape) Manager

Manages real-time tick-by-tick Time & Sales data from the Charles Schwab
Streaming API.  Primary source is TIMESALE_EQUITY; if that service returns
code 11 (not available on this account tier), falls back automatically to
LEVELONE_EQUITIES (Schwab's renamed Level 1 quote stream, formerly QUOTE)
and synthesizes ticks from last-price/size changes.

TIMESALE_EQUITY field IDs requested:
  0 = Symbol
  1 = Trade Time (epoch milliseconds)
  2 = Last Price
  3 = Last Size
  4 = Last Sequence

LEVELONE_EQUITIES fallback field IDs requested:
  0 = Symbol
  1 = Bid Price
  2 = Ask Price
  3 = Last Price
  8 = Total Volume
  9 = Last Size
  35 = Trade Time in Long (epoch ms) — Schwab LEVELONE_EQUITIES
  38 = Ask/Trade Time (kept for compatibility)
"""

import threading
from datetime import datetime, timedelta
from collections import deque

_TIMESALE_FIELDS  = [0, 1, 2, 3, 4]
# LEVELONE_EQUITIES fallback: symbol, bid, ask, last, total_volume, last_size,
# trade_time_long (field 35 in Schwab's LEVELONE_EQUITIES)
_LEVELONE_FIELDS  = [0, 1, 2, 3, 8, 9, 35, 38]


class TimeAndSalesManager:
    """Manages Time & Sales (tape) data via Schwab Streamer WebSocket."""

    def __init__(self, auth_manager, streamer, max_trades=1000):
        """
        Initialize Time & Sales manager.

        Args:
            auth_manager: Authenticated AuthenticationManager instance
            streamer: SchwabStreamer shared WebSocket instance
            max_trades: Maximum number of ticks to keep in memory per symbol
        """
        self.auth_manager = auth_manager
        self.streamer = streamer
        self.max_trades = max_trades

        # Trade history cache: symbol -> deque of trade dicts
        self.trade_history = {}
        # Last seen price per symbol (for up/down detection)
        self._last_prices = {}
        self._lock = threading.Lock()
        self._subscribed_symbols = set()
        # Set to True by the streamer when TIMESALE_EQUITY returns code 11
        self._use_quote_fallback = False
        # Last trade-time seen per symbol (avoid duplicate ticks from QUOTE)
        self._last_trade_times = {}

        self.streamer.register_handler("TIMESALE_EQUITY", self._handle_timesale_data)
        self.streamer.register_handler("LEVELONE_EQUITIES", self._handle_quote_data)
        self.streamer.register_fallback("TIMESALE_EQUITY", self.enable_quote_fallback)

    # ------------------------------------------------------------------
    # Subscription management
    # ------------------------------------------------------------------

    def subscribe(self, symbols):
        """
        Subscribe to TIMESALE_EQUITY (or LEVELONE_EQUITIES fallback) for the given symbols.
        """
        syms = [s.upper() for s in symbols]
        if self._use_quote_fallback:
            self.streamer.subscribe("LEVELONE_EQUITIES", syms, fields=_LEVELONE_FIELDS)
        else:
            self.streamer.subscribe("TIMESALE_EQUITY", syms, fields=_TIMESALE_FIELDS)
        with self._lock:
            self._subscribed_symbols.update(syms)
            for s in syms:
                if s not in self.trade_history:
                    self.trade_history[s] = deque(maxlen=self.max_trades)
        print(f"[T&S] Subscribed ({'LEVELONE_EQUITIES fallback' if self._use_quote_fallback else 'TIMESALE_EQUITY'}): {syms}")

    def enable_quote_fallback(self):
        """Switch to LEVELONE_EQUITIES streaming. Called when TIMESALE_EQUITY is unavailable."""
        if self._use_quote_fallback:
            return
        self._use_quote_fallback = True
        print("[T&S] TIMESALE_EQUITY unavailable — switching to LEVELONE_EQUITIES fallback")
        with self._lock:
            syms = list(self._subscribed_symbols)
        if syms:
            self.streamer.subscribe("LEVELONE_EQUITIES", syms, fields=_LEVELONE_FIELDS)

    def unsubscribe(self, symbols):
        """Unsubscribe from streaming for the given symbols."""
        syms = [s.upper() for s in symbols]
        if self._use_quote_fallback:
            self.streamer.unsubscribe("LEVELONE_EQUITIES", syms)
        else:
            self.streamer.unsubscribe("TIMESALE_EQUITY", syms)
        with self._lock:
            self._subscribed_symbols.difference_update(syms)

    # ------------------------------------------------------------------
    # Public data access
    # ------------------------------------------------------------------

    def get_time_and_sales(self, symbol):
        """
        Return all cached Time & Sales ticks for a symbol.

        The trade history is populated automatically by the streaming handler;
        no network call is made here.

        Args:
            symbol: Stock ticker symbol

        Returns:
            list: Trade dicts in chronological order (oldest first)
        """
        with self._lock:
            history = self.trade_history.get(symbol.upper())
            return list(history) if history else []

    # ------------------------------------------------------------------
    # Streaming handler
    # ------------------------------------------------------------------

    def _handle_timesale_data(self, entry):
        """Process an incoming TIMESALE_EQUITY streaming message."""
        for item in entry.get("content", []):
            symbol = item.get("key", "").upper()
            if not symbol:
                continue

            trade_time_ms = item.get("1", 0)
            price = float(item.get("2", 0))
            size = int(item.get("3", 0))
            self._record_trade(symbol, price, size, trade_time_ms)

    def _handle_quote_data(self, entry):
        """Synthesize T&S ticks from LEVELONE_EQUITIES streaming updates (fallback mode)."""
        for item in entry.get("content", []):
            symbol = item.get("key", "").upper()
            if not symbol:
                continue

            # Field 35 = TradeTimeInLong (ms) in Schwab LEVELONE_EQUITIES;
            # field 38 kept as secondary fallback for compatibility.
            trade_time_ms = item.get("35") or item.get("38") or 0
            price_raw = item.get("3")
            size_raw  = item.get("9")

            # Skip updates that don't carry a new trade print
            if price_raw is None or size_raw is None:
                continue

            price = float(price_raw)
            size  = int(size_raw)
            if price == 0 or size == 0:
                continue

            # Deduplicate: skip if we already saw a tick at this exact timestamp
            with self._lock:
                last_t = self._last_trade_times.get(symbol)
            if trade_time_ms and trade_time_ms == last_t:
                continue

            with self._lock:
                self._last_trade_times[symbol] = trade_time_ms

            self._record_trade(symbol, price, size, trade_time_ms)

    def _record_trade(self, symbol, price, size, trade_time_ms):
        """Store a trade tick in the history deque."""
        with self._lock:
            prev_price = self._last_prices.get(symbol)
            if prev_price is None or price > prev_price:
                condition = "BUY"
            elif price < prev_price:
                condition = "SELL"
            else:
                condition = "NEUTRAL"

            self._last_prices[symbol] = price

            trade = {
                "symbol": symbol,
                "timestamp": (
                    datetime.fromtimestamp(trade_time_ms / 1000)
                    if trade_time_ms else datetime.now()
                ),
                "price": price,
                "size": size,
                "condition": condition,
                "sequence": 0,
                "exchange": "SCHWAB",
            }

            if symbol not in self.trade_history:
                self.trade_history[symbol] = deque(maxlen=self.max_trades)
            self.trade_history[symbol].append(trade)

    # ------------------------------------------------------------------
    # Analysis helpers
    # ------------------------------------------------------------------

    def analyze_tape(self, symbol, window_minutes=1):
        """
        Analyze Time & Sales data within a rolling time window.

        Args:
            symbol: Stock ticker
            window_minutes: Rolling window in minutes (default 1)

        Returns:
            dict: Tape analysis with signals, or None if no data
        """
        trades = self.get_time_and_sales(symbol)
        if not trades:
            return None

        cutoff_time = datetime.now() - timedelta(minutes=window_minutes)
        recent_trades = [t for t in trades if t["timestamp"] >= cutoff_time]

        if not recent_trades:
            return None

        analysis = {
            "symbol": symbol,
            "timestamp": datetime.now().isoformat(),
            "total_trades": len(recent_trades),
            "signals": [],
        }

        total_volume = sum(t["size"] for t in recent_trades)
        buy_volume = sum(t["size"] for t in recent_trades if t["condition"] == "BUY")
        sell_volume = sum(t["size"] for t in recent_trades if t["condition"] == "SELL")

        analysis["total_volume"] = total_volume
        analysis["buy_volume"] = buy_volume
        analysis["sell_volume"] = sell_volume

        if total_volume > 0:
            analysis["volume_imbalance"] = (buy_volume - sell_volume) / total_volume
        else:
            analysis["volume_imbalance"] = 0

        prices = [t["price"] for t in recent_trades]
        analysis["high"] = max(prices)
        analysis["low"] = min(prices)
        analysis["last"] = recent_trades[-1]["price"]
        analysis["vwap"] = (
            sum(t["price"] * t["size"] for t in recent_trades) / total_volume
            if total_volume > 0 else 0
        )

        time_span = (
            (recent_trades[-1]["timestamp"] - recent_trades[0]["timestamp"]).total_seconds() / 60
        )
        analysis["trade_velocity"] = len(recent_trades) / time_span if time_span > 0 else 0

        if analysis["volume_imbalance"] > 0.4:
            analysis["signals"].append("STRONG_BUYING")
        elif analysis["volume_imbalance"] < -0.4:
            analysis["signals"].append("STRONG_SELLING")

        if analysis["trade_velocity"] > 100:
            analysis["signals"].append("HIGH_ACTIVITY")

        if analysis["last"] > analysis["vwap"] * 1.002:
            analysis["signals"].append("ABOVE_VWAP")
        elif analysis["last"] < analysis["vwap"] * 0.998:
            analysis["signals"].append("BELOW_VWAP")

        avg_size = total_volume / len(recent_trades) if recent_trades else 0
        large_trades = [t for t in recent_trades if t["size"] > avg_size * 3]
        analysis["large_trades"] = len(large_trades)

        if len(large_trades) > len(recent_trades) * 0.1:
            analysis["signals"].append("INSTITUTIONAL_ACTIVITY")

        return analysis

    def print_tape(self, symbol, num_trades=20):
        """
        Print formatted Time & Sales to the console.

        Args:
            symbol: Stock ticker
            num_trades: Number of most recent trades to display
        """
        trades = self.get_time_and_sales(symbol)
        if not trades:
            print(f"[T&S] No trade history for {symbol}")
            return

        recent_trades = trades[-num_trades:]

        print(f"\n{'='*80}")
        print(f"TIME & SALES - {symbol}")
        print(f"{'='*80}")
        print(f"{'Time':<12} {'Price':<12} {'Size':<12} {'Condition':<12} {'Exchange':<12}")
        print(f"{'-'*80}")

        for trade in recent_trades:
            time_str = trade["timestamp"].strftime("%H:%M:%S.%f")[:-3]
            condition_display = trade["condition"]
            if trade["condition"] == "BUY":
                condition_display = f"🟢 {trade['condition']}"
            elif trade["condition"] == "SELL":
                condition_display = f"🔴 {trade['condition']}"

            print(
                f"{time_str:<12} ${trade['price']:<11.2f} {trade['size']:<12} "
                f"{condition_display:<20} {trade['exchange']:<12}"
            )

        print(f"{'='*80}\n")

    def get_aggressive_trades(self, symbol, min_size=1000):
        """
        Return large trades likely driven by market orders.

        Args:
            symbol: Stock ticker
            min_size: Minimum trade size to include

        Returns:
            list: Filtered list of large trades
        """
        return [t for t in self.get_time_and_sales(symbol) if t["size"] >= min_size]
