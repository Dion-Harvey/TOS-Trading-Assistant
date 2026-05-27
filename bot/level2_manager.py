"""
Level 2 Order Book Manager

Manages real-time Level 2 data (market depth) from the Charles Schwab
Streaming API.  Subscribes to NASDAQ_BOOK and/or LISTED_BOOK services over
the shared SchwabStreamer WebSocket connection and maintains a live order
book cache that is updated on every push message.
"""

import threading
from collections import deque
from datetime import datetime


class Level2Manager:
    """Manages Level 2 order book data via Schwab Streamer WebSocket."""

    def __init__(self, auth_manager, streamer):
        """
        Initialize Level 2 manager.

        Args:
            auth_manager: Authenticated AuthenticationManager instance
            streamer: SchwabStreamer shared WebSocket instance
        """
        self.auth_manager = auth_manager
        self.streamer = streamer

        # Order book cache: symbol -> {'data': order_book, 'timestamp': datetime}
        self.order_books = {}
        # Snapshot history for iceberg detection: symbol -> deque of order_book snapshots
        self.snapshot_history = {}
        self._snapshot_maxlen = 60   # ~60 updates = roughly 1 minute of L2 ticks
        self._lock = threading.Lock()
        self._subscribed_symbols = set()

        # Register this manager as the handler for both book services
        self.streamer.register_handler("NASDAQ_BOOK", self._handle_book_data)
        self.streamer.register_handler("LISTED_BOOK", self._handle_book_data)

    # ------------------------------------------------------------------
    # Subscription management
    # ------------------------------------------------------------------

    def subscribe(self, symbols, book_type="NASDAQ_BOOK"):
        """
        Subscribe to Level 2 order book streaming for the given symbols.

        Args:
            symbols: List of ticker symbols
            book_type: 'NASDAQ_BOOK' (NASDAQ/OTC) or 'LISTED_BOOK' (NYSE/AMEX)
        """
        syms = [s.upper() for s in symbols]
        # Fields: 0=Symbol, 1=Timestamp, 2=Bids array, 3=Asks array
        self.streamer.subscribe(book_type, syms, fields=[0, 1, 2, 3])
        with self._lock:
            self._subscribed_symbols.update(syms)
        print(f"[L2] Subscribed to {book_type}: {syms}")

    def unsubscribe(self, symbols, book_type="NASDAQ_BOOK"):
        """Unsubscribe from Level 2 streaming for the given symbols."""
        syms = [s.upper() for s in symbols]
        self.streamer.unsubscribe(book_type, syms)
        with self._lock:
            self._subscribed_symbols.difference_update(syms)

    # ------------------------------------------------------------------
    # Public data access
    # ------------------------------------------------------------------

    def get_level2_data(self, symbol, _levels=10):  # _levels ignored; full book cached via stream
        """
        Return the latest cached Level 2 order book for a symbol.

        The order book is populated automatically by the streaming handler;
        no network call is made here.  The ``levels`` parameter is accepted
        for backward compatibility but is not used — the full book is cached.

        Args:
            symbol: Stock ticker symbol
            levels: Ignored (kept for API compatibility)

        Returns:
            dict: Order book with bids and asks, or None if not yet received
        """
        with self._lock:
            cached = self.order_books.get(symbol.upper())
        return cached["data"] if cached else None

    def get_snapshot_history(self, symbol):
        """Return a list of recent L2 snapshots for iceberg detection."""
        with self._lock:
            h = self.snapshot_history.get(symbol.upper())
            return list(h) if h else []

    # ------------------------------------------------------------------
    # Streaming handler
    # ------------------------------------------------------------------

    def _handle_book_data(self, entry):
        """Process an incoming NASDAQ_BOOK or LISTED_BOOK streaming message."""
        for item in entry.get("content", []):
            symbol = item.get("key", "").upper()
            if not symbol:
                continue

            order_book = {
                "symbol": symbol,
                "timestamp": datetime.now().isoformat(),
                "bids": [],
                "asks": [],
                "spread": 0.0,
                "bid_volume": 0,
                "ask_volume": 0,
            }

            # Field "2" = bids list, Field "3" = asks list
            # Each entry: {'0': price, '1': totalSize, '2': numParticipants, '3': [participants]}
            for bid in item.get("2", []):
                order_book["bids"].append({
                    "price": float(bid.get("0", 0)),
                    "size": int(bid.get("1", 0)),
                    "orders": int(bid.get("2", 1)),
                })

            for ask in item.get("3", []):
                order_book["asks"].append({
                    "price": float(ask.get("0", 0)),
                    "size": int(ask.get("1", 0)),
                    "orders": int(ask.get("2", 1)),
                })

            # Sort bids high→low, asks low→high
            order_book["bids"].sort(key=lambda x: x["price"], reverse=True)
            order_book["asks"].sort(key=lambda x: x["price"])

            # Spread
            if order_book["bids"] and order_book["asks"]:
                best_bid = order_book["bids"][0]["price"]
                best_ask = order_book["asks"][0]["price"]
                order_book["spread"] = best_ask - best_bid
                order_book["spread_pct"] = (order_book["spread"] / best_bid) * 100

            # Volume totals
            order_book["bid_volume"] = sum(b["size"] for b in order_book["bids"])
            order_book["ask_volume"] = sum(a["size"] for a in order_book["asks"])

            # Order book imbalance (+ve = more buying pressure)
            total_vol = order_book["bid_volume"] + order_book["ask_volume"]
            order_book["imbalance"] = (
                (order_book["bid_volume"] - order_book["ask_volume"]) / total_vol
                if total_vol > 0 else 0
            )

            with self._lock:
                self.order_books[symbol] = {
                    "data": order_book,
                    "timestamp": datetime.now(),
                }
                # Keep rolling snapshot history for iceberg detection
                if symbol not in self.snapshot_history:
                    self.snapshot_history[symbol] = deque(maxlen=self._snapshot_maxlen)
                self.snapshot_history[symbol].append({
                    "ts": datetime.now(),
                    "bids": {b["price"]: b["size"] for b in order_book["bids"]},
                    "asks": {a["price"]: a["size"] for a in order_book["asks"]},
                })

    # ------------------------------------------------------------------
    # Analysis helpers
    # ------------------------------------------------------------------

    def analyze_order_flow(self, symbol):
        """
        Analyze order flow from the latest cached Level 2 snapshot.

        Args:
            symbol: Stock ticker

        Returns:
            dict: Order flow analysis with signals, or None if no data
        """
        order_book = self.get_level2_data(symbol)
        if not order_book:
            return None

        analysis = {
            "symbol": symbol,
            "timestamp": datetime.now().isoformat(),
            "signals": [],
        }

        if order_book["bids"] and order_book["asks"]:
            best_bid = order_book["bids"][0]
            best_ask = order_book["asks"][0]

            analysis["best_bid"] = best_bid["price"]
            analysis["best_ask"] = best_ask["price"]
            analysis["spread"] = order_book["spread"]
            analysis["spread_pct"] = order_book.get("spread_pct", 0)

            if best_bid["size"] > 5000:
                analysis["signals"].append("LARGE_BID_SUPPORT")
            if best_ask["size"] > 5000:
                analysis["signals"].append("LARGE_ASK_RESISTANCE")

        imbalance = order_book.get("imbalance", 0)
        analysis["imbalance"] = imbalance

        if imbalance > 0.3:
            analysis["signals"].append("STRONG_BUY_PRESSURE")
        elif imbalance < -0.3:
            analysis["signals"].append("STRONG_SELL_PRESSURE")

        spread_pct = order_book.get("spread_pct", 0)
        if spread_pct < 0.05:
            analysis["signals"].append("HIGH_LIQUIDITY")
        elif spread_pct > 0.2:
            analysis["signals"].append("LOW_LIQUIDITY")

        analysis["bid_volume"] = order_book["bid_volume"]
        analysis["ask_volume"] = order_book["ask_volume"]

        if order_book["bid_volume"] > order_book["ask_volume"] * 2:
            analysis["signals"].append("HEAVY_BID_STACKING")
        elif order_book["ask_volume"] > order_book["bid_volume"] * 2:
            analysis["signals"].append("HEAVY_ASK_STACKING")

        return analysis

    def print_order_book(self, symbol, levels=5):
        """
        Print a formatted order book to the console.

        Args:
            symbol: Stock ticker
            levels: Number of price levels to display per side
        """
        order_book = self.get_level2_data(symbol)
        if not order_book:
            print(f"[L2] No order book data for {symbol}")
            return

        print(f"\n{'='*60}")
        print(f"LEVEL 2 ORDER BOOK - {symbol}")
        print(f"{'='*60}")
        print(f"Spread: ${order_book.get('spread', 0):.4f} ({order_book.get('spread_pct', 0):.2f}%)")
        print(f"Imbalance: {order_book.get('imbalance', 0):+.2%}")
        print(f"{'='*60}")
        print(f"{'BIDS':<30} | {'ASKS':<30}")
        print(f"{'-'*60}")
        print(f"{'Price':<10} {'Size':<10} {'Orders':<10} | {'Price':<10} {'Size':<10} {'Orders':<10}")
        print(f"{'-'*60}")

        max_lvls = max(len(order_book["bids"]), len(order_book["asks"]))
        display_levels = min(levels, max_lvls)

        for i in range(display_levels):
            if i < len(order_book["bids"]):
                bid = order_book["bids"][i]
                bid_str = f"{bid['price']:<10.2f} {bid['size']:<10} {bid['orders']:<10}"
            else:
                bid_str = f"{'':<30}"

            if i < len(order_book["asks"]):
                ask = order_book["asks"][i]
                ask_str = f"{ask['price']:<10.2f} {ask['size']:<10} {ask['orders']:<10}"
            else:
                ask_str = f"{'':<30}"

            print(f"{bid_str} | {ask_str}")

        print(f"{'='*60}\n")
