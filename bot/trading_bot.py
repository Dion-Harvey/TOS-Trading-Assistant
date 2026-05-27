"""
ThinkOrSwim Day Trading Bot

This bot connects to the Charles Schwab API to monitor stock prices,
execute trading strategies, and manage positions.
"""

import time
import requests
from datetime import datetime
try:
    import pytz
except ImportError:
    print("⚠️  Warning: pytz not installed. Install with: pip install pytz")
    pytz = None
from .schwab_streamer import SchwabStreamer
from .level2_manager import Level2Manager
from .time_and_sales import TimeAndSalesManager
from .stock_scanner import StockScanner
from .premarket_monitor import PreMarketMonitor
from .price_level_analyzer import PriceLevelAnalyzer
from .range_trader import RangeTrader
from .gapper_momentum import GapperMomentumScalper
from .auto_trader import AutoTrader
from .iceberg_detector import IcebergDetector
from .cvd_tracker import CVDTracker
from .bookmap_analyzer import BookmapAnalyzer
from .dashboard import DashboardServer


class TradingBot:
    """Main trading bot class"""
    
    def __init__(self, auth_manager, account_hash):
        """
        Initialize the trading bot
        
        Args:
            auth_manager: Authenticated AuthenticationManager instance
            account_hash: Your Schwab account hash ID
        """
        self.auth_manager = auth_manager
        self.account_hash = account_hash
        self.base_url = "https://api.schwabapi.com/trader/v1"
        
        # Shared WebSocket streamer (single connection for all streaming services)
        self.streamer = SchwabStreamer(auth_manager)

        # Level 2 and Time & Sales managers (use the shared streamer)
        self.level2 = Level2Manager(auth_manager, self.streamer)
        self.tape = TimeAndSalesManager(auth_manager, self.streamer)
        self.scanner = StockScanner(auth_manager)
        self.gapper_scanner = GapperMomentumScalper(auth_manager)
        self.auto_trader = AutoTrader(auth_manager, account_hash, self.gapper_scanner, self.tape)
        self.premarket = PreMarketMonitor(self, self.level2, self.tape, self.gapper_scanner, self.auto_trader)
        self.price_analyzer = PriceLevelAnalyzer(tick_size=0.01)
        self.range_trader = RangeTrader(min_consolidation_time=5)
        self.iceberg = IcebergDetector()
        self.cvd = CVDTracker(bar_minutes=1, history_bars=60)
        self.bookmap = BookmapAnalyzer()
        self.dashboard = DashboardServer()
        self.dashboard.start()  # start immediately so the URL is live during mode selection

        # Bot state
        self.running = False
        self.positions = {}
        self.watchlist = []
        self.use_level2 = True
        self.use_tape = True
        self.auto_scan = True  # Automatically scan for stocks at start
        self.premarket_monitoring = True  # Enable pre-market monitoring
        self.gapper_mode = False  # Enable gapper momentum scalping mode
        self.auto_trading_mode = False  # Enable automatic trade execution
        
        # Pre-signal tracking for live trading
        self.pre_signals_sent = {}  # Track which stocks have pre-signal alerts
        
    def start(self):
        """Start the trading bot"""
        print("=" * 80)
        print("THINKORSWIM DAY TRADING BOT")
        print("=" * 80)
        print(f"Started at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("-" * 80)

        # Connect to the Schwab Streaming WebSocket before anything else
        print("\n[BOT] 🔌 Connecting to Schwab Streaming API...")
        if not self.streamer.start():
            print("[BOT] ✗ Could not connect to Schwab Streamer. Exiting.")
            return
        # Subscriptions are replayed automatically by the streamer after login.
        
        # Wait until 15 minutes before market open (9:15 AM ET) for data collection
        if self.gapper_mode or self.auto_scan:
            self._wait_until_premarket_data_collection()
        
        # Auto-scan for top stocks if enabled
        if self.auto_scan:
            print("\n[BOT] 📊 Starting data collection and stock scanning...")
            print("[BOT] Accumulating Level 2 and Time & Sales data...")
            
            # Give it a moment to start collecting data
            time.sleep(2)
            
            top_stocks = self.scanner.scan_market()
            
            # Clear watchlist and add top 3 stocks
            self.watchlist = []
            for stock in top_stocks:
                self.add_to_watchlist(stock['symbol'])
            
            if not top_stocks:
                print("\n⚠️  No stocks found matching criteria. Using default watchlist.")
                self.add_to_watchlist('SPY')
                self.add_to_watchlist('QQQ')
        
        # Start live monitoring and data accumulation
        print("\n[BOT] 🔔 Starting live monitoring mode")
        print("[BOT] 📈 Collecting Level 2 (Order Book) data...")
        print("[BOT] 📉 Collecting Time & Sales (Tape) data...")
        print("[BOT] ⏰ Ready for market open at 9:30 AM ET")
        self.running = True
        
        # Rescan counter for gapper mode
        rescan_counter = 0
        rescan_interval = 36  # Rescan every 36 iterations (3 minutes at 5 sec interval)
        
        # Main bot loop
        while self.running:
            try:
                # Refresh positions
                self.update_positions()
                
                # Check for trading signals
                self.check_for_signals()
                
                # Monitor existing positions
                self.monitor_positions()
                
                # Dynamic rescanning in gapper mode
                if self.gapper_mode:
                    rescan_counter += 1
                    if rescan_counter >= rescan_interval:
                        rescan_counter = 0
                        # Rescan and update watchlist
                        updates = self.gapper_scanner.rescan_and_update_watchlist(max_new_stocks=10)
                        
                        # Remove dead momentum stocks
                        for symbol in updates['remove']:
                            if symbol in self.watchlist:
                                self.watchlist.remove(symbol)
                                print(f"[BOT] 🗑️  Removed {symbol} from watchlist")
                        
                        # Add new gappers (updates['add'] now contains gapper_data objects)
                        for gapper_data in updates['add']:
                            symbol = gapper_data['symbol']
                            if symbol not in self.watchlist:
                                self.add_to_watchlist(symbol)
                                print(f"[BOT] ➕ Added {symbol} to watchlist")
                        
                        print(f"[BOT] 📊 Watchlist: {len(self.watchlist)} stocks active")
                
                # Wait before next iteration
                time.sleep(5)  # 5 second scan interval
                
                # If in auto trading mode, monitor active position
                if self.auto_trading_mode and self.auto_trader.active_position:
                    self.auto_trader.monitor_position()
                
            except KeyboardInterrupt:
                print("\n[BOT] Stopping bot...")
                self.stop()
            except Exception as e:
                print(f"[BOT] Error in main loop: {e}")
                time.sleep(10)
    
    def stop(self):
        """Stop the trading bot"""
        self.running = False
        self.premarket.stop_monitoring()
        self.streamer.stop()
        print("\n" + "=" * 80)
        print("BOT STOPPED")
        print("=" * 80)
    
    def update_positions(self):
        """Fetch current positions from the account"""
        try:
            token = self.auth_manager.get_access_token()
            if not token:
                return
            
            headers = {
                'Authorization': f'Bearer {token}',
                'Accept': 'application/json'
            }
            
            # Get account positions - use correct Schwab API endpoint
            url = f"{self.base_url}/accounts/{self.account_hash}"
            params = {'fields': 'positions'}
            response = requests.get(url, headers=headers, params=params, timeout=10)
            
            if response.status_code == 200:
                account_data = response.json()
                # Extract positions from account data
                if 'securitiesAccount' in account_data and 'positions' in account_data['securitiesAccount']:
                    positions_data = account_data['securitiesAccount']['positions']
                    self.positions = self._process_positions(positions_data)
                    if self.positions:
                        print(f"[BOT] ✓ Monitoring {len(self.positions)} position(s)")
                else:
                    self.positions = {}
            elif response.status_code == 404:
                # Account exists but no positions - this is normal
                self.positions = {}
            else:
                # Only log actual errors, not empty positions
                pass
                
        except Exception as e:
            # Silently handle - don't spam console
            pass
    
    def check_for_signals(self):
        """Check watchlist for trading signals using Time & Sales data with dashboard view"""
        # Use gapper momentum signals if in gapper mode
        if self.gapper_mode:
            self.dashboard.set_mode('GAPPER')
            self.check_gapper_momentum_signals()
            return

        self.dashboard.set_mode('WATCHLIST')

        # Clear screen and show dashboard header
        print("\n" + "="*100)
        print(f"📊 WATCHLIST DASHBOARD - {datetime.now().strftime('%H:%M:%S')}")
        print("="*100)
        
        # Store signals for detailed display
        signals_to_show = []
        # Store current prices for each symbol
        current_prices = {}

        # ── Analysis tracking (centre panel) ────────────────────────────
        latest_iceberg: dict | None = None  # highest-confidence iceberg this cycle
        latest_stack:   dict | None = None  # largest stacked imbalance this cycle
        latest_cvd_div: dict | None = None  # most recent CVD divergence this cycle
        bullish_sym = bearish_sym = neutral_sym = 0
        self.dashboard.clear_analysis()
        # Bookmap depth panel: symbol with highest accumulated heat score
        best_bm_sym: str | None = None
        best_bm_heat: float = 0.0
        best_bm_book: dict | None = None
        # Volume profile panel: symbol with most total traded volume
        best_vp_sym: str | None = None
        best_vp_vol: int = 0
        
        for symbol in self.watchlist:
            try:
                # Get quote data
                quote = self.get_quote(symbol)
                if not quote:
                    print(f"{symbol:6} | ⚠️  Could not get quote data")
                    continue
                
                price = quote.get('lastPrice', 0)
                volume = quote.get('totalVolume', 0)
                change_pct = quote.get('netPercentChangeInDouble', 0)
                
                # Store current price for later use
                current_prices[symbol] = price
                
                # Get Time & Sales data for multiple timeframes
                tape_1m = None
                tape_2m = None
                tape_5m = None

                if self.use_tape:
                    try:
                        tape_1m = self.tape.analyze_tape(symbol, window_minutes=1)
                        tape_2m = self.tape.analyze_tape(symbol, window_minutes=2)
                        tape_5m = self.tape.analyze_tape(symbol, window_minutes=5)

                        # Update price level analyzer with tick data
                        if symbol in self.tape.trade_history:
                            trades = list(self.tape.trade_history[symbol])
                            self.price_analyzer.update_from_trades(symbol, trades)
                            self.iceberg.update_from_tape(symbol, trades)
                            # ── Bookmap: feed CVD tracker ─────────────────
                            self.cvd.update(symbol, trades)
                    except Exception as e:
                        pass
                
                # ── L2 data ──────────────────────────────────────────────
                order_book = self.level2.get_level2_data(symbol) if self.use_level2 else None
                best_bid = best_ask = spread = l2_imb = None
                bid_vol = ask_vol = 0
                if order_book and order_book.get('bids') and order_book.get('asks'):
                    best_bid  = order_book['bids'][0]['price']
                    bid_vol   = order_book['bids'][0]['size']
                    best_ask  = order_book['asks'][0]['price']
                    ask_vol   = order_book['asks'][0]['size']
                    spread    = best_ask - best_bid
                    l2_imb    = order_book.get('imbalance', 0)
                    self.price_analyzer.update_from_order_book(symbol, order_book)
                    self.iceberg.update_max_displayed(symbol, order_book)
                    # ── Bookmap: update heatmap + prepare analysis ────────
                    self.bookmap.update_book(symbol, order_book)
                    # Track symbol with highest heat for bookmap depth panel
                    _hs = self.bookmap.get_heat_scores(symbol, top_n=1)
                    _sh = _hs[0][1] if _hs else 0.0
                    if _sh > best_bm_heat:
                        best_bm_heat = _sh
                        best_bm_sym = symbol
                        best_bm_book = order_book

                # ── Tape signal logic ─────────────────────────────────────
                imb_1m = tape_1m.get('volume_imbalance', 0) if tape_1m else None
                imb_2m = tape_2m.get('volume_imbalance', 0) if tape_2m else None
                imb_5m = tape_5m.get('volume_imbalance', 0) if tape_5m else None

                def fmt_imb(imb):
                    if imb is None:
                        return "  -- "
                    if imb > 0.5:
                        return f"🟢{imb:+.0%}"
                    if imb < -0.5:
                        return f"🔴{imb:+.0%}"
                    return f"⚪{imb:+.0%}"

                avail = [i for i in [imb_1m, imb_2m, imb_5m] if i is not None]
                buy_count  = sum(1 for i in avail if i > 0.5)
                sell_count = sum(1 for i in avail if i < -0.5)
                if not avail:
                    signal_strength = "⏳ Waiting"
                elif buy_count == len(avail):
                    signal_strength = "✅ STRONG BUY"
                elif buy_count >= 2:
                    signal_strength = "🟢 BUY BIAS"
                elif sell_count >= 2:
                    signal_strength = "⚪ NO SIGNAL"
                else:
                    signal_strength = "⚪ WAITING"

                status = signal_strength
                if tape_1m:
                    dummy_l2 = {'bid_volume': 0, 'ask_volume': 1, 'imbalance': 0}
                    pre_signal = self._detect_pre_signal(symbol, dummy_l2, tape_1m)
                    signal     = self._evaluate_strategy(symbol, quote, None, tape_1m)
                    if signal == 'BUY' and buy_count >= 2:
                        status = "🚨 FULL BUY"
                        signals_to_show.append({'symbol': symbol, 'type': 'BUY', 'price': price,
                                                'tape': tape_1m, 'tf_data': {'1m': tape_1m, '2m': tape_2m, '5m': tape_5m}})
                    elif pre_signal and pre_signal['type'] == 'BUY' and symbol not in self.pre_signals_sent:
                        status = "🟡 PRE-BUY"
                        signals_to_show.append({'symbol': symbol, 'type': 'PRE-BUY', 'price': price,
                                                'tape': tape_1m, 'confidence': pre_signal['confidence'],
                                                'tf_data': {'1m': tape_1m, '2m': tape_2m, '5m': tape_5m}})
                        self.pre_signals_sent[symbol] = pre_signal
                    if signal in ['BUY', 'SELL'] and symbol in self.pre_signals_sent:
                        del self.pre_signals_sent[symbol]

                # ── Iceberg detection ─────────────────────────────────────
                iceberg_result = None
                try:
                    snapshots = self.level2.get_snapshot_history(symbol)
                    iceberg_result = self.iceberg.detect(
                        symbol, snapshots, tape_1m, tape_5m
                    )
                    if iceberg_result:
                        signals_to_show.append({
                            'symbol': symbol, 'type': 'ICEBERG',
                            'price': price, 'tape': tape_1m,
                            'iceberg': iceberg_result,
                            'tf_data': {'1m': tape_1m, '2m': tape_2m, '5m': tape_5m},
                        })
                        # Keep highest-confidence iceberg for centre panel
                        if (latest_iceberg is None or
                                iceberg_result.get('confidence', 0) >
                                latest_iceberg.get('confidence', 0)):
                            latest_iceberg = {
                                'symbol': symbol, 'price': price,
                                **iceberg_result,
                            }
                except Exception:
                    pass

                # ── Bookmap signals ───────────────────────────────────────
                bm_tags = []
                if order_book:
                    try:
                        # Stacked imbalances
                        stack = self.bookmap.detect_stacked_imbalances(symbol, order_book)
                        if stack:
                            bm_tags.append(
                                f"📚{'SUP' if stack['side']=='BID' else 'RES'}"
                                f"×{stack['stack_count']}"
                            )
                            signals_to_show.append({
                                'symbol': symbol, 'type': 'STACK',
                                'price': price, 'tape': tape_1m,
                                'stack': stack,
                                'tf_data': {'1m': tape_1m, '2m': tape_2m, '5m': tape_5m},
                            })
                            # Keep largest stack for centre panel
                            if (latest_stack is None or
                                    stack.get('stack_count', 0) >
                                    latest_stack.get('stack_count', 0)):
                                latest_stack = {
                                    'symbol': symbol, 'price': price,
                                    **stack,
                                }

                        # Order walls
                        walls = self.bookmap.detect_order_walls(symbol, order_book, top_n=2)
                        for w in walls:
                            bm_tags.append(
                                f"🧱{'B' if w['side']=='BID' else 'A'}"
                                f"${w['price']:.2f}"
                            )

                        # Sweeps
                        if symbol in self.tape.trade_history:
                            recent_trades = list(self.tape.trade_history[symbol])[-200:]
                            sweep = self.bookmap.detect_sweep(symbol, recent_trades, order_book)
                            if sweep:
                                bm_tags.append(
                                    f"⚡{'↑' if sweep['side']=='BUY' else '↓'}"
                                    f"SWEEP×{sweep['levels_swept']}"
                                )
                                signals_to_show.append({
                                    'symbol': symbol, 'type': 'SWEEP',
                                    'price': price, 'tape': tape_1m,
                                    'sweep': sweep,
                                    'tf_data': {'1m': tape_1m, '2m': tape_2m, '5m': tape_5m},
                                })
                    except Exception:
                        pass

                # ── CVD divergence ────────────────────────────────────────
                cvd_div = None
                try:
                    cvd_div = self.cvd.detect_divergence(symbol, price, lookback_bars=10)
                    if cvd_div:
                        div_icon = "🔺" if cvd_div['type'] == 'BULLISH' else "🔻"
                        bm_tags.append(f"{div_icon}CVD-DIV")
                        signals_to_show.append({
                            'symbol': symbol, 'type': 'CVD_DIVERGENCE',
                            'price': price, 'tape': tape_1m,
                            'cvd_div': cvd_div,
                            'tf_data': {'1m': tape_1m, '2m': tape_2m, '5m': tape_5m},
                        })
                        # Always show the most recent CVD divergence
                        latest_cvd_div = {'symbol': symbol, 'price': price, **cvd_div}
                except Exception:
                    pass

                # ── Track symbol with most volume for volume profile panel ──
                try:
                    _poc = self.price_analyzer.get_poc(symbol)
                    if _poc and _poc['total_volume'] > best_vp_vol:
                        best_vp_vol = _poc['total_volume']
                        best_vp_sym = symbol
                except Exception:
                    pass

                # ── Single compact dashboard line ─────────────────────────
                vol_str = f"{volume/1000000:.1f}M" if volume >= 1000000 else f"{volume/1000:.0f}K"

                if best_bid is not None:
                    l2_str = f"Bid ${best_bid:.4f}x{bid_vol} Ask ${best_ask:.4f}x{ask_vol} Sprd ${spread:.4f}"
                else:
                    l2_str = "L2: waiting..."

                iceberg_tag = ""
                if iceberg_result:
                    side = iceberg_result['side']
                    conf = iceberg_result['confidence']
                    iceberg_tag = f" 🧊{side}({conf})"

                bm_str = "  ".join(bm_tags) if bm_tags else ""

                # CVD one-liner
                cvd_line = self.cvd.format_cvd_bar(symbol, bar_width=20)

                print(f"{symbol:6} | ${price:7.4f} | Vol: {vol_str:>6} | {l2_str:46} | "
                      f"1m:{fmt_imb(imb_1m):8} 2m:{fmt_imb(imb_2m):8} 5m:{fmt_imb(imb_5m):8} | "
                      f"{status}{iceberg_tag}")
                if cvd_line or bm_str:
                    print(f"       | {cvd_line}  {bm_str}")

                # ── Feed web dashboard ────────────────────────────────────
                self.dashboard.update_symbol(symbol, {
                    'price':      price,
                    'change_pct': change_pct,
                    'volume':     vol_str,
                    'best_bid':   best_bid,
                    'bid_vol':    bid_vol,
                    'best_ask':   best_ask,
                    'ask_vol':    ask_vol,
                    'spread':     spread,
                    'imb_1m':     imb_1m,
                    'imb_2m':     imb_2m,
                    'imb_5m':     imb_5m,
                    'signal':     status.replace('✅','').replace('🟢','').replace('🚨','')
                                        .replace('🟡','').replace('⚪','').replace('⏳','').strip(),
                    'signal_raw': status,
                    'iceberg':    iceberg_tag.strip(),
                    'bm_tags':    bm_tags,
                    'cvd':        cvd_line,
                })

                # ── Market bias tally ─────────────────────────────────────
                if buy_count >= 2:
                    bullish_sym += 1
                elif sell_count >= 2:
                    bearish_sym += 1
                else:
                    neutral_sym += 1

            except Exception as e:
                print(f"{symbol:6} | ❌ Error: {e}")

        # Push any new signals to the dashboard alerts panel
        for sig in signals_to_show:
            self.dashboard.add_signal({
                'symbol':  sig['symbol'],
                'type':    sig['type'],
                'price':   sig.get('price', 0),
                'summary': sig.get('iceberg', {}).get('summary', '')
                           if sig['type'] == 'ICEBERG' else '',
            })

        # Push centre-panel analysis and market bias
        self.dashboard.update_analysis(
            iceberg=latest_iceberg,
            stack=latest_stack,
            cvd_div=latest_cvd_div,
        )
        self.dashboard.update_market_bias(bullish_sym, bearish_sym, neutral_sym)

        # Push trade stats if auto-trading is active
        if self.auto_trading_mode:
            try:
                stats = self.auto_trader.get_paper_trading_summary()
                if stats:
                    self.dashboard.update_trade_stats(stats)
            except Exception:
                pass

        # ── Push Bookmap Depth panel ──────────────────────────────────────
        if best_bm_sym and best_bm_book:
            try:
                heat_list = self.bookmap.get_heat_scores(best_bm_sym, top_n=30)
                heat_map = dict(heat_list)
                max_heat = max(heat_map.values()) if heat_map else 1.0
                bids_bm = best_bm_book.get('bids', [])[:10]
                asks_bm = best_bm_book.get('asks', [])[:10]
                walls_bm = self.bookmap.detect_order_walls(best_bm_sym, best_bm_book, top_n=5)
                wall_px = {round(w['price'], 2) for w in walls_bm}
                best_bid_p = bids_bm[0]['price'] if bids_bm else None
                best_ask_p = asks_bm[0]['price'] if asks_bm else None
                ladder = []
                for a in reversed(asks_bm):
                    p = round(a['price'], 2)
                    ladder.append({
                        'price': p, 'bid_sz': 0, 'ask_sz': a['size'],
                        'heat': round(heat_map.get(p, 0) / max_heat, 3),
                        'is_ask': True,
                        'is_best_ask': best_ask_p is not None and p == round(best_ask_p, 2),
                        'is_wall': p in wall_px,
                    })
                for b in bids_bm:
                    p = round(b['price'], 2)
                    ladder.append({
                        'price': p, 'bid_sz': b['size'], 'ask_sz': 0,
                        'heat': round(heat_map.get(p, 0) / max_heat, 3),
                        'is_bid': True,
                        'is_best_bid': best_bid_p is not None and p == round(best_bid_p, 2),
                        'is_wall': p in wall_px,
                    })
                spread_bm = round(best_ask_p - best_bid_p, 4) if best_bid_p and best_ask_p else 0
                self.dashboard.update_bookmap_depth({
                    'symbol':    best_bm_sym,
                    'price':     current_prices.get(best_bm_sym, 0),
                    'spread':    spread_bm,
                    'imbalance': best_bm_book.get('imbalance', 0),
                    'bid_vol':   best_bm_book.get('bid_volume', 0),
                    'ask_vol':   best_bm_book.get('ask_volume', 0),
                    'walls':     [{'side': w['side'], 'price': w['price'],
                                   'size': w['size'], 'multiple': round(w['multiple'], 1)}
                                  for w in walls_bm],
                    'ladder':    ladder,
                })
            except Exception:
                self.dashboard.update_bookmap_depth(None)
        else:
            self.dashboard.update_bookmap_depth(None)

        # ── Push Volume Profile panel ──────────────────────────────────────
        if best_vp_sym:
            try:
                va = self.price_analyzer.get_value_area(best_vp_sym)
                vp_levels_raw = self.price_analyzer.get_volume_profile(best_vp_sym, top_n=14)
                if va and vp_levels_raw:
                    max_vol_vp = vp_levels_raw[0][1]['total_volume'] if vp_levels_raw else 1
                    poc_p = va['poc']
                    vah_p = va['vah']
                    val_p = va['val']
                    vp_levels = []
                    for lvl_p, lvl_d in sorted(vp_levels_raw, key=lambda x: x[0], reverse=True):
                        vp_levels.append({
                            'price':     lvl_p,
                            'total_vol': lvl_d['total_volume'],
                            'buy_vol':   lvl_d['buy_volume'],
                            'sell_vol':  lvl_d['sell_volume'],
                            'pct':       round(lvl_d['total_volume'] / max_vol_vp, 3),
                            'is_poc':    (lvl_p == poc_p),
                            'is_vah':    (lvl_p == vah_p),
                            'is_val':    (lvl_p == val_p),
                            'in_va':     (val_p <= lvl_p <= vah_p),
                        })
                    self.dashboard.update_volume_profile({
                        'symbol':       best_vp_sym,
                        'poc':          poc_p,
                        'vah':          vah_p,
                        'val':          val_p,
                        'total_volume': va['total_volume'],
                        'levels':       vp_levels,
                    })
                else:
                    self.dashboard.update_volume_profile(None)
            except Exception:
                self.dashboard.update_volume_profile(None)
        else:
            self.dashboard.update_volume_profile(None)


        print("="*100)
        
        if signals_to_show:
            print(f"\n{'🔔 SIGNAL DETAILS ' + '='*80}")
            for sig in signals_to_show:
                symbol = sig['symbol']
                sig_type = sig['type']
                price = sig['price']
                tape = sig['tape']
                tf_data = sig.get('tf_data', {})

                print(f"\n{'='*80}")

                # ── Iceberg signal ────────────────────────────────────────
                if sig_type == 'ICEBERG':
                    ice = sig['iceberg']
                    conf = ice['confidence']
                    side = ice['side']
                    conf_icon = "🔴" if conf >= 70 else "🟠" if conf >= 50 else "🟡"
                    print(f"🧊 ICEBERG DETECTED — {symbol} @ ${price:.4f}   "
                          f"{conf_icon} Confidence: {conf}/100   Side: {side}")
                    print(f"{'='*80}")
                    print(f"   {ice['summary']}")
                    print(f"\n   Evidence:")
                    for s in ice['signals']:
                        print(f"      • {s}")
                    if ice['prices']:
                        print(f"\n   Price levels flagged:")
                        for lvl_price, detail in sorted(ice['prices'].items()):
                            print(f"      ${lvl_price:.4f}  —  {detail.get('detail', detail.get('type', ''))}")
                    # Trading implication
                    print(f"\n   Trading implication:")
                    if side == "BID":
                        print(f"      Hidden buyer holding price up — favour LONG entries on dips to that level")
                    elif side == "ASK":
                        print(f"      Hidden seller capping price — WAIT for full absorption before entering long,")
                        print(f"      or fade the level short if price breaks down")
                    else:
                        print(f"      Two-way institutional flow — trade breakout direction once one side exhausts")
                    print(f"{'='*80}")
                    continue

                # ── Stacked imbalance signal ──────────────────────────────
                if sig_type == 'STACK':
                    stk  = sig['stack']
                    side = stk['side']
                    cnt  = stk['stack_count']
                    icon = "🟢" if side == 'BID' else "🔴"
                    print(f"{icon} STACKED IMBALANCES — {symbol} @ ${price:.4f}   "
                          f"{cnt} consecutive levels   avg ratio {stk['avg_ratio']:.1f}:1")
                    print(f"{'='*80}")
                    print(f"   {stk['description']}")
                    print(f"\n   Levels:")
                    for lvl_price, b_sz, a_sz, ratio in stk['levels'][:6]:
                        ratio_str = f"{ratio:.1f}" if ratio != float('inf') else "∞"
                        print(f"      ${lvl_price:.2f}   bid {b_sz:,} / ask {a_sz:,}  → {ratio_str}:1")
                    if side == 'BID':
                        print(f"\n   Trading implication:")
                        print(f"      Strong resting bid support — favour long entries; "
                              f"stack collapse = exit signal")
                    else:
                        print(f"\n   Trading implication:")
                        print(f"      Heavy ask supply overhead — wait for full absorption "
                              f"before entering long")
                    print(f"{'='*80}")
                    continue

                # ── Sweep signal ──────────────────────────────────────────
                if sig_type == 'SWEEP':
                    swp  = sig['sweep']
                    side = swp['side']
                    icon = "⚡🟢" if side == 'BUY' else "⚡🔴"
                    print(f"{icon} MARKET ORDER SWEEP — {symbol} @ ${price:.4f}")
                    print(f"{'='*80}")
                    print(f"   {swp['description']}")
                    lo, hi = swp['price_range']
                    print(f"   Range swept: ${lo:.4f} – ${hi:.4f}  (${hi-lo:.4f} wide)")
                    print(f"\n   Trading implication:")
                    if side == 'BUY':
                        print(f"      Aggressive buyers cleared visible asks — "
                              f"momentum likely continuing UP")
                    else:
                        print(f"      Aggressive sellers cleared visible bids — "
                              f"momentum likely continuing DOWN")
                    print(f"{'='*80}")
                    continue

                # ── CVD divergence signal ─────────────────────────────────
                if sig_type == 'CVD_DIVERGENCE':
                    div  = sig['cvd_div']
                    icon = "🔺" if div['type'] == 'BULLISH' else "🔻"
                    print(f"{icon} CVD DIVERGENCE ({div['type']}) — {symbol} @ ${price:.4f}   "
                          f"strength {div['strength']:.0%}")
                    print(f"{'='*80}")
                    print(f"   {div['description']}")
                    print(f"\n   Trading implication:")
                    if div['type'] == 'BULLISH':
                        print(f"      Price dropping but buyers absorbing — "
                              f"potential reversal; watch for bid-side recovery")
                    else:
                        print(f"      Price rising but sellers distributing — "
                              f"potential reversal; consider tightening stops")
                    print(f"{'='*80}")
                    continue
                print(f"{'='*80}")
                
                # Show multi-timeframe analysis
                if tf_data:
                    print(f"\n   📊 MULTI-TIMEFRAME ANALYSIS:")
                    for tf_name, tf_tape in [('1-min', tf_data.get('1m')), ('2-min', tf_data.get('2m')), ('5-min', tf_data.get('5m'))]:
                        if tf_tape:
                            vol_imb = tf_tape.get('volume_imbalance', 0)
                            vwap = tf_tape.get('vwap', 0)
                            velocity = tf_tape.get('trade_velocity', 0)
                            
                            trend_icon = "🟢" if vol_imb > 0.5 else "🔴" if vol_imb < -0.5 else "⚪"
                            print(f"   {tf_name}: {trend_icon} Imb: {vol_imb:+6.1%} | VWAP: ${vwap:.2f} | Velocity: {velocity:.0f}/min")
                
                # Show detailed 1-minute signals
                if tape:
                    tape_signals = tape.get('signals', [])
                    if tape_signals:
                        print(f"\n   ⚡ 1-Minute Signals: {', '.join(tape_signals)}")
                
                if 'confidence' in sig:
                    print(f"\n   ✓ Confidence: {sig['confidence']}%")
                
                print(f"{'='*80}")
        
        # Show price level analysis for each watched symbol
        self.display_price_level_analysis(current_prices)
        
        print("\n")
    
    def monitor_positions(self):
        """Monitor existing positions for exit signals"""
        for symbol, position in self.positions.items():
            try:
                # Get current price
                quote = self.get_quote(symbol)
                if not quote:
                    continue
                
                current_price = quote.get('lastPrice', 0)
                entry_price = position.get('averagePrice', 0)
                
                # Skip if entry price is invalid
                if entry_price == 0:
                    continue
                
                # Calculate P/L
                pnl_pct = ((current_price - entry_price) / entry_price) * 100
                
                # Check exit conditions
                if pnl_pct <= -2.0:
                    print(f"[EXIT] ⚠️ Stop loss hit for {symbol}: {pnl_pct:.2f}%")
                elif pnl_pct >= 3.0:
                    print(f"[EXIT] 💰 Take profit for {symbol}: {pnl_pct:.2f}%")
                    
            except Exception as e:
                print(f"[BOT] Error monitoring {symbol}: {e}")
    
    def _detect_pre_signal(self, symbol, l2_analysis, tape_analysis):
        """
        Detect early warning signals during live trading
        LONG ONLY MODE - Only generates PRE-BUY signals
        
        Args:
            symbol: Stock ticker
            l2_analysis: Level 2 analysis data
            tape_analysis: Time & Sales analysis data
            
        Returns:
            dict: Pre-signal data if detected (BUY only), None otherwise
        """
        signals = []
        confidence = 0
        signal_type = None
        
        # Get data
        bid_volume = l2_analysis.get('bid_volume', 0)
        ask_volume = l2_analysis.get('ask_volume', 1)
        imbalance = l2_analysis.get('imbalance', 0)
        volume_imbalance = tape_analysis.get('volume_imbalance', 0)
        last_price = tape_analysis.get('last', 0)
        vwap = tape_analysis.get('vwap', 0)
        
        # PRE-BUY SIGNAL (40-50% confidence range)
        if bid_volume > ask_volume * 2.0:
            signals.append('MODERATE_BID_SUPPORT')
            confidence += 15
        
        if imbalance > 0.25:
            signals.append('BUY_PRESSURE_BUILDING')
            confidence += 15
        
        if volume_imbalance > 0.35:
            signals.append('BUYING_VOLUME_INCREASING')
            confidence += 10
        
        if last_price > vwap * 1.005:
            signals.append('PRICE_STRENGTHENING')
            confidence += 10
        
        # PRE-SELL signals are disabled in LONG ONLY mode
        
        # Determine signal type (must be in 40-50% range, below full signal threshold)
        if 40 <= confidence <= 50:
            signal_type = 'BUY'
            active_signals = signals
            final_confidence = confidence
        else:
            return None
        
        return {
            'symbol': symbol,
            'type': signal_type,
            'confidence': final_confidence,
            'signals': active_signals,
            'price': last_price,
            'vwap': vwap,
            'timestamp': datetime.now()
        }
    
    def _alert_pre_signal(self, symbol, pre_signal_data):
        """
        Alert user about pre-buy or pre-sell signal during live trading
        
        Args:
            symbol: Stock ticker
            pre_signal_data: Pre-signal data
        """
        signal_type = pre_signal_data['type']
        confidence = pre_signal_data['confidence']
        signals = pre_signal_data['signals']
        price = pre_signal_data['price']
        
        if signal_type == 'PRE_BUY':
            icon = "📈"
            color = "🟢"
            action = "BUY"
        else:
            icon = "📉"
            color = "🔴"
            action = "SELL"
        
        print("\n" + color*30)
        print(f"{color} {icon} PRE-{action} SIGNAL - {symbol} @ ${price:.2f} {icon} {color}")
        print(color*30)
        print(f"Confidence: {confidence}% (Building momentum)")
        print(f"VWAP: ${pre_signal_data['vwap']:.2f}")
        print("\nEarly signals:")
        for signal in signals:
            print(f"  ⚠️  {signal.replace('_', ' ')}")
        print(f"\n⏰ GET READY: Prepare to {action}")
        print(f"   Watching for FULL {action} signal (70%+)...")
        print(color*30 + "\n")
        
        # Single beep
        try:
            import winsound
            winsound.Beep(1000, 200)
        except ImportError:
            print("\a")
    
    def get_quote(self, symbol):
        """
        Get real-time quote for a symbol
        
        Args:
            symbol: Stock ticker symbol
            
        Returns:
            dict: Quote data or None
        """
        try:
            token = self.auth_manager.get_access_token()
            if not token:
                return None
            
            headers = {
                'Authorization': f'Bearer {token}',
                'Accept': 'application/json'
            }
            
            # Market data uses different base URL (no /trader/v1/ prefix)
            url = f"https://api.schwabapi.com/marketdata/v1/quotes"
            params = {'symbols': symbol}
            
            response = requests.get(url, headers=headers, params=params, timeout=10)
            
            if response.status_code == 200:
                data = response.json()
                return data.get(symbol, {}).get('quote', {})
            else:
                print(f"[BOT] ✗ Failed to get quote for {symbol}: {response.status_code}")
                print(f"[DEBUG] URL: {url}")
                print(f"[DEBUG] Params: {params}")
                print(f"[DEBUG] Response: {response.text[:200]}")
                return None
                
        except Exception as e:
            print(f"[BOT] Error getting quote for {symbol}: {e}")
            return None
    
    def _process_positions(self, positions_data):
        """Process raw positions data into a usable format"""
        processed = {}
        
        if not positions_data:
            return processed
        
        for position in positions_data:
            try:
                instrument = position.get('instrument', {})
                symbol = instrument.get('symbol')
                
                if symbol:
                    processed[symbol] = {
                        'quantity': position.get('longQuantity', 0) - position.get('shortQuantity', 0),
                        'average_price': position.get('averagePrice', 0),
                        'market_value': position.get('marketValue', 0),
                        'current_price': position.get('currentDayProfitLoss', 0)
                    }
            except Exception:
                continue
        
        return processed
    
    def _evaluate_strategy(self, symbol, quote, level2_analysis=None, tape_analysis=None):
        """
        Evaluate trading strategy for a symbol with Level 2 and Tape data
        LONG ONLY MODE - Only generates BUY signals
        
        Args:
            symbol: Stock ticker
            quote: Quote data
            level2_analysis: Level 2 order flow analysis
            tape_analysis: Time & Sales tape analysis
            
        Returns:
            str: 'BUY' or 'HOLD' (SELL signals disabled in long-only mode)
        """
        # Enhanced strategy using Level 2 and Tape data
        buy_signals = 0
        
        # Level 2 signals
        if level2_analysis:
            signals = level2_analysis.get('signals', [])
            
            if 'STRONG_BUY_PRESSURE' in signals or 'HEAVY_BID_STACKING' in signals:
                buy_signals += 2
            
            # Order book imbalance
            imbalance = level2_analysis.get('imbalance', 0)
            if imbalance > 0.3:
                buy_signals += 1
        
        # Tape signals
        if tape_analysis:
            signals = tape_analysis.get('signals', [])
            
            if 'STRONG_BUYING' in signals:
                buy_signals += 2
            
            if 'ABOVE_VWAP' in signals:
                buy_signals += 1
            
            if 'INSTITUTIONAL_ACTIVITY' in signals:
                # Large orders - follow the trend if bullish
                volume_imbalance = tape_analysis.get('volume_imbalance', 0)
                if volume_imbalance > 0:
                    buy_signals += 1
        
        # Decision (LONG ONLY MODE)
        if buy_signals >= 3:
            return 'BUY'
        else:
            return 'HOLD'
    
    def add_to_watchlist(self, symbol):
        """Add a symbol to the watchlist and subscribe to its streaming data."""
        if symbol not in self.watchlist:
            self.watchlist.append(symbol)
            print(f"[BOT] ✓ Added {symbol} to watchlist")
            # Always subscribe — streamer queues the request if not yet logged in,
            # and replays it automatically after login.
            self.level2.subscribe([symbol])
            self.tape.subscribe([symbol])

    def remove_from_watchlist(self, symbol):
        """Remove a symbol from the watchlist and unsubscribe its streams."""
        if symbol in self.watchlist:
            self.watchlist.remove(symbol)
            print(f"[BOT] ✓ Removed {symbol} from watchlist")
            self.level2.unsubscribe([symbol])
            self.tape.unsubscribe([symbol])
    
    def show_level2(self, symbol, levels=10):
        """
        Display Level 2 order book for a symbol
        
        Args:
            symbol: Stock ticker
            levels: Number of price levels to display
        """
        self.level2.get_level2_data(symbol, levels)
        self.level2.print_order_book(symbol, levels)
    
    def show_tape(self, symbol, num_trades=20):
        """
        Display Time & Sales tape for a symbol
        
        Args:
            symbol: Stock ticker
            num_trades: Number of recent trades to display
        """
        self.tape.get_time_and_sales(symbol)
        self.tape.print_tape(symbol, num_trades)
    
    def _print_trade_suggestions(self, symbol, current_price):
        """
        Print buy/sell price suggestions using L2 + tape data together.
        - Risk unit   : 1-min tape range (high−low); falls back to spread×2
        - Stop        : VWAP when tape data available; falls back to bid−risk
        - Targets     : 1.5R and 3R off actual entry→stop distance
        - Quality     : scored 0–100 from tape imbalance, VWAP position, signals
        """
        order_book = self.level2.get_level2_data(symbol) if self.use_level2 else None
        if not order_book or not order_book.get('bids') or not order_book.get('asks'):
            return

        best_bid = order_book['bids'][0]['price']
        bid_size = order_book['bids'][0]['size']
        best_ask = order_book['asks'][0]['price']
        ask_size = order_book['asks'][0]['size']
        spread   = best_ask - best_bid

        # ── Tape data ────────────────────────────────────────────────
        tape_1m = self.tape.analyze_tape(symbol, window_minutes=1) if self.use_tape else None
        tape_5m = self.tape.analyze_tape(symbol, window_minutes=5) if self.use_tape else None

        vwap      = tape_1m.get('vwap', 0)              if tape_1m else 0
        vol_imb   = tape_1m.get('volume_imbalance', 0)  if tape_1m else 0
        t_high    = tape_1m.get('high', 0)              if tape_1m else 0
        t_low     = tape_1m.get('low', 0)               if tape_1m else 0
        signals   = tape_1m.get('signals', [])           if tape_1m else []
        velocity  = tape_1m.get('trade_velocity', 0)    if tape_1m else 0

        vol_imb_5m = tape_5m.get('volume_imbalance', 0) if tape_5m else None
        vwap_5m    = tape_5m.get('vwap', 0)             if tape_5m else 0

        # ── Risk unit ────────────────────────────────────────────────
        # Prefer 1-min tape range; fall back to spread×2, min $0.02
        tape_range = (t_high - t_low) if (t_high and t_low and t_high > t_low) else 0
        risk = tape_range if tape_range > 0 else max(spread * 2, 0.02)

        # ── Entry prices ─────────────────────────────────────────────
        buy_entry   = best_ask   # aggressive: take the ask now
        buy_patient = best_bid   # patient: post limit at bid

        # ── Stop ─────────────────────────────────────────────────────
        # Use VWAP as natural stop when it sits meaningfully below entry
        if vwap > 0 and vwap < buy_patient - spread:
            stop      = vwap
            stop_note = "VWAP"
        elif vwap > 0 and vwap < buy_entry:
            stop      = vwap - spread   # one spread below VWAP for breathing room
            stop_note = "VWAP-spread"
        else:
            stop      = buy_patient - risk
            stop_note = "bid-risk"

        stop = min(stop, buy_patient - 0.01)   # always below bid
        actual_risk = buy_entry - stop

        # ── Targets (1.5R and 3R) ─────────────────────────────────────
        target_1 = buy_entry + actual_risk * 1.5
        target_2 = buy_entry + actual_risk * 3.0

        # ── Quality score ─────────────────────────────────────────────
        score   = 50
        reasons = []

        if tape_1m:
            if vol_imb > 0.4:
                score += 20; reasons.append("strong buying tape")
            elif vol_imb > 0.2:
                score += 10; reasons.append("mild buying tape")
            elif vol_imb < -0.4:
                score -= 25; reasons.append("⚠ SELLING tape")
            elif vol_imb < -0.2:
                score -= 10; reasons.append("mild selling tape")

            if "ABOVE_VWAP" in signals:
                score += 10; reasons.append("above VWAP")
            elif "BELOW_VWAP" in signals:
                score -= 15; reasons.append("⚠ below VWAP")

            if "STRONG_BUYING" in signals:
                score += 10; reasons.append("STRONG_BUYING")
            if "INSTITUTIONAL_ACTIVITY" in signals:
                score +=  5; reasons.append("institutional prints")
            if "HIGH_ACTIVITY" in signals:
                score +=  5; reasons.append("high velocity")

        if vol_imb_5m is not None:
            if vol_imb_5m > 0.3:
                score += 10; reasons.append("5m bullish")
            elif vol_imb_5m < -0.3:
                score -= 10; reasons.append("5m bearish")

        score = max(0, min(100, score))

        if score >= 70:
            quality = "✅ HIGH QUALITY"
        elif score >= 50:
            quality = "🟡 MODERATE"
        elif score >= 30:
            quality = "🟠 LOW — CAUTION"
        else:
            quality = "🔴 AVOID — TAPE AGAINST YOU"

        # ── Print ─────────────────────────────────────────────────────
        print(f"\n{'─'*100}")
        print(f"💡 TRADE SUGGESTIONS  {symbol}  @ ${current_price:.4f}  |  "
              f"Bid ${best_bid:.4f}x{bid_size}  Ask ${best_ask:.4f}x{ask_size}  Spread ${spread:.4f}")

        if tape_1m:
            vwap_diff = current_price - vwap
            vwap_icon = "🟢" if vwap_diff >= 0 else "🔴"
            imb_icon  = "🟢" if vol_imb > 0.2 else ("🔴" if vol_imb < -0.2 else "⚪")
            print(f"   {vwap_icon} 1m VWAP ${vwap:.4f} ({vwap_diff:+.4f})  |  "
                  f"Range ${t_low:.4f}–${t_high:.4f}  |  "
                  f"{imb_icon} Tape imb {vol_imb:+.0%}  |  Velocity {velocity:.0f}/min")
            if vol_imb_5m is not None and vwap_5m > 0:
                v5_icon   = "🟢" if vol_imb_5m > 0.2 else ("🔴" if vol_imb_5m < -0.2 else "⚪")
                vwap5_diff = current_price - vwap_5m
                print(f"   {v5_icon} 5m VWAP ${vwap_5m:.4f} ({vwap5_diff:+.4f})  |  5m tape imb {vol_imb_5m:+.0%}")

        print(f"\n   {quality}  (score {score}/100)"
              + (f"  —  {', '.join(reasons)}" if reasons else "  —  no tape data yet"))
        print(f"\n   📈 BUY aggressive:  ${buy_entry:.4f}   (take ask)")
        print(f"   📈 BUY patient:     ${buy_patient:.4f}   (join bid)")
        print(f"   🎯 Target 1 (1.5R): ${target_1:.4f}   (+${target_1-buy_entry:.4f} / +{(target_1-buy_entry)/buy_entry*100:.2f}%)")
        print(f"   🎯 Target 2 (3.0R): ${target_2:.4f}   (+${target_2-buy_entry:.4f} / +{(target_2-buy_entry)/buy_entry*100:.2f}%)")
        print(f"   🛑 Stop ({stop_note:10}): ${stop:.4f}   (-${buy_entry-stop:.4f} / -{(buy_entry-stop)/buy_entry*100:.2f}%)")
        if score < 40:
            print("   ⚠️  Tape pressure against this trade — wait for buying to build")
        print(f"{'─'*100}")

    def display_price_level_analysis(self, current_prices=None):
        """
        Display price level volume profile and support/resistance for all watched symbols
        
        Args:
            current_prices: Dictionary of symbol -> current price (to avoid redundant API calls)
        """
        if current_prices is None:
            current_prices = {}
        
        for symbol in self.watchlist:
            # Use already-fetched price or fetch new one if not available
            current_price = current_prices.get(symbol)
            if current_price is None:
                quote = self.get_quote(symbol)
                if quote:
                    current_price = quote.get('lastPrice', 0)

            # Always show live trade suggestions from L2 data
            if current_price:
                self._print_trade_suggestions(symbol, current_price)

            # ── Bookmap depth heatmap ─────────────────────────────────────
            order_book = self.level2.get_level2_data(symbol) if self.use_level2 else None
            if order_book:
                self.bookmap.print_bookmap_panel(symbol, order_book)

                # Stacked imbalances summary (for display_price_level_analysis context)
                try:
                    stack = self.bookmap.detect_stacked_imbalances(symbol, order_book)
                    if stack:
                        icon = "🟢" if stack['side'] == 'BID' else "🔴"
                        print(f"  {icon} Stacked {stack['side']} imbalance: {stack['description']}")

                    walls = self.bookmap.detect_order_walls(symbol, order_book, top_n=3)
                    if walls:
                        for w in walls:
                            side_icon = "🟢" if w['side'] == 'BID' else "🔴"
                            print(f"  {side_icon} {w['description']}")
                except Exception:
                    pass

            # ── CVD stats ─────────────────────────────────────────────────
            cvd_bar = self.cvd.format_cvd_bar(symbol, bar_width=25)
            if 'no data' not in cvd_bar:
                print(f"\n  {cvd_bar}")
                if current_price:
                    div = self.cvd.detect_divergence(symbol, current_price)
                    if div:
                        icon = "🔺" if div['type'] == 'BULLISH' else "🔻"
                        print(f"  {icon} CVD DIVERGENCE: {div['description']}")

            # ── POC and Value Area ────────────────────────────────────────
            try:
                poc = self.price_analyzer.get_poc(symbol)
                va  = self.price_analyzer.get_value_area(symbol)
                if poc and va:
                    print(
                        f"\n  📍 POC ${va['poc']:.4f}   "
                        f"VAH ${va['vah']:.4f}   VAL ${va['val']:.4f}   "
                        f"({va['va_volume']:,} / {va['total_volume']:,} shares in VA)"
                    )
            except Exception:
                pass

            # Display volume profile (top price levels by volume — populates as tape data flows)
            self.price_analyzer.print_volume_profile(symbol, top_n=10)
            
            # Get support and resistance levels
            sr_levels = self.price_analyzer.identify_support_resistance(symbol)
            
            # Check for consolidation and generate trade recommendations
            try:
                if current_price and sr_levels['support'] and sr_levels['resistance']:
                    consolidation = self.range_trader.detect_consolidation(
                        symbol=symbol,
                        price_history=None,
                        current_price=current_price,
                        support_levels=sr_levels['support'],
                        resistance_levels=sr_levels['resistance']
                    )
                    if consolidation and consolidation.get('is_consolidating'):
                        recommendations = self.range_trader.generate_trade_recommendations(consolidation)
                        if recommendations:
                            self.range_trader.print_trade_recommendations(recommendations)
            except Exception as e:
                print(f"[DEBUG] Error in display_price_level_analysis for {symbol}: {e}")
    
    def rescan_market(self):
        """
        Re-scan the market for new top stocks
        Updates watchlist with top 3 stocks
        """
        print("\n[BOT] Re-scanning market for top stocks...")
        top_stocks = self.scanner.scan_market()
        
        if top_stocks:
            # Update watchlist
            self.watchlist = []
            for stock in top_stocks:
                self.add_to_watchlist(stock['symbol'])
            
            print(f"\n[BOT] ✓ Watchlist updated with {len(top_stocks)} stocks")
        else:
            print("\n[BOT] ✗ No stocks found matching criteria")
    
    def enable_gapper_mode(self, auto_trade=False):
        """
        Enable gapper momentum scalping mode
        Scans for daily gappers and monitors them for momentum scalping opportunities
        
        Args:
            auto_trade: Enable automatic trade execution
        """
        self.gapper_mode = True
        self.auto_trading_mode = auto_trade
        
        print("\n" + "="*80)
        if auto_trade:
            print("🤖 AUTOMATIC GAPPER TRADING MODE - ACTIVATED")
        else:
            print("🚀 GAPPER MOMENTUM SCALPING MODE - ACTIVATED")
        print("="*80)
        print("\nScanning for daily gappers with momentum potential...")
        
        # Scan for gappers
        gappers = self.gapper_scanner.scan_for_gappers(max_scan=200)
        
        if not gappers:
            print("\n⚠️  No gappers found matching criteria yet.")
            print("Bot will continue running and retry scanning every 30 seconds...")
            # Keep running - don't disable gapper mode
            # Will retry scanning in the main loop
            return True  # Return True to keep bot running
        
        # Clear watchlist and add top gappers
        self.watchlist = []
        for gapper in gappers[:5]:  # Monitor top 5 gappers
            self.add_to_watchlist(gapper['symbol'])
        
        print(f"\n✓ Monitoring {len(self.watchlist)} gappers for momentum scalping")
        
        if auto_trade:
            print(f"\n🤖 AUTOMATIC TRADING WILL:")
            print(f"   1. Select the top gapper ({gappers[0]['symbol']})")
            print(f"   2. Wait for Time & Sales entry confirmation")
            print(f"   3. Calculate position size: 98% of capital / stock price")
            print(f"   4. Execute order automatically")
            print(f"   5. Monitor for peak momentum")
            print(f"   6. Exit when momentum starts dropping")
            
            # Attempt to trade the top gapper
            print(f"\n{'='*80}")
            print("⚡ INITIATING AUTOMATIC TRADE...")
            print(f"{'='*80}")
            self.auto_trader.trade_top_gapper(gappers)
        else:
            print("\n" + "="*80)
            print("Bot will provide real-time momentum signals for optimal entry/exit")
            print("="*80)
        
        print("\n" + "="*80)
        
        return True
    
    def check_gapper_momentum_signals(self):
        """
        Check gapper momentum and generate scalping signals
        Enhanced version of check_for_signals specifically for gapper momentum
        """
        print("\n" + "="*100)
        print(f"🚀 GAPPER MOMENTUM DASHBOARD - {datetime.now().strftime('%H:%M:%S')}")
        print("="*100)
        
        signals_to_show = []
        
        for symbol in self.watchlist:
            try:
                # Get current quote
                quote = self.get_quote(symbol)
                if not quote:
                    print(f"{symbol:6} | ⚠️  Could not get quote data")
                    continue
                
                price = quote.get('lastPrice', 0)
                volume = quote.get('totalVolume', 0)
                
                # Get Level 2 data if available
                level2_data = None
                try:
                    self.level2.get_level2_data(symbol)
                    if symbol in self.level2.order_books:
                        level2_data = self.level2.order_books[symbol]
                except Exception:
                    pass
                
                # Get Time & Sales data
                tape_data = None
                try:
                    self.tape.get_time_and_sales(symbol)
                    tape_analysis = self.tape.analyze_tape(symbol, window_minutes=1)
                    if symbol in self.tape.trade_history:
                        tape_data = list(self.tape.trade_history[symbol])[-50:]  # Last 50 trades
                except Exception:
                    pass
                
                # Analyze momentum signal
                signal = self.gapper_scanner.analyze_momentum_signal(
                    symbol=symbol,
                    current_price=price,
                    level2_data=level2_data,
                    tape_data=tape_data
                )
                
                if signal:
                    action = signal['action']
                    confidence = signal['confidence']
                    direction = signal['direction']
                    momentum = signal['momentum']
                    
                    # Format display
                    vol_str = f"{volume/1000000:.1f}M" if volume >= 1000000 else f"{volume/1000:.0f}K"
                    
                    # Direction indicator
                    dir_icon = "📈" if direction == 'UP' else "📉"
                    
                    # Action indicator
                    if action == 'STRONG ENTRY':
                        action_icon = "🚨"
                        signals_to_show.append(signal)
                    elif action == 'ENTRY':
                        action_icon = "✅"
                        signals_to_show.append(signal)
                    elif action == 'WATCH':
                        action_icon = "👀"
                    else:
                        action_icon = "⏸️"
                    
                    # Momentum trend
                    trend = momentum['trend']
                    velocity = momentum['velocity']
                    
                    print(f"{symbol:6} | ${price:6.2f} | Vol: {vol_str:7} | {dir_icon} {direction:5} | "
                          f"{action_icon} {action:12} | Conf: {confidence:3}% | {trend:12} | V:{velocity:+.2f}")
                else:
                    vol_str = f"{volume/1000000:.1f}M" if volume >= 1000000 else f"{volume/1000:.0f}K"
                    print(f"{symbol:6} | ${price:6.2f} | Vol: {vol_str:7} | ⚠️  No momentum data")
                    
            except Exception as e:
                print(f"{symbol:6} | ❌ Error: {e}")
        
        print("="*100)
        
        # Execute automatic trade if enabled and we have gappers
        if self.auto_trading_mode and self.watchlist:
            # Get latest gapper data sorted by gap %
            gappers = []
            for symbol in self.watchlist:
                if symbol in self.gapper_scanner.tracked_gappers:
                    gappers.append(self.gapper_scanner.tracked_gappers[symbol])
            
            if gappers:
                # Sort by gap percentage (biggest gaps first)
                gappers.sort(key=lambda x: abs(x['gap_percent']), reverse=True)
                # Try to execute trade on top gapper
                self.auto_trader.trade_top_gapper(gappers)
        
        # Show detailed signal information
        if signals_to_show:
            print(f"\n{'🎯 SCALPING OPPORTUNITY DETAILS ' + '='*70}")
            for sig in signals_to_show:
                symbol = sig['symbol']
                action = sig['action']
                direction = sig['direction']
                confidence = sig['confidence']
                current_price = sig['current_price']
                scalp_target = sig['scalp_target']
                momentum_target = sig['momentum_target']
                stop_loss = sig['stop_loss']
                scalp_dist = sig['scalp_distance']
                momentum_dist = sig['momentum_distance']
                timestamp = sig['timestamp']
                momentum = sig['momentum']
                
                print(f"\n{'='*90}")
                print(f"🎯 {action} - {symbol} ({direction}) @ ${current_price:.2f} - {timestamp}")
                print(f"{'='*90}")
                print(f"   📊 Confidence: {confidence}%")
                print(f"   📈 Momentum: {momentum['trend']} (Velocity: {momentum['velocity']:+.2f})")
                
                if 'level2_imbalance' in momentum:
                    l2_imb = momentum['level2_imbalance']
                    print(f"   📚 Level 2: {l2_imb['signal']} (Imb: {l2_imb['imbalance']:+.2%})")
                
                if 'tape_momentum' in momentum:
                    tape = momentum['tape_momentum']
                    print(f"   📼 Tape: {tape['momentum']} (Aggr: {tape['aggression']:+.2%})")
                
                print(f"\n   🎯 SCALP TARGET: ${scalp_target:.2f} ({scalp_dist:+.2f}% away)")
                print(f"   🎯 MOMENTUM TARGET: ${momentum_target:.2f} ({momentum_dist:+.2f}% away)")
                print(f"   🛑 STOP LOSS: ${stop_loss:.2f}")
                
                if direction == 'UP':
                    print(f"\n   💡 Strategy: Enter LONG at ${current_price:.2f}")
                    print(f"      → Take partial profit at ${scalp_target:.2f}")
                    print(f"      → Let remainder ride to ${momentum_target:.2f}")
                    print(f"      → Hard stop at ${stop_loss:.2f}")
                else:
                    print(f"\n   💡 Strategy: Enter SHORT at ${current_price:.2f}")
                    print(f"      → Take partial profit at ${scalp_target:.2f}")
                    print(f"      → Let remainder ride to ${momentum_target:.2f}")
                    print(f"      → Hard stop at ${stop_loss:.2f}")
                
                print(f"{'='*90}")
        
        print("\n")
    
    def _wait_until_premarket_data_collection(self):
        """Wait until 15 minutes before market open (9:15 AM ET / 6:15 AM PT) to start data collection"""
        from datetime import timedelta
        import pytz
        
        # Get current time in ET (market timezone)
        et_tz = pytz.timezone('US/Eastern')
        now_et = datetime.now(et_tz)
        current_time = now_et.time()
        
        # Data collection starts 15 min before market open: 9:15 AM ET
        data_collection_start = datetime.strptime('09:15', '%H:%M').time()
        market_open = datetime.strptime('09:30', '%H:%M').time()
        market_close = datetime.strptime('16:00', '%H:%M').time()  # 4:00 PM ET
        
        # Check if we're before data collection time
        if current_time < data_collection_start:
            # Calculate time until 9:15 AM ET
            today_start = datetime.combine(now_et.date(), data_collection_start)
            today_start = et_tz.localize(today_start)
            
            if today_start < now_et:
                # If 9:15 AM already passed today, wait for tomorrow
                today_start = datetime.combine(now_et.date() + timedelta(days=1), data_collection_start)
                today_start = et_tz.localize(today_start)
            
            wait_seconds = (today_start - now_et).total_seconds()
            wait_hours = wait_seconds / 3600
            wait_minutes = wait_seconds / 60
            
            print("\n" + "="*80)
            print("⏰ WAITING FOR PRE-MARKET DATA COLLECTION")
            print("="*80)
            print(f"Current time: {now_et.strftime('%I:%M:%S %p')} ET")
            print(f"Data collection starts: 9:15 AM ET (15 min before market open)")
            print(f"Market opens: 9:30 AM ET")
            print(f"Waiting {wait_hours:.1f} hours ({wait_minutes:.0f} minutes) until data collection begins...")
            print("\n📊 Bot will start accumulating:")
            print("   • Level 2 (Order Book) data")
            print("   • Time & Sales (Tape) data")
            print("   • Volume profiles")
            print("   This ensures the bot is prepared with data when market opens!")
            print("="*80)
            print("\n💤 Sleeping until 9:15 AM ET... (Press Ctrl+C to stop)\n")
            
            try:
                time.sleep(wait_seconds)
                print("\n" + "="*80)
                print("🔔 PRE-MARKET DATA COLLECTION - ACTIVATED")
                print("="*80)
                print("📈 Now accumulating market data...")
                print("⏰ Market opens in 15 minutes")
                print("="*80)
            except KeyboardInterrupt:
                print("\n\n⏹️  Bot stopped by user")
                self.running = False
                raise
        elif current_time >= data_collection_start and current_time < market_open:
            # We're in the 15-minute data collection window
            print("\n" + "="*80)
            print("📊 PRE-MARKET DATA COLLECTION - IN PROGRESS")
            print("="*80)
            minutes_to_open = ((datetime.combine(now_et.date(), market_open) - 
                               datetime.combine(now_et.date(), current_time)).total_seconds() / 60)
            print(f"Market opens in {minutes_to_open:.0f} minutes")
            print("Accumulating Level 2 and Time & Sales data...")
            print("="*80)
        elif current_time > market_close:
            # After market close, wait until next day's data collection start
            print("\n" + "="*80)
            print("⏰ MARKET CLOSED")
            print("="*80)
            print(f"Current time: {now_et.strftime('%I:%M:%S %p')} ET")
            print(f"Market closed at 4:00 PM ET")
            print(f"Bot will resume monitoring tomorrow at 9:15 AM ET")
            print("="*80)
            
            tomorrow_collection = datetime.combine(now_et.date() + timedelta(days=1), data_collection_start)
            tomorrow_collection = et_tz.localize(tomorrow_collection)
            wait_seconds = (tomorrow_collection - now_et).total_seconds()
            
            try:
                time.sleep(wait_seconds)
            except KeyboardInterrupt:
                print("\n\n⏹️  Bot stopped by user")
                self.running = False
                raise
        else:
            # We're already in trading hours
            print("\n✅ Already in trading hours - starting monitoring immediately")
