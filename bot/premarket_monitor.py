"""
Pre-Market Monitor and Squeeze Detector

Monitors stocks 5 minutes before market open using Level 2 and Time & Sales
to identify optimal entry points based on price squeeze signals.
"""

import time
from datetime import datetime, time as dt_time
import pytz


class PreMarketMonitor:
    """Monitors stocks pre-market and detects squeeze entry signals"""
    
    def __init__(self, bot, level2_manager, tape_manager, gapper_scanner=None, auto_trader=None):
        """
        Initialize pre-market monitor
        
        Args:
            bot: TradingBot instance
            level2_manager: Level2Manager instance
            tape_manager: TimeAndSalesManager instance
            gapper_scanner: GapperMomentumScalper instance (optional)
            auto_trader: AutoTrader instance (optional, for premarket trading)
        """
        self.bot = bot
        self.level2 = level2_manager
        self.tape = tape_manager
        self.gapper_scanner = gapper_scanner
        self.auto_trader = auto_trader
        
        # Market hours (Eastern Time)
        self.eastern = pytz.timezone('US/Eastern')
        self.market_open_time = dt_time(9, 30)  # 9:30 AM ET
        self.market_close_time = dt_time(16, 0)  # 4:00 PM ET
        
        # Monitoring settings
        self.pre_market_start_minutes = 5  # Start 5 minutes before open
        self.monitoring = False
        
        # Squeeze detection thresholds
        self.min_bid_stacking = 3.0  # Bids must be 3x asks
        self.min_buy_volume = 0.7  # 70% buy volume on tape (more selective)
        self.min_price_move = 0.02  # 2% price move required
        self.tight_spread_threshold = 0.01  # 1% or tighter spread
        
        # Pre-signal tracking
        self.pre_signals_sent = {}  # Track which stocks have pre-signal alerts
        
        # Premarket gapper tracking
        self.premarket_gappers_found = False
        
    def should_start_monitoring(self):
        """
        Check if we should start pre-market monitoring (in Eastern Time)
        
        Returns:
            bool: True - always monitor immediately
        """
        # Always return True to monitor immediately regardless of time
        return True
    
    def is_market_hours(self):
        """
        Check if market is currently open (in Eastern Time)
        
        Returns:
            bool: True if market is open
        """
        # Get current time in Eastern Time
        now_et = datetime.now(self.eastern).time()
        is_open = self.market_open_time <= now_et <= self.market_close_time
        return is_open
    
    def start_pre_market_monitoring(self, watchlist):
        """
        Start pre-market monitoring for watchlist
        
        Args:
            watchlist: List of stock symbols to monitor
        """
        print("\n" + "="*80)
        print("🔔 PRE-MARKET MONITORING ACTIVATED")
        print("="*80)
        print(f"Time: {datetime.now().strftime('%H:%M:%S')}")
        print(f"Market Opens: {self.market_open_time.strftime('%H:%M')}")
        print(f"Watching: {', '.join(watchlist)}")
        print("="*80)
        print("\n📊 Analyzing Level 2 and Time & Sales for squeeze signals...")
        print("   Will alert when optimal BUY entry is detected!")
        
        # Scan for premarket gappers if scanner is available
        if self.gapper_scanner and not self.premarket_gappers_found:
            print("\n🌅 Scanning for premarket gappers...")
            try:
                premarket_gappers = self.gapper_scanner.scan_premarket_gappers()
                if premarket_gappers:
                    self.premarket_gappers_found = True
                    print(f"\n✅ Found {len(premarket_gappers)} premarket gapper(s)!")
                    
                    # Add top gappers to watchlist if not already there
                    for gap in premarket_gappers[:3]:
                        if gap['symbol'] not in watchlist:
                            watchlist.append(gap['symbol'])
                            print(f"   Added {gap['symbol']} to watchlist (Gap: {gap['gap_percent']:+.1f}%)")
                    
                    # Auto-trade top premarket gapper if auto trading is enabled
                    if self.auto_trader and self.auto_trader.auto_trading_enabled:
                        print(f"\n🤖 AUTO-TRADING ENABLED - Executing premarket trade...")
                        self.auto_trader.trade_top_gapper(premarket_gappers)
            except Exception as e:
                print(f"\n⚠️  Could not scan for premarket gappers: {e}")
        
        print("\n" + "-"*80 + "\n")
        
        self.monitoring = True
        
        while self.monitoring:
            try:
                # Check each stock in watchlist
                for symbol in watchlist:
                    self._analyze_for_squeeze(symbol)
                
                # Wait 1 second before next scan
                time.sleep(1)
                
                # Stop monitoring when market opens
                if self.is_market_hours():
                    print("\n" + "="*80)
                    print("🔔 MARKET IS NOW OPEN - Switching to live trading mode")
                    print("="*80 + "\n")
                    self.monitoring = False
                    break
                    
            except KeyboardInterrupt:
                print("\n[MONITOR] Pre-market monitoring stopped")
                self.monitoring = False
                break
    
    def _analyze_for_squeeze(self, symbol):
        """
        Analyze a stock for squeeze entry signal
        
        Args:
            symbol: Stock ticker to analyze
        """
        try:
            # Get Level 2 data
            self.level2.get_level2_data(symbol, levels=10)
            l2_analysis = self.level2.analyze_order_flow(symbol)
            
            # Get Time & Sales data
            self.tape.get_time_and_sales(symbol)
            tape_analysis = self.tape.analyze_tape(symbol, window_minutes=1)
            
            if not l2_analysis or not tape_analysis:
                return
            
            # Detect pre-signal (early warning)
            pre_signal = self._detect_pre_signal(symbol, l2_analysis, tape_analysis)
            
            if pre_signal and symbol not in self.pre_signals_sent:
                self._alert_pre_signal(symbol, pre_signal)
                self.pre_signals_sent[symbol] = pre_signal
            
            # Detect squeeze conditions (full entry signal)
            squeeze_signal = self._detect_squeeze(symbol, l2_analysis, tape_analysis)
            
            if squeeze_signal:
                self._alert_buy_entry(symbol, squeeze_signal)
                # Reset pre-signal tracking after full signal
                if symbol in self.pre_signals_sent:
                    del self.pre_signals_sent[symbol]
                
        except Exception as e:
            print(f"[MONITOR] Error analyzing {symbol}: {e}")
    
    def _detect_squeeze(self, symbol, l2_analysis, tape_analysis):
        """
        Detect if a price squeeze is forming
        
        Args:
            symbol: Stock ticker
            l2_analysis: Level 2 analysis data
            tape_analysis: Time & Sales analysis data
            
        Returns:
            dict: Squeeze signal data if detected, None otherwise
        """
        signals = []
        confidence = 0
        
        # Check Level 2 signals
        l2_signals = l2_analysis.get('signals', [])
        bid_volume = l2_analysis.get('bid_volume', 0)
        ask_volume = l2_analysis.get('ask_volume', 1)
        imbalance = l2_analysis.get('imbalance', 0)
        spread_pct = l2_analysis.get('spread_pct', 100)
        
        # 1. Heavy bid stacking (strong buy pressure)
        if bid_volume > ask_volume * self.min_bid_stacking:
            signals.append('HEAVY_BID_STACKING')
            confidence += 30
        
        # 2. Order book imbalance towards buyers
        if imbalance > 0.5:
            signals.append('STRONG_BUY_IMBALANCE')
            confidence += 25
        
        # 3. Tight spread (high liquidity, ready to move)
        if spread_pct <= self.tight_spread_threshold:
            signals.append('TIGHT_SPREAD')
            confidence += 15
        
        # Check Time & Sales signals
        tape_signals = tape_analysis.get('signals', [])
        volume_imbalance = tape_analysis.get('volume_imbalance', 0)
        last_price = tape_analysis.get('last', 0)
        vwap = tape_analysis.get('vwap', 0)
        
        # 4. Strong buying volume (70%+ for higher selectivity)
        if volume_imbalance > 0.7:
            signals.append('STRONG_BUYING_VOLUME')
            confidence += 20
        
        # 5. Price above VWAP (momentum)
        if last_price > vwap * 1.01:
            signals.append('ABOVE_VWAP')
            confidence += 10
        
        # 6. Institutional activity (large trades)
        if 'INSTITUTIONAL_ACTIVITY' in tape_signals:
            signals.append('INSTITUTIONAL_BUYING')
            confidence += 15
        
        # 7. High trade velocity (rapid accumulation)
        trade_velocity = tape_analysis.get('trade_velocity', 0)
        if trade_velocity > 50:  # More than 50 trades/minute
            signals.append('HIGH_VELOCITY')
            confidence += 10
        
        # Minimum confidence threshold for alert
        if confidence >= 70:  # At least 70% confidence for high selectivity
            return {
                'symbol': symbol,
                'confidence': confidence,
                'signals': signals,
                'price': last_price,
                'vwap': vwap,
                'bid_volume': bid_volume,
                'ask_volume': ask_volume,
                'volume_imbalance': volume_imbalance,
                'spread_pct': spread_pct,
                'timestamp': datetime.now()
            }
        
        return None
    
    def _detect_pre_signal(self, symbol, l2_analysis, tape_analysis):
        """
        Detect early warning signals before full squeeze
        
        Args:
            symbol: Stock ticker
            l2_analysis: Level 2 analysis data
            tape_analysis: Time & Sales analysis data
            
        Returns:
            dict: Pre-signal data if detected, None otherwise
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
        
        # PRE-BUY SIGNAL DETECTION (40-59% confidence)
        # Building bullish momentum but not yet confirmed
        
        if bid_volume > ask_volume * 2.0:  # Moderate bid stacking
            signals.append('MODERATE_BID_SUPPORT')
            confidence += 20
        
        if imbalance > 0.3:  # Moderate buy imbalance
            signals.append('BUY_PRESSURE_BUILDING')
            confidence += 15
        
        if volume_imbalance > 0.4:  # Moderate buying volume
            signals.append('BUYING_VOLUME_INCREASING')
            confidence += 15
        
        if last_price > vwap * 1.005:  # Slightly above VWAP
            signals.append('PRICE_STRENGTHENING')
            confidence += 10
        
        # PRE-SELL SIGNAL DETECTION (40-59% confidence)
        # Building bearish momentum
        
        sell_signals = []
        sell_confidence = 0
        
        if ask_volume > bid_volume * 2.0:  # Moderate ask stacking
            sell_signals.append('MODERATE_ASK_RESISTANCE')
            sell_confidence += 20
        
        if imbalance < -0.3:  # Moderate sell imbalance
            sell_signals.append('SELL_PRESSURE_BUILDING')
            sell_confidence += 15
        
        if volume_imbalance < -0.4:  # Moderate selling volume
            sell_signals.append('SELLING_VOLUME_INCREASING')
            sell_confidence += 15
        
        if last_price < vwap * 0.995:  # Slightly below VWAP
            sell_signals.append('PRICE_WEAKENING')
            sell_confidence += 10
        
        # Determine which signal to send
        if confidence >= 40 and confidence < 60:
            signal_type = 'PRE_BUY'
            active_signals = signals
            final_confidence = confidence
        elif sell_confidence >= 40 and sell_confidence < 60:
            signal_type = 'PRE_SELL'
            active_signals = sell_signals
            final_confidence = sell_confidence
        else:
            return None
        
        return {
            'symbol': symbol,
            'type': signal_type,
            'confidence': final_confidence,
            'signals': active_signals,
            'price': last_price,
            'vwap': vwap,
            'bid_volume': bid_volume,
            'ask_volume': ask_volume,
            'volume_imbalance': volume_imbalance,
            'timestamp': datetime.now()
        }
    
    def _alert_pre_signal(self, symbol, pre_signal_data):
        """
        Alert user about pre-buy or pre-sell signal
        
        Args:
            symbol: Stock ticker
            pre_signal_data: Pre-signal data
        """
        signal_type = pre_signal_data['type']
        confidence = pre_signal_data['confidence']
        signals = pre_signal_data['signals']
        price = pre_signal_data['price']
        
        # Color coding
        if signal_type == 'PRE_BUY':
            icon = "📈"
            color_bar = "🟢"
            action = "BUY"
            action_text = "Prepare to place a MARKET BUY order"
        else:  # PRE_SELL
            icon = "📉"
            color_bar = "🔴"
            action = "SELL"
            action_text = "Prepare to place a MARKET SELL order"
        
        # Visual alert
        print("\n" + color_bar*40)
        print(color_bar + " "*76 + color_bar)
        print(f"{color_bar}  {icon} PRE-{action} SIGNAL - GET READY! {icon:>51}  {color_bar}")
        print(color_bar + " "*76 + color_bar)
        print(color_bar*40)
        
        print(f"\n{'Symbol:':<20} {symbol}")
        print(f"{'Current Price:':<20} ${price:.2f}")
        print(f"{'Signal Strength:':<20} {confidence}% (Building)")
        print(f"{'VWAP:':<20} ${pre_signal_data['vwap']:.2f}")
        
        print(f"\n{'Order Book:':<20}")
        print(f"  Bid Volume: {pre_signal_data['bid_volume']:,}")
        print(f"  Ask Volume: {pre_signal_data['ask_volume']:,}")
        
        print(f"\n{'Tape Analysis:':<20}")
        print(f"  Volume Imbalance: {pre_signal_data['volume_imbalance']:+.1%}")
        
        print(f"\n{'Early Signals Detected:':<20}")
        for signal in signals:
            print(f"  ⚠️  {signal.replace('_', ' ')}")
        
        print("\n" + "-"*80)
        print("⏰ ADVANCE WARNING:")
        print(f"   {action_text}")
        print(f"   Waiting for FULL {action} SIGNAL (70%+ confidence)...")
        print("-"*80)
        
        print("\n" + color_bar*40 + "\n")
        
        # Single beep for pre-signal
        try:
            import winsound
            winsound.Beep(1000, 200)
        except ImportError:
            print("\a")
    
    def _alert_buy_entry(self, symbol, squeeze_data):
        """
        Alert user about optimal buy entry
        
        Args:
            symbol: Stock ticker
            squeeze_data: Squeeze signal data
        """
        confidence = squeeze_data['confidence']
        signals = squeeze_data['signals']
        price = squeeze_data['price']
        
        # Visual alert
        print("\n" + "🚨"*40)
        print("🚨" + " "*76 + "🚨")
        print(f"🚨  {'SQUEEZE DETECTED - BUY ENTRY SIGNAL':^72}  🚨")
        print("🚨" + " "*76 + "🚨")
        print("🚨"*40)
        
        print(f"\n{'Symbol:':<20} {symbol}")
        print(f"{'Entry Price:':<20} ${price:.2f}")
        print(f"{'Confidence:':<20} {confidence}%")
        print(f"{'VWAP:':<20} ${squeeze_data['vwap']:.2f}")
        
        print(f"\n{'Order Book:':<20}")
        print(f"  Bid Volume: {squeeze_data['bid_volume']:,}")
        print(f"  Ask Volume: {squeeze_data['ask_volume']:,}")
        print(f"  Spread: {squeeze_data['spread_pct']:.2f}%")
        
        print(f"\n{'Tape Analysis:':<20}")
        print(f"  Volume Imbalance: {squeeze_data['volume_imbalance']:+.1%}")
        
        print(f"\n{'Detected Signals:':<20}")
        for signal in signals:
            print(f"  ✓ {signal.replace('_', ' ')}")
        
        print("\n" + "-"*80)
        print("📍 ACTION REQUIRED:")
        print(f"   Place MARKET BUY order for {symbol} at current price ${price:.2f}")
        print("-"*80)
        
        print("\n" + "🚨"*40 + "\n")
        
        # Audible alert (Windows beep)
        try:
            import winsound
            # Three beeps for attention
            for _ in range(3):
                winsound.Beep(1500, 300)
                time.sleep(0.2)
        except ImportError:
            # If winsound not available, just print
            print("\a" * 3)  # Terminal bell
    
    def stop_monitoring(self):
        """Stop pre-market monitoring"""
        self.monitoring = False
