"""
Bookmap-Style Order Flow Analyzer

Implements the three visual/analytical signatures that define Bookmap:

1. STACKED IMBALANCES
   Multiple consecutive price levels all showing the same directional imbalance
   (bid >> ask  OR  ask >> bid).  Bookmap renders these as colored columns; here
   they are detected algorithmically and reported as support/resistance clusters.

2. ORDER WALL DETECTION
   A single resting order that is N× larger than the median neighbor.  On a
   Bookmap heatmap these appear as bright horizontal lines.

3. SWEEP DETECTION
   A burst of aggressive tape prints that crosses multiple book levels within a
   short time window — the market-order "sweep" that clears visible liquidity.

4. HEATMAP INTENSITY TRACKING
   Accumulates the size of resting liquidity at each price level over time with
   exponential decay, mirroring the brightness fade on a real Bookmap chart.
   Exposed as numeric heat scores and an ASCII heatmap string.
"""

import threading
from collections import defaultdict, deque
from datetime import datetime, timedelta
from statistics import median


# ── Tuneable thresholds ────────────────────────────────────────────────────────
_IMBALANCE_RATIO   = 3.0    # one side must be >= N× the other to count as imbalanced
_STACK_MIN_LEVELS  = 3      # minimum consecutive imbalanced levels to call it "stacked"
_WALL_MULTIPLE     = 5.0    # level size >= N× median neighbor = wall
_WALL_MIN_ABS_SIZE = 500    # ignore walls smaller than this (shares)
_SWEEP_WINDOW_SECS = 2.0    # tape window for sweep detection (seconds)
_SWEEP_MIN_LEVELS  = 3      # levels spanned by the sweep
_SWEEP_MIN_VOLUME  = 2000   # minimum sweep total volume (shares)
_HEAT_DECAY        = 0.92   # heat score multiplied by this on each L2 update
_HEAT_MAX_HISTORY  = 120    # max heat history entries per symbol


class BookmapAnalyzer:
    """
    Performs Bookmap-style order flow analysis: stacked imbalances, order
    walls, sweeps, and heatmap intensity tracking.
    """

    def __init__(self):
        self._lock = threading.Lock()

        # heat_score[symbol][price] = float  (accumulated with decay)
        self._heat_score: dict = defaultdict(lambda: defaultdict(float))

        # wall_history[symbol] = deque of wall-detection dicts
        self._wall_history: dict = defaultdict(lambda: deque(maxlen=50))

    # ── Book update ────────────────────────────────────────────────────────────

    def update_book(self, symbol: str, order_book: dict) -> None:
        """
        Feed a fresh L2 snapshot into the analyzer.
        Updates heatmap heat scores with exponential decay.
        """
        sym  = symbol.upper()
        bids = order_book.get("bids", [])
        asks = order_book.get("asks", [])

        with self._lock:
            scores = self._heat_score[sym]
            # Decay all existing scores
            for p in list(scores.keys()):
                scores[p] *= _HEAT_DECAY

            # Accumulate new heat from current snapshot
            for lvl in bids:
                p = round(lvl["price"], 2)
                scores[p] += lvl["size"]

            for lvl in asks:
                p = round(lvl["price"], 2)
                scores[p] += lvl["size"]

    # ── Stacked imbalances ─────────────────────────────────────────────────────

    def detect_stacked_imbalances(
        self, symbol: str, order_book: dict
    ) -> dict | None:
        """
        Scan the order book for *stacked* bid or ask imbalances.

        A "stack" is a run of ≥ _STACK_MIN_LEVELS consecutive price levels
        where one side is ≥ _IMBALANCE_RATIO × the other.

        Returns:
            dict: {
                'side':        'BID' | 'ASK'
                'stack_count': int
                'avg_ratio':   float
                'levels':      list of (price, bid_size, ask_size, ratio)
                'description': str
            }
            Returns None if no stack found.
        """
        bids = order_book.get("bids", [])
        asks = order_book.get("asks", [])
        if not bids or not asks:
            return None

        best_bid = bids[0]["price"]
        best_ask = asks[0]["price"]

        bid_map = {round(b["price"], 2): b["size"] for b in bids}
        ask_map = {round(a["price"], 2): a["size"] for a in asks}

        all_prices = sorted(
            set(list(bid_map.keys()) + list(ask_map.keys()))
        )

        best_bid_stack = None
        best_ask_stack = None

        # ── Stacked BIDS (support): levels where bid >> ask ───────────────────
        run: list = []
        for p in sorted(all_prices, reverse=True):
            if p > best_ask:
                continue
            b = bid_map.get(p, 0)
            a = ask_map.get(p, 0)
            ratio = (b / a) if a > 0 else (float("inf") if b > 0 else 0.0)
            if ratio >= _IMBALANCE_RATIO:
                run.append((p, b, a, ratio))
            else:
                if len(run) >= _STACK_MIN_LEVELS:
                    avg_r = sum(r for _, _, _, r in run) / len(run)
                    if best_bid_stack is None or len(run) > best_bid_stack["stack_count"]:
                        best_bid_stack = {
                            "side": "BID", "levels": run[:],
                            "stack_count": len(run), "avg_ratio": avg_r,
                        }
                run = []
        if len(run) >= _STACK_MIN_LEVELS:
            avg_r = sum(r for _, _, _, r in run) / len(run)
            if best_bid_stack is None or len(run) > best_bid_stack["stack_count"]:
                best_bid_stack = {
                    "side": "BID", "levels": run,
                    "stack_count": len(run), "avg_ratio": avg_r,
                }

        # ── Stacked ASKS (resistance): levels where ask >> bid ────────────────
        run = []
        for p in sorted(all_prices):
            if p < best_bid:
                continue
            b = bid_map.get(p, 0)
            a = ask_map.get(p, 0)
            ratio = (a / b) if b > 0 else (float("inf") if a > 0 else 0.0)
            if ratio >= _IMBALANCE_RATIO:
                run.append((p, b, a, ratio))
            else:
                if len(run) >= _STACK_MIN_LEVELS:
                    avg_r = sum(r for _, _, _, r in run) / len(run)
                    if best_ask_stack is None or len(run) > best_ask_stack["stack_count"]:
                        best_ask_stack = {
                            "side": "ASK", "levels": run[:],
                            "stack_count": len(run), "avg_ratio": avg_r,
                        }
                run = []
        if len(run) >= _STACK_MIN_LEVELS:
            avg_r = sum(r for _, _, _, r in run) / len(run)
            if best_ask_stack is None or len(run) > best_ask_stack["stack_count"]:
                best_ask_stack = {
                    "side": "ASK", "levels": run,
                    "stack_count": len(run), "avg_ratio": avg_r,
                }

        # Pick the deeper / more significant stack
        result = None
        if best_bid_stack and best_ask_stack:
            result = (
                best_bid_stack
                if best_bid_stack["stack_count"] >= best_ask_stack["stack_count"]
                else best_ask_stack
            )
        elif best_bid_stack:
            result = best_bid_stack
        elif best_ask_stack:
            result = best_ask_stack

        if result:
            sample = ", ".join(
                f"${p:.2f}" for p, _, _, _ in result["levels"][:3]
            )
            label = "support" if result["side"] == "BID" else "resistance"
            result["description"] = (
                f"{result['stack_count']}-level {label} stack "
                f"at {sample}{'…' if len(result['levels']) > 3 else ''} "
                f"(avg {result['avg_ratio']:.1f}:1)"
            )

        return result

    # ── Order wall detection ───────────────────────────────────────────────────

    def detect_order_walls(
        self, symbol: str, order_book: dict, top_n: int = 3
    ) -> list:
        """
        Detect unusually large resting orders relative to their neighbors.

        Returns:
            list of dicts (sorted by multiple, descending):
            [{
                'side':        'BID' | 'ASK'
                'price':       float
                'size':        int
                'multiple':    float   — N× the median neighbor
                'description': str
            }]
        """
        bids = order_book.get("bids", [])
        asks = order_book.get("asks", [])
        walls: list = []

        def _scan(levels: list, side: str) -> None:
            if len(levels) < 3:
                return
            sizes = [lvl["size"] for lvl in levels]
            med   = median(sizes)
            if med == 0:
                return
            for lvl in levels:
                mult = lvl["size"] / med
                if mult >= _WALL_MULTIPLE and lvl["size"] >= _WALL_MIN_ABS_SIZE:
                    walls.append({
                        "side":        side,
                        "price":       lvl["price"],
                        "size":        lvl["size"],
                        "multiple":    mult,
                        "description": (
                            f"{side} wall: {lvl['size']:,} @ ${lvl['price']:.2f} "
                            f"({mult:.1f}× median)"
                        ),
                    })

        _scan(bids, "BID")
        _scan(asks, "ASK")
        walls.sort(key=lambda w: w["multiple"], reverse=True)

        # Record in history for heatmap correlation
        sym = symbol.upper()
        with self._lock:
            for w in walls[:top_n]:
                self._wall_history[sym].append({**w, "ts": datetime.now()})

        return walls[:top_n]

    # ── Sweep detection ────────────────────────────────────────────────────────

    def detect_sweep(
        self, symbol: str, trades: list, order_book: dict
    ) -> dict | None:
        """
        Detect a market-order sweep: rapid aggressive prints spanning multiple
        book levels within _SWEEP_WINDOW_SECS.

        Returns:
            dict: {
                'side':          'BUY' | 'SELL'
                'levels_swept':  int
                'total_volume':  int
                'price_range':   (low, high)
                'description':   str
            }
            Returns None if no sweep detected.
        """
        if not trades or not order_book:
            return None

        cutoff = datetime.now() - timedelta(seconds=_SWEEP_WINDOW_SECS)
        recent = [t for t in trades if t.get("timestamp", datetime.min) >= cutoff]
        if not recent:
            return None

        buy_trades  = [t for t in recent if t.get("condition") == "BUY"]
        sell_trades = [t for t in recent if t.get("condition") == "SELL"]

        def _check(side_trades: list, side: str) -> dict | None:
            if not side_trades:
                return None
            prices    = [t["price"] for t in side_trades]
            total_vol = sum(t["size"] for t in side_trades)
            if total_vol < _SWEEP_MIN_VOLUME:
                return None
            unique_levels = len({round(p, 2) for p in prices})
            if unique_levels < _SWEEP_MIN_LEVELS:
                return None
            lo, hi = min(prices), max(prices)
            return {
                "side":         side,
                "levels_swept": unique_levels,
                "total_volume": total_vol,
                "price_range":  (lo, hi),
                "description":  (
                    f"{side} sweep: {total_vol:,} shares across "
                    f"{unique_levels} levels (${lo:.2f}–${hi:.2f}) "
                    f"in ≤{_SWEEP_WINDOW_SECS:.0f}s"
                ),
            }

        buy_sweep  = _check(buy_trades,  "BUY")
        sell_sweep = _check(sell_trades, "SELL")

        if buy_sweep and sell_sweep:
            return (
                buy_sweep
                if buy_sweep["total_volume"] >= sell_sweep["total_volume"]
                else sell_sweep
            )
        return buy_sweep or sell_sweep

    # ── Heatmap ────────────────────────────────────────────────────────────────

    def get_heat_scores(self, symbol: str, top_n: int = 10) -> list:
        """
        Return the top N price levels by accumulated heatmap intensity.

        Returns:
            list of (price, heat_score) sorted descending.
        """
        sym = symbol.upper()
        with self._lock:
            scores = dict(self._heat_score.get(sym, {}))
        if not scores:
            return []
        return sorted(scores.items(), key=lambda x: x[1], reverse=True)[:top_n]

    def format_l2_heatmap(
        self, symbol: str, order_book: dict, rows: int = 14
    ) -> list[str]:
        """
        Build an ASCII Bookmap-style depth ladder with heatmap intensity bars.

        Each row shows:
            price  |  bid size bar  |  ask size bar  |  heat  | spread marker

        Returns:
            list of strings, one per price level (top = highest price).
        """
        bids = order_book.get("bids", [])
        asks = order_book.get("asks", [])
        if not bids or not asks:
            return []

        sym      = symbol.upper()
        best_bid = bids[0]["price"]
        best_ask = asks[0]["price"]

        with self._lock:
            heat = dict(self._heat_score.get(sym, {}))

        bid_map = {round(b["price"], 2): b["size"] for b in bids[:rows]}
        ask_map = {round(a["price"], 2): a["size"] for a in asks[:rows]}

        all_prices = sorted(
            {round(b["price"], 2) for b in bids[:rows]}
            | {round(a["price"], 2) for a in asks[:rows]},
            reverse=True,
        )

        max_size = max(
            max((b["size"] for b in bids[:rows]), default=1),
            max((a["size"] for a in asks[:rows]), default=1),
        )
        max_heat = max(heat.values()) if heat else 1

        BAR_W = 18
        lines: list[str] = []

        for p in all_prices:
            b_sz  = bid_map.get(p, 0)
            a_sz  = ask_map.get(p, 0)
            h_sc  = heat.get(p, 0.0)

            b_fill = int((b_sz  / max_size) * BAR_W) if max_size > 0 else 0
            a_fill = int((a_sz  / max_size) * BAR_W) if max_size > 0 else 0
            h_fill = int((h_sc  / max_heat) * 5)     if max_heat > 0 else 0

            bid_bar  = "█" * b_fill + "·" * (BAR_W - b_fill)
            ask_bar  = "·" * (BAR_W - a_fill) + "█" * a_fill
            heat_bar = "🔥" * h_fill if h_fill > 0 else "     "

            if p == round(best_ask, 2):
                marker = " ◄ ASK"
                sz_tag = f"{a_sz:>6,}"
            elif p == round(best_bid, 2):
                marker = " ◄ BID"
                sz_tag = f"{b_sz:>6,}"
            else:
                marker = "      "
                sz_tag = f"{max(b_sz, a_sz):>6,}"

            lines.append(
                f"  ${p:>7.2f}  {bid_bar} │ {ask_bar}  {heat_bar}  {sz_tag}{marker}"
            )

        return lines

    # ── Convenience printer ────────────────────────────────────────────────────

    def print_bookmap_panel(self, symbol: str, order_book: dict) -> None:
        """Print the full Bookmap-style panel to stdout."""
        lines = self.format_l2_heatmap(symbol, order_book)
        if not lines:
            return

        bids     = order_book.get("bids", [])
        asks     = order_book.get("asks", [])
        spread   = (asks[0]["price"] - bids[0]["price"]) if bids and asks else 0
        imb      = order_book.get("imbalance", 0)
        bid_vol  = order_book.get("bid_volume", 0)
        ask_vol  = order_book.get("ask_volume", 0)

        imb_icon = "🟢" if imb > 0.2 else ("🔴" if imb < -0.2 else "⚪")

        print(f"\n{'═'*80}")
        print(
            f"📊 BOOKMAP DEPTH — {symbol}   "
            f"Spread ${spread:.4f}   "
            f"{imb_icon} Book imbalance {imb:+.0%}   "
            f"Bid vol {bid_vol:,} / Ask vol {ask_vol:,}"
        )
        print(f"{'─'*80}")
        print(
            f"  {'Price':>8}   {'── BID ──':^18}   {'── ASK ──':^18}  "
            f"{'Heat':^6}   Size"
        )
        print(f"{'─'*80}")
        for line in lines:
            print(line)
        print(f"{'═'*80}")
