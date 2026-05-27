"""
Iceberg Order Detector

Detects hidden (iceberg) orders by cross-referencing three signals:

1. REFRESH TRAP  — A price level's displayed size stays constant or resets
                   upward across consecutive L2 snapshots while the tape
                   records large volume trading through that price.  The
                   visible portion is being replenished from a hidden reserve.

2. VOLUME BLEED  — Tape volume traded at a specific price far exceeds the
                   maximum displayed size ever seen at that level.  More
                   shares printed than were ever visible = hidden supply/demand.

3. ABSORPTION     — Tape imbalance is strongly one-sided (e.g. heavy buying)
                   yet price has barely moved.  A hidden counterparty is
                   absorbing every order without revealing full size.

Each signal is scored and combined into a confidence level.
"""

from collections import defaultdict
from datetime import datetime


# ── Tuneable thresholds ────────────────────────────────────────────────────────
_MIN_SNAPSHOTS        = 5      # need at least this many L2 snapshots to analyse
_REFRESH_WINDOW       = 10     # look back over last N snapshots for refresh signal
_REFRESH_RESET_RATIO  = 0.80   # size "reset" if new_size >= old_size * this factor
_VOLUME_BLEED_RATIO   = 3.0    # tape_vol / max_displayed_size threshold
_ABSORPTION_IMB       = 0.40   # tape imbalance threshold (|imb| > this = strong side)
_ABSORPTION_MOVE_PCT  = 0.10   # price must have moved less than this % to flag absorption
_MIN_CONFIDENCE       = 40     # minimum score to report a detection


class IcebergDetector:
    """Detects hidden iceberg orders from L2 snapshot history and tape data."""

    def __init__(self):
        # symbol -> {price -> {'tape_volume': int, 'max_displayed': int}}
        self._price_stats = defaultdict(lambda: defaultdict(lambda: {
            "tape_volume": 0,
            "max_displayed_bid": 0,
            "max_displayed_ask": 0,
        }))

    # ──────────────────────────────────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────────────────────────────────

    def update_from_tape(self, symbol, trades):
        """
        Accumulate tape volume at each price for volume-bleed detection.

        Args:
            symbol: Ticker symbol
            trades: List of trade dicts from TimeAndSalesManager
        """
        sym = symbol.upper()
        stats = self._price_stats[sym]
        for t in trades:
            price = round(t["price"], 2)
            stats[price]["tape_volume"] += t["size"]

    def update_max_displayed(self, symbol, order_book):
        """
        Track the maximum displayed size ever seen at each price level.

        Args:
            symbol: Ticker symbol
            order_book: Current order book dict from Level2Manager
        """
        sym = symbol.upper()
        stats = self._price_stats[sym]
        for bid in order_book.get("bids", []):
            price = round(bid["price"], 2)
            stats[price]["max_displayed_bid"] = max(
                stats[price]["max_displayed_bid"], bid["size"]
            )
        for ask in order_book.get("asks", []):
            price = round(ask["price"], 2)
            stats[price]["max_displayed_ask"] = max(
                stats[price]["max_displayed_ask"], ask["size"]
            )

    def detect(self, symbol, snapshots, tape_1m, tape_5m=None):
        """
        Run all three iceberg detection algorithms and return findings.

        Args:
            symbol:     Ticker
            snapshots:  List of L2 snapshot dicts from Level2Manager.get_snapshot_history()
            tape_1m:    analyze_tape() result for 1-minute window (or None)
            tape_5m:    analyze_tape() result for 5-minute window (optional, reserved)

        Returns:
            dict or None:
                {
                  'symbol':     str,
                  'side':       'BID' | 'ASK' | 'BOTH',
                  'confidence': int 0-100,
                  'signals':    [str, ...],
                  'prices':     {price: {signal_type: ..., detail: ...}},
                  'summary':    str,
                }
            Returns None if confidence < _MIN_CONFIDENCE.
        """
        _ = tape_5m  # reserved for future multi-timeframe confirmation
        if len(snapshots) < _MIN_SNAPSHOTS:
            return None

        signals  = []
        score    = 0
        prices   = {}   # price -> detail dict
        bid_hits = 0
        ask_hits = 0

        # ── Signal 1: Refresh trap ─────────────────────────────────────────
        refresh_bids, refresh_asks = self._detect_refresh(snapshots)
        for price, count in refresh_bids.items():
            signals.append(f"REFRESH_BID@{price:.4f}×{count}")
            score += min(count * 8, 30)
            bid_hits += 1
            prices[price] = {"type": "REFRESH_BID", "refreshes": count,
                             "detail": f"bid size reset {count}× at ${price:.4f}"}
        for price, count in refresh_asks.items():
            signals.append(f"REFRESH_ASK@{price:.4f}×{count}")
            score += min(count * 8, 30)
            ask_hits += 1
            prices[price] = {"type": "REFRESH_ASK", "refreshes": count,
                             "detail": f"ask size reset {count}× at ${price:.4f}"}

        # ── Signal 2: Volume bleed ─────────────────────────────────────────
        bleed_bids, bleed_asks = self._detect_volume_bleed(symbol)
        for price, ratio in bleed_bids.items():
            signals.append(f"VOLUME_BLEED_BID@{price:.4f}({ratio:.1f}×)")
            score += min(int(ratio * 5), 25)
            bid_hits += 1
            if price not in prices:
                prices[price] = {}
            prices[price]["type"] = "VOLUME_BLEED_BID"
            prices[price]["detail"] = (
                f"tape vol {ratio:.1f}× the max visible bid size at ${price:.4f}"
            )
        for price, ratio in bleed_asks.items():
            signals.append(f"VOLUME_BLEED_ASK@{price:.4f}({ratio:.1f}×)")
            score += min(int(ratio * 5), 25)
            ask_hits += 1
            if price not in prices:
                prices[price] = {}
            prices[price]["type"] = "VOLUME_BLEED_ASK"
            prices[price]["detail"] = (
                f"tape vol {ratio:.1f}× the max visible ask size at ${price:.4f}"
            )

        # ── Signal 3: Absorption ───────────────────────────────────────────
        absorption = self._detect_absorption(snapshots, tape_1m)
        if absorption:
            side_str, detail = absorption
            signals.append(f"ABSORPTION_{side_str}")
            score += 20
            if side_str == "BID":
                bid_hits += 1
            else:
                ask_hits += 1
            signals.append(detail)

        # ── Boost if multiple signals agree ───────────────────────────────
        if len(signals) >= 3:
            score += 10
        if bid_hits >= 2 and ask_hits == 0:
            score += 5   # all signals on same side → more conviction
        if ask_hits >= 2 and bid_hits == 0:
            score += 5

        score = min(score, 100)

        if score < _MIN_CONFIDENCE:
            return None

        # ── Determine dominant side ────────────────────────────────────────
        if bid_hits > ask_hits:
            side = "BID"
            summary = ("Hidden BID (iceberg buyer) detected — "
                       "large buyer hiding size, likely absorbing supply")
        elif ask_hits > bid_hits:
            side = "ASK"
            summary = ("Hidden ASK (iceberg seller) detected — "
                       "large seller hiding size, likely distributing into strength")
        else:
            side = "BOTH"
            summary = "Iceberg activity on both sides — institutional two-way flow"

        return {
            "symbol":     symbol,
            "side":       side,
            "confidence": score,
            "signals":    signals,
            "prices":     prices,
            "summary":    summary,
            "timestamp":  datetime.now(),
        }

    # ──────────────────────────────────────────────────────────────────────────
    # Internal algorithms
    # ──────────────────────────────────────────────────────────────────────────

    def _detect_refresh(self, snapshots):
        """
        Look for prices where displayed size drops then resets (replenishment).

        A "refresh" = size at price T[n] is significantly lower than T[n-1]
        BUT then recovers to >= 80% of T[n-1] by T[n+1] or T[n+2].
        We count how many such refresh cycles occur per price.
        """
        recent = list(snapshots)[-_REFRESH_WINDOW:]
        refresh_bids = defaultdict(int)
        refresh_asks = defaultdict(int)

        # Walk forward; for each price track (prev_size, dropped)
        bid_state = {}   # price -> (prev_size, was_low)
        ask_state = {}

        for snap in recent:
            for price, size in snap["bids"].items():
                prev, was_low = bid_state.get(price, (size, False))
                if not was_low and prev > 100 and size < prev * 0.5:
                    bid_state[price] = (prev, True)   # dropped
                elif was_low and size >= prev * _REFRESH_RESET_RATIO:
                    refresh_bids[price] += 1           # refreshed!
                    bid_state[price] = (size, False)
                else:
                    bid_state[price] = (size, False)

            for price, size in snap["asks"].items():
                prev, was_low = ask_state.get(price, (size, False))
                if not was_low and prev > 100 and size < prev * 0.5:
                    ask_state[price] = (prev, True)
                elif was_low and size >= prev * _REFRESH_RESET_RATIO:
                    refresh_asks[price] += 1
                    ask_state[price] = (size, False)
                else:
                    ask_state[price] = (size, False)

        # Only report prices with ≥2 refresh cycles
        return (
            {p: c for p, c in refresh_bids.items() if c >= 2},
            {p: c for p, c in refresh_asks.items() if c >= 2},
        )

    def _detect_volume_bleed(self, symbol):
        """
        Flag prices where tape volume exceeds displayed size by a large ratio.
        """
        sym = symbol.upper()
        stats = self._price_stats.get(sym, {})
        bleed_bids = {}
        bleed_asks = {}

        for price, data in stats.items():
            tape_vol = data["tape_volume"]
            max_bid  = data["max_displayed_bid"]
            max_ask  = data["max_displayed_ask"]

            if max_bid > 0 and tape_vol > max_bid * _VOLUME_BLEED_RATIO:
                bleed_bids[price] = tape_vol / max_bid
            if max_ask > 0 and tape_vol > max_ask * _VOLUME_BLEED_RATIO:
                bleed_asks[price] = tape_vol / max_ask

        return bleed_bids, bleed_asks

    def _detect_absorption(self, _snapshots, tape_1m):
        """
        Detect price absorption: strong one-sided tape but price barely moved.
        """
        if not tape_1m:
            return None

        vol_imb  = tape_1m.get("volume_imbalance", 0)
        t_high   = tape_1m.get("high", 0)
        t_low    = tape_1m.get("low", 0)
        t_last   = tape_1m.get("last", 0)

        if not t_last or not t_high or not t_low:
            return None

        # Price range as % of last price
        price_move_pct = ((t_high - t_low) / t_last * 100) if t_last > 0 else 999

        # Strong buying but price stuck → hidden ask absorbing
        if vol_imb > _ABSORPTION_IMB and price_move_pct < _ABSORPTION_MOVE_PCT:
            return ("ASK",
                    f"tape {vol_imb:+.0%} buy pressure but price moved only {price_move_pct:.3f}% "
                    f"— hidden ASK absorbing demand")

        # Strong selling but price stuck → hidden bid absorbing
        if vol_imb < -_ABSORPTION_IMB and price_move_pct < _ABSORPTION_MOVE_PCT:
            return ("BID",
                    f"tape {vol_imb:+.0%} sell pressure but price moved only {price_move_pct:.3f}% "
                    f"— hidden BID absorbing supply")

        return None
