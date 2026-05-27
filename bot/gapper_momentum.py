"""
Gapper Detection & Momentum Scalping Module

Identifies daily gappers (stocks that gap up/down at market open) and
rides momentum for maximum scalping gains.

Gap Types:
- Full Gap: Opens completely above/below previous close with no overlap
- Partial Gap: Opens with a significant gap but may have some overlap
- Breakaway Gap: Gap with strong volume confirming momentum

Momentum Indicators:
- Volume surge (5x+ average)
- Price action velocity
- Level 2 order book imbalance
- Time & Sales momentum
"""

import time
from datetime import datetime, time as dt_time
import requests
from collections import deque


class GapperMomentumScalper:
    """Detects gappers and rides momentum for scalping opportunities"""
    
    def __init__(self, auth_manager):
        """
        Initialize the gapper momentum scalper
        
        Args:
            auth_manager: Authenticated AuthenticationManager instance
        """
        self.auth_manager = auth_manager
        self.base_url = "https://api.schwabapi.com/marketdata/v1"
        
        # Gap detection criteria
        self.min_gap_percent = 3.0  # Minimum 3% gap
        self.min_volume_multiplier = 3.0  # 3x average volume
        self.min_price = 0.0001  # Any price (no minimum)
        self.max_price = 20.0  # Maximum $20 for scalping
        
        # Scanner presets (based on your ThinkorSwim scanners)
        self.scanner_presets = {
            'daily_gain': 10.0,    # Scanner 1: ((close - close[1]) / close[1]) * 100 > 10
            'gap_up': 10.0,        # Scanner 2: ((open - close[1]) / close[1]) * 100 > 10
            'breakout_days': 100   # Scanner 3: close > highest(close, 100)[1]
        }
        
        # Active scanner mode ('aggressive', 'moderate', 'conservative', 'custom')
        self.scanner_mode = 'moderate'
        
        # Premarket monitoring
        self.monitor_premarket = True  # Monitor premarket for gappers
        self.premarket_gappers = {}  # Track premarket gap data
        
        # Scalping parameters
        self.momentum_window = 20  # Track last 20 price points
        self.quick_profit_target = 0.015  # 1.5% quick profit for scalps
        self.momentum_profit_target = 0.03  # 3% for strong momentum
        self.tight_stop_loss = 0.01  # 1% stop loss for scalps
        
        # Momentum tracking
        self.tracked_gappers = {}  # symbol -> gap data
        self.momentum_history = {}  # symbol -> price history for velocity
    
    def set_scanner_mode(self, mode='moderate', custom_settings=None):
        """
        Set scanner mode with different thresholds
        
        Args:
            mode: 'aggressive', 'moderate', 'conservative', or 'custom'
            custom_settings: Dict with 'daily_gain', 'gap_up', 'breakout_days' if mode='custom'
        """
        self.scanner_mode = mode
        
        if mode == 'aggressive':
            # Lower thresholds for more opportunities
            self.scanner_presets['daily_gain'] = 5.0
            self.scanner_presets['gap_up'] = 5.0
            self.min_gap_percent = 2.0
            self.min_volume_multiplier = 3.0
            print(f"[GAPPER] Scanner mode set to AGGRESSIVE (5% thresholds, 3x volume)")
            
        elif mode == 'conservative':
            # Higher thresholds for quality over quantity
            self.scanner_presets['daily_gain'] = 15.0
            self.scanner_presets['gap_up'] = 15.0
            self.min_gap_percent = 5.0
            self.min_volume_multiplier = 8.0
            print(f"[GAPPER] Scanner mode set to CONSERVATIVE (15% thresholds, 8x volume)")
            
        elif mode == 'moderate':
            # Your original settings (10% thresholds)
            self.scanner_presets['daily_gain'] = 10.0
            self.scanner_presets['gap_up'] = 10.0
            self.min_gap_percent = 3.0
            self.min_volume_multiplier = 5.0
            print(f"[GAPPER] Scanner mode set to MODERATE (10% thresholds, 5x volume)")
            
        elif mode == 'custom' and custom_settings:
            # Use custom settings
            if 'daily_gain' in custom_settings:
                self.scanner_presets['daily_gain'] = custom_settings['daily_gain']
            if 'gap_up' in custom_settings:
                self.scanner_presets['gap_up'] = custom_settings['gap_up']
            if 'breakout_days' in custom_settings:
                self.scanner_presets['breakout_days'] = custom_settings['breakout_days']
            print(f"[GAPPER] Scanner mode set to CUSTOM")
        
        return self.scanner_presets
    
    def _is_otc_stock(self, symbol, quote_data):
        """
        Check if stock is an OTC (Over-The-Counter) stock
        
        Args:
            symbol: Stock symbol
            quote_data: Quote data dictionary
            
        Returns:
            bool: True if stock is OTC
        """
        # Check for common OTC symbol patterns
        otc_suffixes = ['.PK', '.OB', 'F', 'Y']
        for suffix in otc_suffixes:
            if symbol.endswith(suffix):
                return True
        
        # Check exchange information from quote data
        exchange = quote_data.get('exchangeName', '').upper()
        security_status = quote_data.get('securityStatus', '').upper()
        asset_main_type = quote_data.get('assetMainType', '').upper()
        
        # Common OTC exchanges and status indicators
        otc_indicators = ['OTC', 'PINK', 'OTCBB', 'GREY', 'OTCQB', 'OTCQX']
        for indicator in otc_indicators:
            if indicator in exchange or indicator in security_status:
                return True
        
        # Check if asset type indicates OTC
        if asset_main_type and 'OTC' in asset_main_type:
            return True
        
        return False
    
    def scan_for_gappers(self, max_scan=200, scanner_mode=None, premarket=False):
        """
        Scan market for stocks that gapped at open
        
        Args:
            max_scan: Maximum number of stocks to scan
            scanner_mode: 'aggressive', 'moderate', 'conservative', or None for default
            premarket: If True, scan for premarket gappers
            
        Returns:
            list: Gapper stocks with momentum potential
        """
        if scanner_mode:
            self.scanner_mode = scanner_mode
        
        market_status = "PREMARKET" if premarket else "MARKET HOURS"
        print("\n" + "="*80)
        print(f"GAPPER MOMENTUM SCANNER - Mode: {self.scanner_mode.upper()} [{market_status}]")
        print("="*80)
        print(f"Scanner Conditions (Your ThinkorSwim Formulas):")
        print(f"  1️⃣ Daily Gain: ((close - close[1]) / close[1]) * 100 > {self.scanner_presets['daily_gain']}")
        print(f"  2️⃣ Gap Up: ((open - close[1]) / close[1]) * 100 > {self.scanner_presets['gap_up']}")
        print(f"  3️⃣ Breakout: close > highest(close, {self.scanner_presets['breakout_days']})[1]")
        print(f"\nFilters:")
        print(f"  ✓ Gap Size: {self.min_gap_percent}% or higher")
        print(f"  ✓ Volume: {self.min_volume_multiplier}x average or higher")
        print(f"  ✓ Price: Under ${self.max_price}")
        print(f"  ✓ Momentum: Strong directional movement")
        print(f"  ✓ No OTC Stocks: Excluded from results")
        print("="*80)
        
        # Get market movers (gainers and losers)
        movers = self._get_market_movers()
        print(f"\n[GAPPER] Scanning {len(movers)} potential candidates...")
        
        gappers = []
        
        for symbol in movers[:max_scan]:
            try:
                gap_data = self._analyze_gap(symbol)
                
                if gap_data:
                    # Check if OTC stock - skip if it is
                    if self._is_otc_stock(symbol, gap_data.get('quote_data', {})):
                        continue
                    
                    # Get scanner results for display
                    scanner_results = gap_data.get('scanner_results', {})
                    scanner_icons = []
                    if scanner_results.get('daily_gain'):
                        scanner_icons.append('1️⃣')
                    if scanner_results.get('gap_up'):
                        scanner_icons.append('2️⃣')
                    if scanner_results.get('breakout'):
                        scanner_icons.append('3️⃣')
                    scanner_str = ''.join(scanner_icons) if scanner_icons else '⚪'
                    
                    # Only add if meets ALL criteria (including price < $20)
                    if self._meets_gapper_criteria(gap_data):
                        # Apply scanner preset criteria
                        if self._meets_scanner_criteria(gap_data):
                            gappers.append(gap_data)
                            
                            # Store for tracking
                            if premarket:
                                self.premarket_gappers[symbol] = gap_data
                            self.tracked_gappers[symbol] = gap_data
                            self.momentum_history[symbol] = deque(maxlen=self.momentum_window)
                            
                            print(f"[GAPPER] ✓ {symbol}: Gap={gap_data['gap_percent']:+.1f}%, "
                                  f"Type={gap_data['gap_type']}, "
                                  f"Price=${gap_data['current_price']:.2f}, "
                                  f"Volume={gap_data['volume_multiplier']:.1f}x, "
                                  f"Scanners={scanner_str}")
                    
            except Exception as e:
                continue
        
        # Sort by gap percentage (biggest gaps first), then momentum score as tiebreaker
        gappers.sort(key=lambda x: (abs(x['gap_percent']), x['momentum_score']), reverse=True)
        
        print(f"\n{'='*80}")
        print(f"FOUND {len(gappers)} GAPPERS WITH MOMENTUM POTENTIAL")
        print(f"{'='*80}")
        
        # Display top 3 gappers for comparison - shows we're picking the BEST one
        if len(gappers) > 0:
            print(f"\n🏆 TOP GAPPERS (Best to Worst by Gap %):")
            for i, gap in enumerate(gappers[:min(3, len(gappers))], 1):
                print(f"  {i}. {gap['symbol']:6} | Gap: {gap['gap_percent']:+6.2f}% | "
                      f"Volume: {gap['volume_multiplier']:.1f}x | Score: {gap['momentum_score']:5.1f}")
            
            print(f"\n🎯 SELECTED: {gappers[0]['symbol']} (Largest Gap: {gappers[0]['gap_percent']:+.1f}%)")
            print(f"{'='*80}\n")
        
        # Display detailed info for top gappers
        for i, gap in enumerate(gappers[:5], 1):
            scanner_results = gap.get('scanner_results', {})
            scanner_matches = []
            if scanner_results.get('daily_gain'):
                scanner_matches.append(f"Daily Gain: {scanner_results['daily_gain_pct']:.1f}%")
            if scanner_results.get('gap_up'):
                scanner_matches.append(f"Gap Up: {scanner_results['gap_up_pct']:.1f}%")
            if scanner_results.get('breakout'):
                scanner_matches.append("Near 52W High")
            
            print(f"\n#{i} - {gap['symbol']} ({gap['direction']})")
            print(f"   Gap: {gap['gap_percent']:+.2f}% ({gap['gap_type']})")
            print(f"   Current Price: ${gap['current_price']:.2f}")
            print(f"   Previous Close: ${gap['prev_close']:.2f}")
            print(f"   Volume: {gap['volume_multiplier']:.1f}x average")
            print(f"   Momentum Score: {gap['momentum_score']:.1f}/100")
            print(f"   ✅ Scanner Matches: {', '.join(scanner_matches) if scanner_matches else 'Base criteria only'}")
            
            if gap['direction'] == 'UP':
                print(f"   🎯 LONG Scalp Target: ${gap['scalp_target']:.2f} (+{self.quick_profit_target*100:.1f}%)")
                print(f"   🎯 Momentum Target: ${gap['momentum_target']:.2f} (+{self.momentum_profit_target*100:.1f}%)")
            else:
                print(f"   🎯 SHORT Scalp Target: ${gap['scalp_target']:.2f} (-{self.quick_profit_target*100:.1f}%)")
                print(f"   🎯 Momentum Target: ${gap['momentum_target']:.2f} (-{self.momentum_profit_target*100:.1f}%)")
            
            print(f"   🛑 Stop Loss: ${gap['stop_loss']:.2f} ({self.tight_stop_loss*100:.1f}%)")
        
        return gappers
    
    def analyze_momentum_signal(self, symbol, current_price, level2_data=None, tape_data=None):
        """
        Analyze real-time momentum for scalping signals
        
        Args:
            symbol: Stock symbol
            current_price: Current price
            level2_data: Level 2 order book data (optional)
            tape_data: Time & Sales data (optional)
            
        Returns:
            dict: Momentum signal with entry/exit recommendations
        """
        if symbol not in self.tracked_gappers:
            return None
        
        gap_data = self.tracked_gappers[symbol]
        
        # Update momentum history
        timestamp = time.time()
        self.momentum_history[symbol].append({
            'price': current_price,
            'timestamp': timestamp
        })
        
        # Calculate momentum metrics
        momentum = self._calculate_momentum(symbol, current_price)
        
        # Add Level 2 and tape analysis if available
        if level2_data:
            momentum['level2_imbalance'] = self._analyze_level2_momentum(level2_data)
        
        if tape_data:
            momentum['tape_momentum'] = self._analyze_tape_momentum(tape_data)
        
        # Generate signal
        signal = self._generate_scalping_signal(symbol, gap_data, momentum, current_price)
        
        return signal
    
    def _get_market_movers(self):
        """Get list of market movers (gainers and losers) from multiple indices"""
        movers = []
        seen = set()  # Track unique symbols
        
        try:
            token = self.auth_manager.get_access_token()
            if not token:
                return []
            
            headers = {
                'Authorization': f'Bearer {token}',
                'Accept': 'application/json'
            }
            
            # Scan multiple indices to get broader coverage
            indices = [
                '$DJI',     # Dow Jones Industrial Average
                '$COMPX',   # NASDAQ Composite
                '$SPX.X',   # S&P 500
                '$RUT.X'    # Russell 2000 (small caps - better for gappers)
            ]
            
            for index in indices:
                # Get top gainers
                url = f"{self.base_url}/movers/{index}"
                params = {
                    'sort': 'PERCENT_CHANGE_UP',
                    'frequency': 0  # 0 = 1 min for realtime scanning
                }
                
                try:
                    response = requests.get(url, headers=headers, params=params)
                    if response.status_code == 200:
                        data = response.json()
                        for item in data.get('screeners', []):
                            symbol = item.get('symbol')
                            if symbol and symbol not in seen:
                                movers.append(symbol)
                                seen.add(symbol)
                except:
                    continue
                
                # Get top losers (for gap down opportunities)
                params['sort'] = 'PERCENT_CHANGE_DOWN'
                try:
                    response = requests.get(url, headers=headers, params=params)
                    if response.status_code == 200:
                        data = response.json()
                        for item in data.get('screeners', []):
                            symbol = item.get('symbol')
                            if symbol and symbol not in seen:
                                movers.append(symbol)
                                seen.add(symbol)
                except:
                    continue
                    
        except Exception as e:
            print(f"[GAPPER] Error getting movers: {e}")
        
        print(f"[GAPPER] Collected {len(movers)} unique stocks from market movers")
        return movers
    
    def _analyze_gap(self, symbol):
        """Analyze if stock has gapped and gather gap data"""
        try:
            token = self.auth_manager.get_access_token()
            if not token:
                return None
            
            headers = {
                'Authorization': f'Bearer {token}',
                'Accept': 'application/json'
            }
            
            # Get quote data
            url = f"{self.base_url}/quotes"
            params = {'symbols': symbol, 'fields': 'quote,fundamental'}
            response = requests.get(url, headers=headers, params=params)
            
            if response.status_code != 200:
                return None
            
            data = response.json()
            if symbol not in data:
                return None
            
            quote = data[symbol].get('quote', {})
            fundamental = data[symbol].get('fundamental', {})
            
            current_price = quote.get('lastPrice', 0)
            prev_close = quote.get('closePrice', 0)
            open_price = quote.get('openPrice', 0)
            high_price = quote.get('highPrice', 0)
            low_price = quote.get('lowPrice', 0)
            volume = quote.get('totalVolume', 0)
            avg_volume = fundamental.get('avg10DaysVolume', 0) or quote.get('volatility', 0)
            high_52week = fundamental.get('high52', 0) or quote.get('52WkHigh', 0)
            
            if not all([current_price, prev_close, open_price]):
                return None
            
            # Calculate gap
            gap_dollars = open_price - prev_close
            gap_percent = (gap_dollars / prev_close) * 100
            
            # Determine gap type
            gap_type = self._classify_gap_type(
                open_price, prev_close, high_price, low_price, current_price
            )
            
            # Calculate volume multiplier
            volume_multiplier = volume / avg_volume if avg_volume > 0 else 0
            
            # Determine direction
            direction = 'UP' if gap_percent > 0 else 'DOWN'
            
            # Calculate momentum score (0-100)
            momentum_score = self._calculate_initial_momentum_score(
                abs(gap_percent), volume_multiplier, current_price, open_price, direction
            )
            
            # Calculate targets
            if direction == 'UP':
                scalp_target = current_price * (1 + self.quick_profit_target)
                momentum_target = current_price * (1 + self.momentum_profit_target)
                stop_loss = current_price * (1 - self.tight_stop_loss)
            else:
                scalp_target = current_price * (1 - self.quick_profit_target)
                momentum_target = current_price * (1 - self.momentum_profit_target)
                stop_loss = current_price * (1 + self.tight_stop_loss)
            
            return {
                'symbol': symbol,
                'current_price': current_price,
                'open_price': open_price,
                'prev_close': prev_close,
                'high': high_price,
                'low': low_price,
                'gap_dollars': gap_dollars,
                'gap_percent': gap_percent,
                'gap_type': gap_type,
                'direction': direction,
                'volume': volume,
                'volume_multiplier': volume_multiplier,
                'momentum_score': momentum_score,
                'scalp_target': scalp_target,
                'momentum_target': momentum_target,
                'stop_loss': stop_loss,
                'high_52week': high_52week,
                'quote_data': quote  # Store for OTC checking
            }
            
        except Exception as e:
            return None
    
    def _meets_gapper_criteria(self, gap_data):
        """Check if gap meets basic criteria for tracking"""
        return (
            abs(gap_data['gap_percent']) >= self.min_gap_percent and
            gap_data['volume_multiplier'] >= self.min_volume_multiplier and
            self.min_price <= gap_data['current_price'] <= self.max_price and
            gap_data['momentum_score'] >= 40  # At least 40/100 momentum score
        )
    
    def _meets_scanner_criteria(self, gap_data):
        """
        Check if stock meets your ThinkorSwim scanner criteria
        
        Implements your 3 scanner conditions:
        1. ((close - close[1]) / close[1]) * 100 > 10 (Daily Gain)
        2. ((open - close[1]) / close[1]) * 100 > 10 (Gap Up)
        3. close > highest(close, 100)[1] (Breakout)
        """
        current_price = gap_data['current_price']
        open_price = gap_data['open_price']
        prev_close = gap_data['prev_close']
        high_52week = gap_data.get('high_52week', 0)
        
        # Scanner 1: Daily Gain - ((close - close[1]) / close[1]) * 100 > 10
        daily_gain_pct = ((current_price - prev_close) / prev_close) * 100
        scanner1_pass = daily_gain_pct > self.scanner_presets['daily_gain']
        
        # Scanner 2: Gap Up - ((open - close[1]) / close[1]) * 100 > 10
        gap_up_pct = ((open_price - prev_close) / prev_close) * 100
        scanner2_pass = abs(gap_up_pct) > self.scanner_presets['gap_up']  # Allow gap down too
        
        # Scanner 3: Breakout - close > highest(close, 100)[1]
        # Using 52-week high as proxy for 100-day high (within 2%)
        scanner3_pass = current_price >= high_52week * 0.98 if high_52week > 0 else False
        
        # Store scanner results in gap_data
        gap_data['scanner_results'] = {
            'daily_gain': scanner1_pass,
            'gap_up': scanner2_pass,
            'breakout': scanner3_pass,
            'daily_gain_pct': daily_gain_pct,
            'gap_up_pct': gap_up_pct,
            'near_52w_high': current_price >= high_52week * 0.98 if high_52week > 0 else False
        }
        
        # Apply mode-specific criteria
        if self.scanner_mode == 'aggressive':
            # Pass if ANY scanner condition is met
            return scanner1_pass or scanner2_pass or scanner3_pass
        elif self.scanner_mode == 'moderate':
            # Pass if gap up OR (daily gain AND good volume)
            return scanner2_pass or (scanner1_pass and gap_data['volume_multiplier'] >= 5.0)
        elif self.scanner_mode == 'conservative':
            # Pass if BOTH gap up AND daily gain are met
            return scanner1_pass and scanner2_pass
        else:  # custom
            # Use default criteria - gap up or daily gain
            return scanner1_pass or scanner2_pass
    
    def _classify_gap_type(self, open_price, prev_close, high, low, current):
        """Classify the type of gap"""
        gap_size = abs(open_price - prev_close) / prev_close
        
        # Full gap (no overlap)
        if open_price > prev_close and low > prev_close:
            return "FULL GAP UP"
        elif open_price < prev_close and high < prev_close:
            return "FULL GAP DOWN"
        
        # Partial gap (some overlap)
        if gap_size > 0.05:  # 5%+ gap
            return "BREAKAWAY GAP"
        elif gap_size > 0.03:  # 3-5% gap
            return "PARTIAL GAP"
        
        return "MINOR GAP"
    
    def _meets_gapper_criteria(self, gap_data):
        """Check if gap meets criteria for tracking"""
        return (
            abs(gap_data['gap_percent']) >= self.min_gap_percent and
            gap_data['volume_multiplier'] >= self.min_volume_multiplier and
            self.min_price <= gap_data['current_price'] <= self.max_price and
            gap_data['momentum_score'] >= 50  # At least 50/100 momentum score
        )
    
    def _calculate_initial_momentum_score(self, gap_pct, vol_mult, current, open_price, direction):
        """Calculate initial momentum score (0-100) - prioritizes gap size"""
        score = 0
        
        # Gap size contribution (max 50 points) - INCREASED to prioritize bigger gaps
        score += min(gap_pct * 2.5, 50)
        
        # Volume contribution (max 25 points) - REDUCED
        score += min(vol_mult * 4, 25)
        
        # Price action confirmation (max 25 points) - REDUCED
        price_move = (current - open_price) / open_price * 100
        
        if direction == 'UP':
            # For gap up, we want price to continue higher
            if price_move > 0:
                score += min(price_move * 8, 25)
            else:
                score += max(price_move * 8, -15)  # Penalty for fading
        else:
            # For gap down, we want price to continue lower
            if price_move < 0:
                score += min(abs(price_move) * 8, 25)
            else:
                score += max(price_move * -8, -15)  # Penalty for recovering
        
        return max(0, min(100, score))
    
    def _calculate_momentum(self, symbol, current_price):
        """Calculate real-time momentum metrics"""
        history = list(self.momentum_history[symbol])
        
        if len(history) < 2:
            return {
                'velocity': 0,
                'acceleration': 0,
                'trend': 'NEUTRAL'
            }
        
        # Calculate velocity (price change rate)
        time_span = history[-1]['timestamp'] - history[0]['timestamp']
        price_change = current_price - history[0]['price']
        velocity = (price_change / history[0]['price']) * 100 / max(time_span, 1)
        
        # Calculate acceleration (change in velocity)
        if len(history) >= 10:
            mid_point = len(history) // 2
            first_half_velocity = (history[mid_point]['price'] - history[0]['price']) / history[0]['price']
            second_half_velocity = (current_price - history[mid_point]['price']) / history[mid_point]['price']
            acceleration = second_half_velocity - first_half_velocity
        else:
            acceleration = 0
        
        # Determine trend
        if velocity > 0.1:
            trend = 'STRONG UP'
        elif velocity > 0.05:
            trend = 'UP'
        elif velocity < -0.1:
            trend = 'STRONG DOWN'
        elif velocity < -0.05:
            trend = 'DOWN'
        else:
            trend = 'NEUTRAL'
        
        return {
            'velocity': velocity,
            'acceleration': acceleration,
            'trend': trend,
            'strength': abs(velocity) * 100
        }
    
    def _analyze_level2_momentum(self, level2_data):
        """Analyze Level 2 order book for momentum confirmation"""
        if not level2_data:
            return {'imbalance': 0, 'signal': 'NEUTRAL'}
        
        # Calculate bid/ask imbalance
        total_bid_size = sum([bid.get('size', 0) for bid in level2_data.get('bids', [])])
        total_ask_size = sum([ask.get('size', 0) for ask in level2_data.get('asks', [])])
        
        if total_bid_size + total_ask_size == 0:
            return {'imbalance': 0, 'signal': 'NEUTRAL'}
        
        imbalance = (total_bid_size - total_ask_size) / (total_bid_size + total_ask_size)
        
        # Strong buy pressure
        if imbalance > 0.3:
            signal = 'STRONG BUY PRESSURE'
        elif imbalance > 0.15:
            signal = 'BUY PRESSURE'
        # Strong sell pressure
        elif imbalance < -0.3:
            signal = 'STRONG SELL PRESSURE'
        elif imbalance < -0.15:
            signal = 'SELL PRESSURE'
        else:
            signal = 'NEUTRAL'
        
        return {'imbalance': imbalance, 'signal': signal}
    
    def _analyze_tape_momentum(self, tape_data):
        """Analyze Time & Sales tape for momentum"""
        if not tape_data:
            return {'momentum': 'NEUTRAL', 'aggression': 0}
        
        # Analyze recent trades
        buy_volume = 0
        sell_volume = 0
        
        for trade in tape_data:
            size = trade.get('size', 0)
            # Determine if buy or sell based on price relative to bid/ask
            # This is simplified - actual implementation would need bid/ask comparison
            if trade.get('type') == 'BUY':
                buy_volume += size
            else:
                sell_volume += size
        
        total = buy_volume + sell_volume
        if total == 0:
            return {'momentum': 'NEUTRAL', 'aggression': 0}
        
        aggression = (buy_volume - sell_volume) / total
        
        if aggression > 0.3:
            momentum = 'AGGRESSIVE BUYING'
        elif aggression > 0.15:
            momentum = 'BUYING'
        elif aggression < -0.3:
            momentum = 'AGGRESSIVE SELLING'
        elif aggression < -0.15:
            momentum = 'SELLING'
        else:
            momentum = 'NEUTRAL'
        
        return {'momentum': momentum, 'aggression': aggression}
    
    def scan_premarket_gappers(self, max_scan=200, scanner_mode=None):
        """
        Scan for gappers in premarket hours
        
        This method specifically looks for stocks showing gap potential
        before market open, allowing traders to prepare for market open momentum.
        
        Args:
            max_scan: Maximum number of stocks to scan
            scanner_mode: 'aggressive', 'moderate', 'conservative', or None for default
            
        Returns:
            list: Premarket gapper stocks
        """
        print("\n" + "="*80)
        print("🌅 PREMARKET GAPPER SCANNER")
        print("="*80)
        print(f"Scanning for stocks showing gap potential before market open...")
        print(f"These stocks may have strong momentum at the open.")
        print("="*80 + "\n")
        
        # Use the regular scanner but mark as premarket
        gappers = self.scan_for_gappers(
            max_scan=max_scan, 
            scanner_mode=scanner_mode, 
            premarket=True
        )
        
        if gappers:
            print(f"\n📊 PREMARKET GAPPERS IDENTIFIED: {len(gappers)}")
            print(f"These stocks are primed for momentum at market open!\n")
            
            for i, gap in enumerate(gappers[:5], 1):
                print(f"{i}. {gap['symbol']:6} | Gap: {gap['gap_percent']:+6.2f}% | "
                      f"Price: ${gap['current_price']:6.2f} | "
                      f"Volume: {gap['volume_multiplier']:.1f}x")
        else:
            print(f"\n⚠️  No premarket gappers found matching criteria.")
            print(f"   Try adjusting scanner mode to 'aggressive' for more results.\n")
        
        return gappers
    
    def get_premarket_gapper_summary(self):
        """
        Get summary of premarket gappers being tracked
        
        Returns:
            dict: Summary of premarket gappers
        """
        if not self.premarket_gappers:
            return {
                'count': 0,
                'gappers': [],
                'message': 'No premarket gappers currently tracked'
            }
        
        summary = {
            'count': len(self.premarket_gappers),
            'gappers': [],
            'message': f'{len(self.premarket_gappers)} premarket gapper(s) tracked'
        }
        
        for symbol, gap_data in self.premarket_gappers.items():
            summary['gappers'].append({
                'symbol': symbol,
                'gap_percent': gap_data['gap_percent'],
                'direction': gap_data['direction'],
                'momentum_score': gap_data['momentum_score'],
                'current_price': gap_data['current_price']
            })
        
        # Sort by momentum score
        summary['gappers'].sort(key=lambda x: x['momentum_score'], reverse=True)
        
        return summary
    
    def _generate_scalping_signal(self, symbol, gap_data, momentum, current_price):
        """Generate scalping entry/exit signal"""
        direction = gap_data['direction']
        
        # Calculate confidence based on alignment
        confidence = 50  # Base confidence
        
        # Momentum alignment
        if direction == 'UP':
            if momentum['trend'] in ['UP', 'STRONG UP']:
                confidence += 20
            if momentum.get('level2_imbalance', {}).get('imbalance', 0) > 0.15:
                confidence += 15
            if 'BUYING' in momentum.get('tape_momentum', {}).get('momentum', ''):
                confidence += 15
        else:
            if momentum['trend'] in ['DOWN', 'STRONG DOWN']:
                confidence += 20
            if momentum.get('level2_imbalance', {}).get('imbalance', 0) < -0.15:
                confidence += 15
            if 'SELLING' in momentum.get('tape_momentum', {}).get('momentum', ''):
                confidence += 15
        
        # Determine action
        if confidence >= 80:
            action = 'STRONG ENTRY'
        elif confidence >= 70:
            action = 'ENTRY'
        elif confidence >= 60:
            action = 'WATCH'
        else:
            action = 'WAIT'
        
        # Calculate distance to targets
        if direction == 'UP':
            scalp_distance = ((gap_data['scalp_target'] - current_price) / current_price) * 100
            momentum_distance = ((gap_data['momentum_target'] - current_price) / current_price) * 100
        else:
            scalp_distance = ((current_price - gap_data['scalp_target']) / current_price) * 100
            momentum_distance = ((current_price - gap_data['momentum_target']) / current_price) * 100
        
        return {
            'symbol': symbol,
            'action': action,
            'direction': direction,
            'confidence': confidence,
            'current_price': current_price,
            'entry_price': current_price,
            'scalp_target': gap_data['scalp_target'],
            'scalp_distance': scalp_distance,
            'momentum_target': gap_data['momentum_target'],
            'momentum_distance': momentum_distance,
            'stop_loss': gap_data['stop_loss'],
            'momentum': momentum,
            'timestamp': datetime.now().strftime('%H:%M:%S')
        }
    
    def should_remove_stock(self, symbol, current_price):
        """
        Determine if a stock should be removed from watchlist due to lost momentum
        
        Args:
            symbol: Stock symbol to check
            current_price: Current price of the stock
            
        Returns:
            tuple: (should_remove: bool, reason: str)
        """
        if symbol not in self.tracked_gappers:
            return (False, "Not tracked")
        
        gap_data = self.tracked_gappers[symbol]
        
        # Check if momentum has stalled
        if symbol in self.momentum_history and len(self.momentum_history[symbol]) >= 10:
            history = list(self.momentum_history[symbol])
            recent_prices = [p['price'] for p in history[-10:]]
            
            # Calculate price change over last 10 updates
            price_change = (recent_prices[-1] - recent_prices[0]) / recent_prices[0] * 100
            
            # Remove if momentum has died (less than 0.5% movement in last 10 updates)
            if abs(price_change) < 0.5:
                return (True, f"Momentum stalled (only {price_change:+.2f}% movement)")
            
            # Check if price is moving against the gap direction
            if gap_data['direction'] == 'UP' and price_change < -1.0:
                return (True, f"Reversing down ({price_change:+.2f}%)")
            elif gap_data['direction'] == 'DOWN' and price_change > 1.0:
                return (True, f"Reversing up ({price_change:+.2f}%)")
        
        # Remove if stop loss hit
        if gap_data['direction'] == 'UP' and current_price <= gap_data['stop_loss']:
            return (True, f"Stop loss hit (${current_price:.2f} <= ${gap_data['stop_loss']:.2f})")
        elif gap_data['direction'] == 'DOWN' and current_price >= gap_data['stop_loss']:
            return (True, f"Stop loss hit (${current_price:.2f} >= ${gap_data['stop_loss']:.2f})")
        
        # Remove if scalp target hit (take profits)
        if gap_data['direction'] == 'UP' and current_price >= gap_data['scalp_target']:
            return (True, f"Scalp target hit (${current_price:.2f} >= ${gap_data['scalp_target']:.2f})")
        elif gap_data['direction'] == 'DOWN' and current_price <= gap_data['scalp_target']:
            return (True, f"Scalp target hit (${current_price:.2f} <= ${gap_data['scalp_target']:.2f})")
        
        return (False, "Still active")
    
    def rescan_and_update_watchlist(self, max_new_stocks=10):
        """
        Rescan for new gappers and return list of stocks to add/remove
        
        Args:
            max_new_stocks: Maximum number of new stocks to scan for
            
        Returns:
            dict: {'add': [gapper_data_list], 'remove': [symbols], 'keep': [symbols]}
        """
        print(f"\n[RESCAN] 🔄 Rescanning for new gappers and checking momentum...")
        
        # Scan for new gappers
        new_gappers = self.scan_for_gappers(max_scan=100, premarket=False)
        
        # Get symbols and data of new gappers
        new_gappers_dict = {g['symbol']: g for g in new_gappers[:max_new_stocks]}
        current_symbols = set(self.tracked_gappers.keys())
        
        # Find stocks to add (in new scan but not currently tracked)
        to_add = []
        for symbol, gapper_data in new_gappers_dict.items():
            if symbol not in current_symbols:
                to_add.append(gapper_data)
                print(f"[RESCAN] ✅ Adding {symbol} to watchlist")
        
        # Find stocks to potentially remove (currently tracked but lost momentum)
        to_remove = []
        to_keep = []
        
        for symbol in current_symbols:
            if symbol in self.tracked_gappers:
                gap_data = self.tracked_gappers[symbol]
                should_remove, reason = self.should_remove_stock(symbol, gap_data.get('current_price', 0))
                
                if should_remove:
                    to_remove.append(symbol)
                    print(f"[RESCAN] ❌ Removing {symbol}: {reason}")
                    # Clean up tracking
                    if symbol in self.tracked_gappers:
                        del self.tracked_gappers[symbol]
                    if symbol in self.momentum_history:
                        del self.momentum_history[symbol]
                else:
                    to_keep.append(symbol)
        
        return {
            'add': to_add,
            'remove': to_remove,
            'keep': to_keep
        }
