"""
Web Dashboard Server

Serves a live browser-based trading dashboard at http://localhost:5000
Data is updated by the bot's signal-checking loop and delivered to
the browser via a lightweight JSON polling API.

Usage:
    dashboard = DashboardServer()
    dashboard.start()               # opens http://127.0.0.1:5000/
    dashboard.update_symbol(...)    # called each scan cycle
    dashboard.add_signal(...)       # called when a new signal fires
"""

import copy
import logging
import os
import threading
from datetime import datetime

from flask import Flask, jsonify, render_template

# Suppress Flask's noisy request-per-line log; keep ERROR-level messages
logging.getLogger("werkzeug").setLevel(logging.ERROR)


class DashboardServer:
    """Lightweight Flask server that exposes live bot metrics to a browser."""

    # How many signals to keep in the alerts panel
    MAX_SIGNALS = 50
    # Minimum seconds between duplicate symbol+type alerts
    SIGNAL_DEDUPE_SECS = 30

    def __init__(self, host: str = "127.0.0.1", port: int = 5000):
        self.host = host
        self.port = port
        self._lock = threading.Lock()
        self._data: dict = {
            "timestamp": None,
            "symbols": {},
            "signals": [],
            "mode": "WATCHLIST",
            "analysis": {"iceberg": None, "stack": None, "cvd_div": None},
            "market_bias": {"bullish": 0, "bearish": 0, "neutral": 0},
            "trade_stats": None,
            "bookmap_depth": None,
            "volume_profile": None,
        }
        # Track last time each (symbol, type) pair was added as a signal
        self._last_signal_time: dict = {}
        self._app = self._build_app()
        self._thread: threading.Thread | None = None

    # ── Public API (called by the bot) ────────────────────────────────────────

    def update_symbol(self, symbol: str, metrics: dict) -> None:
        """Store the latest scan-cycle metrics for one symbol."""
        with self._lock:
            self._data["symbols"][symbol] = {
                **metrics,
                "symbol": symbol,
                "updated": datetime.now().strftime("%H:%M:%S"),
            }
            self._data["timestamp"] = datetime.now().strftime("%H:%M:%S")

    def add_signal(self, signal: dict) -> None:
        """
        Append a signal alert to the alerts panel.
        Duplicate symbol+type pairs are suppressed for SIGNAL_DEDUPE_SECS seconds.
        """
        key = (signal.get("symbol", ""), signal.get("type", ""))
        now = datetime.now().timestamp()

        with self._lock:
            last = self._last_signal_time.get(key, 0)
            if now - last < self.SIGNAL_DEDUPE_SECS:
                return  # duplicate — skip

            self._last_signal_time[key] = now
            entry = {**signal, "time": datetime.now().strftime("%H:%M:%S")}
            self._data["signals"].insert(0, entry)
            self._data["signals"] = self._data["signals"][: self.MAX_SIGNALS]

    def update_analysis(
        self,
        iceberg: dict | None = None,
        stack: dict | None = None,
        cvd_div: dict | None = None,
    ) -> None:
        """Replace the centre-panel analysis boxes (one per signal type)."""
        with self._lock:
            if iceberg is not None:
                self._data["analysis"]["iceberg"] = iceberg
            if stack is not None:
                self._data["analysis"]["stack"] = stack
            if cvd_div is not None:
                self._data["analysis"]["cvd_div"] = cvd_div

    def clear_analysis(self) -> None:
        """Reset all analysis boxes (call at the start of each scan cycle)."""
        with self._lock:
            self._data["analysis"] = {"iceberg": None, "stack": None, "cvd_div": None}

    def update_bookmap_depth(self, data: dict | None) -> None:
        """Push L2 depth ladder + heat scores for the Bookmap Depth panel."""
        with self._lock:
            self._data["bookmap_depth"] = data

    def update_volume_profile(self, data: dict | None) -> None:
        """Push Price Level Volume Profile data for the VP panel."""
        with self._lock:
            self._data["volume_profile"] = data

    def update_market_bias(self, bullish: int, bearish: int, neutral: int) -> None:
        """Update the tape-bias counts shown in the centre panel."""
        with self._lock:
            self._data["market_bias"] = {
                "bullish": bullish,
                "bearish": bearish,
                "neutral": neutral,
            }

    def update_trade_stats(self, stats: dict) -> None:
        """Push paper/live trade statistics to the centre panel."""
        with self._lock:
            self._data["trade_stats"] = stats

    def set_mode(self, mode: str) -> None:
        """Update the mode label shown in the dashboard header."""
        with self._lock:
            self._data["mode"] = mode

    def clear_symbols(self) -> None:
        """Remove all symbol rows (e.g. after a watchlist rescan)."""
        with self._lock:
            self._data["symbols"] = {}

    # ── Flask application ──────────────────────────────────────────────────────

    def _build_app(self) -> Flask:
        template_dir = os.path.join(os.path.dirname(__file__), "..", "templates")
        app = Flask(__name__, template_folder=template_dir)

        @app.route("/")
        def index():
            return render_template("dashboard.html")

        @app.route("/api/data")
        def api_data():
            with self._lock:
                return jsonify(copy.deepcopy(self._data))

        return app

    # ── Lifecycle ──────────────────────────────────────────────────────────────

    def start(self) -> None:
        """Start the Flask server in a daemon background thread (idempotent)."""
        if self._thread and self._thread.is_alive():
            return

        def _run():
            try:
                self._app.run(
                    host=self.host,
                    port=self.port,
                    debug=False,
                    use_reloader=False,
                )
            except OSError as exc:
                print(f"[DASHBOARD] ⚠️  Could not start on port {self.port}: {exc}")
                print("[DASHBOARD]    Try a different port: DashboardServer(port=5001)")

        self._thread = threading.Thread(target=_run, daemon=True, name="DashboardServer")
        self._thread.start()
        # Give the server a moment to bind before printing the URL
        threading.Event().wait(0.3)
        print(f"[DASHBOARD] 🌐 Live dashboard → http://{self.host}:{self.port}/  (open in your browser)")
