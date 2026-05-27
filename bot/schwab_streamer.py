"""
Schwab WebSocket Streamer

Manages a single persistent WebSocket connection to the Schwab Streaming API.
Multiple services (Level 2, Time & Sales, etc.) share this one connection.
Includes automatic reconnection with exponential back-off and heartbeat pings
to keep the connection alive.
"""

import json
import ssl
import time
import threading
import requests
import websocket

_PING_INTERVAL = 25   # seconds between keepalive pings
_PING_TIMEOUT  = 10   # seconds to wait for pong before declaring dead
_MAX_RETRIES   = 10   # max reconnect attempts before giving up
_BASE_DELAY    = 2    # initial reconnect delay (doubles each attempt, max 60s)


class SchwabStreamer:
    """
    Shared WebSocket connection to the Schwab Streaming API.

    The Schwab streamer is a single WebSocket session per account.
    All streaming services (NASDAQ_BOOK, LISTED_BOOK, TIMESALE_EQUITY, etc.)
    are multiplexed over this one connection.

    Automatically reconnects on drop and replays all active subscriptions.
    """

    _PREFS_URL = "https://api.schwabapi.com/trader/v1/userPreference"

    def __init__(self, auth_manager):
        self.auth_manager = auth_manager

        self._ws = None
        self._thread = None
        self._connected = False
        self._logged_in = False
        self._should_run = False
        self._request_id = 0
        self._lock = threading.Lock()
        self._login_event = threading.Event()

        # service name -> callable(entry)
        self._handlers = {}
        # service name -> callable() called when service returns code 11
        self._fallback_handlers = {}

        # Active subscriptions to replay after reconnect:
        # { service: {'symbols': set(), 'fields': list|None} }
        self._active_subs = {}

        self._streamer_info = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def register_handler(self, service, handler):
        """Register a callback to receive streaming data for a service."""
        self._handlers[service] = handler

    def register_fallback(self, service, handler):
        """Register a zero-arg callable invoked when service returns code 11 (unavailable)."""
        self._fallback_handlers[service] = handler

    def start(self):
        """
        Fetch streamer preferences and open the WebSocket in a daemon thread.

        Blocks until the login handshake completes (up to 10 seconds).

        Returns:
            bool: True if login succeeded, False otherwise.
        """
        self._streamer_info = self._fetch_streamer_info()
        if not self._streamer_info:
            print("[STREAMER] Cannot start: failed to retrieve streamer info")
            return False

        if not self._streamer_info.get("streamerSocketUrl"):
            print("[STREAMER] No streamerSocketUrl in user preferences")
            return False

        self._should_run = True
        self._login_event.clear()

        self._thread = threading.Thread(
            target=self._reconnect_loop, daemon=True, name="SchwabStreamer"
        )
        self._thread.start()

        # Wait for first login confirmation (up to 10 s)
        if not self._login_event.wait(timeout=10):
            print("[STREAMER] ✗ Login timed out")
            self._should_run = False
            return False

        return True

    @property
    def is_connected(self):
        """True when the WebSocket is logged in and ready to stream."""
        return self._logged_in

    def stop(self):
        """Close the WebSocket connection cleanly."""
        self._should_run = False
        if self._ws:
            self._ws.close()
        self._connected = False
        self._logged_in = False
        print("[STREAMER] Disconnected")

    def subscribe(self, service, symbols, fields=None):
        """
        Subscribe to a Schwab streaming service for a list of symbols.

        Queues automatically if called before login. Tracked so the
        subscription is replayed transparently after a reconnect.

        Args:
            service: Service name, e.g. 'NASDAQ_BOOK', 'TIMESALE_EQUITY'
            symbols: List of uppercase ticker symbols
            fields: Optional list of integer field IDs to request
        """
        syms = [s.upper() for s in symbols]

        # Track for reconnect replay
        with self._lock:
            if service not in self._active_subs:
                self._active_subs[service] = {"symbols": set(), "fields": fields}
            self._active_subs[service]["symbols"].update(syms)
            if fields is not None:
                self._active_subs[service]["fields"] = fields

        # Only build/send the request if the streamer is fully started (_streamer_info
        # is populated by start()). If called before start(), the subscription is
        # already recorded in _active_subs above and will be replayed after login.
        if not self._streamer_info:
            print(f"[STREAMER] SUBS queued (streamer not started yet): {service} keys={','.join(syms)}")
            return

        params = {"keys": ",".join(syms)}
        if fields is not None:
            params["fields"] = ",".join(str(f) for f in fields)

        msg = self._build_request(service, "SUBS", params)

        if self._logged_in and self._ws:
            self._ws.send(json.dumps(msg))
        else:
            print(f"[STREAMER] SUBS queued (not yet logged in): {service} keys={params['keys']}")

    def unsubscribe(self, service, symbols):
        """
        Unsubscribe from a streaming service for a list of symbols.

        Args:
            service: Service name
            symbols: List of uppercase ticker symbols
        """
        syms = [s.upper() for s in symbols]

        with self._lock:
            if service in self._active_subs:
                self._active_subs[service]["symbols"].difference_update(syms)

        if not self._logged_in or not self._ws:
            return

        params = {"keys": ",".join(syms)}
        msg = self._build_request(service, "UNSUBS", params)
        self._ws.send(json.dumps(msg))

    # ------------------------------------------------------------------
    # Reconnect loop
    # ------------------------------------------------------------------

    def _reconnect_loop(self):
        """Daemon thread: connect, run, reconnect on drop with back-off."""
        delay = _BASE_DELAY
        attempt = 0

        while self._should_run and attempt <= _MAX_RETRIES:
            if attempt > 0:
                print(f"[STREAMER] Reconnecting in {delay}s (attempt {attempt}/{_MAX_RETRIES})...")
                time.sleep(delay)
                delay = min(delay * 2, 60)

                # Refresh streamer info (token may have been refreshed)
                self._streamer_info = self._fetch_streamer_info()
                if not self._streamer_info:
                    print("[STREAMER] Cannot reconnect: failed to retrieve streamer info")
                    break

            url = self._streamer_info.get("streamerSocketUrl", "")
            self._ws = websocket.WebSocketApp(
                url,
                on_open=self._on_open,
                on_message=self._on_message,
                on_error=self._on_error,
                on_close=self._on_close,
            )

            # run_forever blocks until the connection closes.
            # ping_interval keeps the TCP connection alive.
            # sslopt disables cert verification for Schwab's self-signed chain.
            self._ws.run_forever(
                ping_interval=_PING_INTERVAL,
                ping_timeout=_PING_TIMEOUT,
                sslopt={
                    "cert_reqs": ssl.CERT_NONE,
                    "check_hostname": False,
                },
            )

            if not self._should_run:
                break

            self._logged_in = False
            attempt += 1

        if attempt > _MAX_RETRIES:
            print("[STREAMER] ✗ Max reconnect attempts reached — giving up")

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _fetch_streamer_info(self):
        token = self.auth_manager.get_access_token()
        if not token:
            print("[STREAMER] No access token available")
            return None

        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        }
        try:
            resp = requests.get(self._PREFS_URL, headers=headers, timeout=10)
            if resp.status_code == 200:
                info_list = resp.json().get("streamerInfo", [])
                if info_list:
                    return info_list[0]
                print("[STREAMER] Empty streamerInfo in user preferences")
            else:
                print(f"[STREAMER] Failed to get user preferences: HTTP {resp.status_code}")
        except (requests.exceptions.RequestException, ValueError, KeyError) as exc:
            print(f"[STREAMER] Error fetching streamer info: {exc}")
        return None

    def _next_request_id(self):
        with self._lock:
            self._request_id += 1
            return str(self._request_id)

    def _build_request(self, service, command, parameters):
        info = self._streamer_info
        return {
            "requests": [
                {
                    "service": service,
                    "requestid": self._next_request_id(),
                    "command": command,
                    "SchwabClientCustomerId": info["schwabClientCustomerId"],
                    "SchwabClientCorrelId": info["schwabClientCorrelId"],
                    "parameters": parameters,
                }
            ]
        }

    def _replay_subscriptions(self, ws):
        """Re-send all active subscriptions after a (re)login."""
        with self._lock:
            subs_snapshot = {
                svc: {"symbols": set(info["symbols"]), "fields": info["fields"]}
                for svc, info in self._active_subs.items()
            }

        if not subs_snapshot:
            print("[STREAMER] No active subscriptions to replay")
            return

        for service, info in subs_snapshot.items():
            if not info["symbols"]:
                continue
            params = {"keys": ",".join(info["symbols"])}
            if info["fields"] is not None:
                params["fields"] = ",".join(str(f) for f in info["fields"])
            msg = self._build_request(service, "SUBS", params)
            ws.send(json.dumps(msg))
            print(f"[STREAMER] Replayed SUBS: {service} keys={params['keys']} fields={params.get('fields','all')}")

    # ------------------------------------------------------------------
    # WebSocket event handlers
    # ------------------------------------------------------------------

    def _on_open(self, ws):
        self._connected = True
        print("[STREAMER] WebSocket connected — sending login...")

        token = self.auth_manager.get_access_token()
        info = self._streamer_info

        login_msg = {
            "requests": [
                {
                    "service": "ADMIN",
                    "requestid": "0",
                    "command": "LOGIN",
                    "SchwabClientCustomerId": info["schwabClientCustomerId"],
                    "SchwabClientCorrelId": info["schwabClientCorrelId"],
                    "parameters": {
                        "Authorization": token,
                        "SchwabClientChannel": info["schwabClientChannel"],
                        "SchwabClientFunctionId": info["schwabClientFunctionId"],
                    },
                }
            ]
        }
        ws.send(json.dumps(login_msg))

    def _on_message(self, ws, message):
        try:
            data = json.loads(message)
        except (json.JSONDecodeError, ValueError):
            return

        # Handle admin responses (login, heartbeat, etc.)
        for resp in data.get("response", []):
            service = resp.get("service", "")
            command = resp.get("command", "")
            content = resp.get("content", {})
            code = content.get("code", -1)

            if service == "ADMIN" and command == "LOGIN":
                if code == 0:
                    self._logged_in = True
                    self._login_event.set()
                    print("[STREAMER] ✓ Logged in to Schwab Streamer")
                    # Replay all active subscriptions (handles reconnects too)
                    self._replay_subscriptions(ws)
                else:
                    msg_text = content.get("msg", "unknown error")
                    print(f"[STREAMER] ✗ Login failed (code {code}): {msg_text}")
                    print(f"[STREAMER]   Full response: {resp}")
            else:
                # Log any non-zero response codes so subscription errors are visible
                if code != 0:
                    msg_text = content.get("msg", "")
                    print(f"[STREAMER] ⚠ {service}/{command} response code {code}: {msg_text}")
                    # Code 11 = service not available on this account tier.
                    # Notify any registered fallback handler (e.g. T&S -> QUOTE).
                    if code == 11 and command == "SUBS":
                        fallback = self._fallback_handlers.get(service)
                        if fallback:
                            threading.Thread(target=fallback, daemon=True).start()
                        # Remove from active subs so reconnects don't keep retrying it
                        with self._lock:
                            self._active_subs.pop(service, None)
        # Dispatch streaming data to registered handlers
        for entry in data.get("data", []):
            service = entry.get("service")

            handler = self._handlers.get(service)
            if handler:
                try:
                    handler(entry)
                except (TypeError, ValueError, KeyError) as exc:
                    print(f"[STREAMER] Handler error for {service}: {exc}")

    def _on_error(self, _ws, error):
        print(f"[STREAMER] WebSocket error: {error}")

    def _on_close(self, _ws, close_status_code=None, close_msg=None):
        self._connected = False
        self._logged_in = False
        status = close_status_code or "?"
        msg = close_msg or ""
        print(f"[STREAMER] Connection closed (code {status}) {msg}".rstrip())

