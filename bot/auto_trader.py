"""
Automated Trading Execution Module

Automatically executes trades on gappers using Schwab API:
- Picks top gapper
- Enters position using Time & Sales momentum
- Monitors for peak momentum
- Exits when momentum starts to drop
"""

import time
import requests
from datetime import datetime, timezone, timedelta
from collections import deque


class AutoTrader:
    """Automated trade execution for gapper momentum"""
    
    def __init__(self, auth_manager, account_hash, gapper_scanner, tape_manager):
        """
        Initialize auto trader
        
        Args:
            auth_manager: Authenticated AuthenticationManager
            account_hash: Schwab account hash
            gapper_scanner: GapperMomentumScalper instance
            tape_manager: TimeAndSalesManager instance
        """
        self.auth_manager = auth_manager
        self.account_hash = account_hash
        self.gapper_scanner = gapper_scanner
        self.tape = tape_manager
        self.base_url = "https://api.schwabapi.com/trader/v1"
        
        # Trading state
        self.active_position = None
        self.entry_price = 0
        self.entry_time = None
        self.peak_price = 0
        self.peak_time = None
        self.momentum_history = deque(maxlen=10)  # Last 10 momentum readings
        
        # Trading parameters
        self.position_size = 100  # Default shares (overridden by capital calculation)
        self.capital_allocation_pct = 0.98  # Use 98% of available capital
        self.available_capital = 0  # Will be fetched from account
        self.momentum_drop_threshold = 0.3  # Exit when momentum drops 30%
        # NO TIME STOP - Exit based on momentum signals only for maximum profit flexibility
        self.trailing_stop_percent = 0.02  # 2% trailing stop from peak
        
        # Safety flags
        self.auto_trading_enabled = False
        self.paper_trading_mode = True  # Start in paper trading mode for safety
        self.max_trades_per_day = 2  # TWO trades per day: 1 premarket + 1 market hours
        self.trades_today = 0
        self.premarket_trades_today = 0  # Track premarket trades separately
        self.market_hours_trades_today = 0  # Track market hours trades separately
        self.last_trade_date = None
        self.market_open_time = None
        self.scanning_window_minutes = 30  # Scan for 30 min after open for best gapper
        self.allow_premarket_trading = True  # Enable premarket trading
        
        # Paper trading state
        self.paper_balance = 25000.00  # Starting paper trading balance
        self.paper_trades = []  # Track paper trades
        
        # Trade history tracking (for win/loss stats)
        self.trade_history = []  # Complete history with win/loss tracking
        self.starting_balance = 25000.00  # Starting balance for ROI calculation
        
    def enable_auto_trading(self, paper_trading=True):
        """
        Enable automatic trading
        
        Args:
            paper_trading: True for paper trading (simulated), False for live trading
        """
        self.auto_trading_enabled = True
        self.paper_trading_mode = paper_trading                
        # Reset daily trade counter
        self._check_and_reset_daily_counter()        # Reset daily trade counter
        self._check_and_reset_daily_counter()        
        # Get available capital
        if not paper_trading:
            self.available_capital = self._get_account_balance()
            if not self.available_capital:
                print("\n❌ Failed to retrieve account balance. Falling back to paper trading.")
                self.paper_trading_mode = True
                self.available_capital = self.paper_balance
        else:
            self.available_capital = self.paper_balance
        
        print("\n" + "="*80)
        if self.paper_trading_mode:
            print("📝 PAPER TRADING MODE ENABLED (Simulated Trades)")
        else:
            print("⚡ LIVE TRADING MODE ENABLED (Real Money!)")
        print("="*80)
        print(f"Available Capital: ${self.available_capital:,.2f}")
        print(f"Capital Allocation: {self.capital_allocation_pct*100:.0f}% per trade")
        print(f"Max Trades Per Day: {self.max_trades_per_day} (1 premarket + 1 market hours)")
        print(f"Momentum Drop Exit: {self.momentum_drop_threshold*100:.0f}%")
        print(f"Trailing Stop: {self.trailing_stop_percent*100:.1f}%")
        print(f"Exit Strategy: Momentum-based (no time limit)")
        print("="*80)
        
        if not self.paper_trading_mode:
            print("\n⚠️  WARNING: Bot will execute REAL trades on your account!")
            print("Make sure you have tested in paper trading first.")
        else:
            print("\n✅ Safe Mode: All trades are simulated (no real money)")
        print("="*80)
    
    def disable_auto_trading(self):
        """Disable automatic trading"""
        self.auto_trading_enabled = False
        print("\n[AUTO] ⏸️  Automatic trading disabled")
    
    def trade_top_gapper(self, gappers):
        """
        Execute trade on the top gapper
        
        Args:
            gappers: List of gapper data sorted by momentum score
            
        Returns:
            bool: True if trade executed, False otherwise
        """
        if not self.auto_trading_enabled:
            return False
        
        # Check if we can trade today
        can_trade, reason = self._can_trade_today()
        if not can_trade:
            print(f"\n[AUTO] 🛑 Cannot trade: {reason}")
            return False
        
        # Determine if premarket or market hours
        is_premarket = self._is_premarket()
        market_session = "PREMARKET" if is_premarket else "MARKET HOURS"
        print(f"\n[AUTO] 🌅 Trading Session: {market_session}")
        
        if self.active_position:
            print(f"\n[AUTO] ⏸️  Already in position: {self.active_position['symbol']}")
            return False
        
        if not gappers:
            print("\n[AUTO] ⚠️  No gappers available to trade")
            return False
        
        # Pick the top gapper
        top_gapper = gappers[0]
        symbol = top_gapper['symbol']
        current_price = top_gapper['current_price']
        direction = top_gapper['direction']
        
        print(f"\n{'='*80}")
        print(f"🎯 AUTOMATIC TRADE EXECUTION - {symbol}")
        print(f"{'='*80}")
        print(f"Gap: {top_gapper['gap_percent']:+.2f}% ({top_gapper['gap_type']})")
        print(f"Direction: {direction}")
        print(f"Current Price: ${current_price:.2f}")
        print(f"Momentum Score: {top_gapper['momentum_score']:.1f}/100")
        # Calculate position size using 98% of available capital
        max_capital = self.available_capital * self.capital_allocation_pct
        shares = int(max_capital / current_price)
        
        if shares < 1:
            print(f"[AUTO] ❌ Insufficient capital for trade - need ${current_price:.2f}, have ${self.available_capital:.2f}")
            return False
        
        position_value = shares * current_price
        
        print(f"\n[AUTO] 📊 Entry Signal Confirmed!")
        print(f"[AUTO] 💰 Position Sizing:")
        print(f"       Available Capital: ${self.available_capital:,.2f}")
        print(f"       Allocation (98%): ${max_capital:,.2f}")
        print(f"       Share Price: ${current_price:.2f}")
        print(f"       Shares to Buy: {shares:,}")
        print(f"       Position Value: ${position_value:,.2f}")
        print(f"\n[AUTO] 💰 Executing {direction} order: {shares} shares @ ${current_price:.2f}")
        
        # Execute the order (paper or live)
        if self.paper_trading_mode:
            order_result = self._place_paper_order(symbol, shares, current_price, direction)
        else:
            if direction == 'UP':
                order_result = self._place_buy_order(symbol, shares, current_price)
            else:
                return False
        
        if order_result:
            mode_str = "PAPER" if self.paper_trading_mode else "LIVE"
            self.active_position = {
                'symbol': symbol,
                'direction': direction,
                'shares': shares,
                'entry_price': current_price,
                'entry_time': datetime.now(),
                'order_id': order_result.get('orderId'),
                'gapper_data': top_gapper
            }
            self.entry_price = current_price
            self.entry_time = datetime.now()
            self.peak_price = current_price
            self.peak_time = datetime.now()
            
            print(f"\n[AUTO] ✅ {mode_str} {direction} ORDER PLACED: {symbol}")
            print(f"[AUTO] Entry: ${current_price:.2f} x {shares} shares")
            print(f"[AUTO] Total Value: ${current_price * shares:,.2f}")
            if self.paper_trading_mode:
                print(f"[AUTO] Paper Balance: ${self.available_capital:,.2f}")
            else:
                print(f"[AUTO] Order ID: {order_result.get('orderId')}")
            print(f"{'='*80}")
            
            return True
        else:
            print(f"[AUTO] ❌ Order failed to execute")
            return False
    
    def monitor_position(self):
        """
        Monitor active position and exit at optimal point
        
        Returns:
            bool: True if position exited, False if still holding
        """
        if not self.active_position:
            return False
        
        symbol = self.active_position['symbol']
        direction = self.active_position['direction']
        shares = self.active_position['shares']
        
        # Get current price
        current_price = self._get_current_price(symbol)
        if not current_price:
            return False
        
        # Calculate P&L
        if direction == 'UP':
            pnl = current_price - self.entry_price
            pnl_pct = (pnl / self.entry_price) * 100
        else:
            pnl = self.entry_price - current_price
            pnl_pct = (pnl / self.entry_price) * 100
        
        # Update peak price
        if direction == 'UP' and current_price > self.peak_price:
            self.peak_price = current_price
            self.peak_time = datetime.now()
        elif direction == 'DOWN' and current_price < self.peak_price:
            self.peak_price = current_price
            self.peak_time = datetime.now()
        
        # Get Time & Sales momentum
        momentum = self._get_current_momentum(symbol)
        if momentum:
            self.momentum_history.append(momentum)
        
        # Check exit conditions
        exit_reason = None
        hold_time = (datetime.now() - self.entry_time).total_seconds() / 60
        
        # 1. Trailing stop from peak
        if direction == 'UP':
            trail_stop = self.peak_price * (1 - self.trailing_stop_percent)
            if current_price <= trail_stop:
                exit_reason = f"TRAILING STOP (${trail_stop:.2f})"
        else:
            trail_stop = self.peak_price * (1 + self.trailing_stop_percent)
            if current_price >= trail_stop:
                exit_reason = f"TRAILING STOP (${trail_stop:.2f})"
        
        # 2. Momentum drop detection
        if len(self.momentum_history) >= 3:
            if self._detect_momentum_drop():
                exit_reason = "MOMENTUM DROP DETECTED"
        
        # 3. Stop loss (safety - 2% hard stop)
        stop_loss = self.entry_price * (1 - 0.02) if direction == 'UP' else self.entry_price * (1 + 0.02)
        if (direction == 'UP' and current_price <= stop_loss) or (direction == 'DOWN' and current_price >= stop_loss):
            exit_reason = f"STOP LOSS (${stop_loss:.2f})"
        
        # Display position status
        print(f"\n[AUTO] 📊 {symbol} Position Monitor:")
        print(f"       Entry: ${self.entry_price:.2f} | Current: ${current_price:.2f} | Peak: ${self.peak_price:.2f}")
        print(f"       P&L: {pnl_pct:+.2f}% (${pnl * shares:+,.2f}) | Hold Time: {hold_time:.1f} min")
        if momentum:
            print(f"       Momentum: {momentum['trend']} (Velocity: {momentum['velocity']:+.2f})")
        
        # Execute exit if triggered
        if exit_reason:
            print(f"\n[AUTO] 🚨 EXIT TRIGGER: {exit_reason}")
            self._exit_position(current_price, pnl_pct)
            return True
        
        return False
    
    def _wait_for_entry_signal(self, symbol, direction, timeout=30):
        """
        Wait for Time & Sales momentum confirmation
        
        Args:
            symbol: Stock symbol
            direction: 'UP' or 'DOWN'
            timeout: Seconds to wait for signal
            
        Returns:
            bool: True if entry signal confirmed
        """
        start_time = time.time()
        
        while (time.time() - start_time) < timeout:
            try:
                # Get Time & Sales data
                self.tape.get_time_and_sales(symbol)
                tape_analysis = self.tape.analyze_tape(symbol, window_minutes=1)
                
                if not tape_analysis:
                    time.sleep(1)
                    continue
                
                volume_imbalance = tape_analysis.get('volume_imbalance', 0)
                
                # Check for momentum alignment
                if direction == 'UP' and volume_imbalance > 0.4:
                    print(f"[AUTO] ✓ BUY momentum confirmed ({volume_imbalance:+.1%})")
                    return True
                elif direction == 'DOWN' and volume_imbalance < -0.4:
                    print(f"[AUTO] ✓ SELL momentum confirmed ({volume_imbalance:+.1%})")
                    return True
                
                time.sleep(1)
                
            except Exception as e:
                print(f"[AUTO] Error checking entry signal: {e}")
                time.sleep(1)
        
        print(f"[AUTO] ⏱️  Entry signal timeout ({timeout}s)")
        return False
    
    def _place_paper_order(self, symbol, quantity, price, direction):
        """
        Simulate a paper trade (no real execution)
        
        Args:
            symbol: Stock symbol
            quantity: Number of shares
            price: Entry price
            direction: 'UP' (long) or 'DOWN' (short)
            
        Returns:
            dict: Simulated order result
        """
        order_id = f"PAPER_{int(time.time())}"
        
        trade_record = {
            'order_id': order_id,
            'symbol': symbol,
            'direction': direction,
            'quantity': quantity,
            'entry_price': price,
            'entry_time': datetime.now(),
            'status': 'FILLED'
        }
        
        self.paper_trades.append(trade_record)
        
        return {
            'orderId': order_id,
            'status': 'FILLED (SIMULATED)'
        }
    
    def _check_and_reset_daily_counter(self):
        """Check if it's a new trading day and reset counter"""
        current_date = datetime.now().date()
        
        if self.last_trade_date is None or self.last_trade_date != current_date:
            self.trades_today = 0
            self.last_trade_date = current_date
            self.market_open_time = None
            print(f"[AUTO] 📅 New trading day: {current_date}")
            print(f"[AUTO] 🎯 Trade limit: {self.max_trades_per_day} trade(s) per day")
    
    def _is_premarket(self):
        """Check if we're in premarket hours (4:00 AM - 9:30 AM ET / 1:00 AM - 6:30 AM PT)"""
        now = datetime.now()
        current_time = now.time()
        
        # Premarket hours in YOUR LOCAL TIME (Pacific Time)
        # Premarket: 4:00 AM ET - 9:30 AM ET = 1:00 AM PT - 6:30 AM PT
        premarket_start = datetime.strptime('01:00', '%H:%M').time()  # 1:00 AM PT
        premarket_end = datetime.strptime('06:30', '%H:%M').time()    # 6:30 AM PT
        
        # Check if it's a weekday (Monday=0, Sunday=6)
        if now.weekday() >= 5:  # Saturday or Sunday
            return False
        
        return premarket_start <= current_time < premarket_end
    
    def _is_market_open(self):
        """Check if market is currently open (9:30 AM - 4:00 PM ET / 6:30 AM - 1:00 PM PT)"""
        now = datetime.now()
        current_time = now.time()
        
        # Market hours in YOUR LOCAL TIME (Pacific Time)
        # Market opens 9:30 AM ET = 6:30 AM PT
        # Market closes 4:00 PM ET = 1:00 PM PT
        market_open = datetime.strptime('06:30', '%H:%M').time()  # 6:30 AM PT
        market_close = datetime.strptime('13:00', '%H:%M').time()  # 1:00 PM PT
        
        # Check if it's a weekday (Monday=0, Sunday=6)
        if now.weekday() >= 5:  # Saturday or Sunday
            return False
        
        is_open = market_open <= current_time <= market_close
        
        # Track when market opened today
        if is_open and self.market_open_time is None:
            self.market_open_time = now
            print(f"[AUTO] 🔔 Market opened at {now.strftime('%H:%M:%S')} PT (9:30 AM ET)")
            print(f"[AUTO] 🔍 Scanning window: {self.scanning_window_minutes} minutes to find BEST gapper")
        
        return is_open
    
    def _is_in_scanning_window(self):
        """Check if we're in the scanning window after market open"""
        if not self.market_open_time:
            return False
        
        minutes_since_open = (datetime.now() - self.market_open_time).total_seconds() / 60
        return minutes_since_open <= self.scanning_window_minutes
    
    def _can_trade_today(self):
        """Check if we can still trade today"""
        self._check_and_reset_daily_counter()
        
        # Check if in premarket
        is_premarket = self._is_premarket()
        is_market_open = self._is_market_open()
        
        if is_premarket and self.allow_premarket_trading:
            # In premarket - check premarket trade limit
            if self.premarket_trades_today >= 1:
                return False, f"Premarket trade limit reached (1/1)"
            return True, "Ready to trade (PREMARKET)"
        elif is_market_open:
            # Market hours - check market hours trade limit
            if self.market_hours_trades_today >= 1:
                return False, f"Market hours trade limit reached (1/1)"
            return True, "Ready to trade (MARKET HOURS)"
        else:
            # Neither premarket nor market hours
            return False, "Market is closed"
        
        return True, "Ready to trade"
    
    def _get_account_balance(self):
        """
        Get available cash balance from Schwab account
        
        Returns:
            float: Available cash balance
        """
        try:
            token = self.auth_manager.get_access_token()
            if not token:
                return None
            
            headers = {
                'Authorization': f'Bearer {token}',
                'Accept': 'application/json'
            }
            
            url = f"{self.base_url}/accounts/{self.account_hash}"
            params = {'fields': 'positions'}
            response = requests.get(url, headers=headers, params=params)
            
            if response.status_code == 200:
                account_data = response.json()
                
                # Extract available cash
                if 'securitiesAccount' in account_data:
                    acct = account_data['securitiesAccount']
                    
                    # Try to get cash available for trading
                    current_balances = acct.get('currentBalances', {})
                    available_cash = current_balances.get('cashAvailableForTrading', 0)
                    
                    if available_cash > 0:
                        print(f"[AUTO] ✓ Account balance retrieved: ${available_cash:,.2f}")
                        return float(available_cash)
                    
                    # Fallback to other balance fields
                    available_cash = current_balances.get('availableFunds', 0)
                    if available_cash > 0:
                        return float(available_cash)
                
                return None
            else:
                print(f"[AUTO] ⚠️  Failed to get account balance: {response.status_code}")
                return None
                
        except Exception as e:
            print(f"[AUTO] ⚠️  Exception getting account balance: {e}")
            return None
    
    def _place_buy_order(self, symbol, quantity, limit_price):
        """Place a buy (long) order"""
        try:
            token = self.auth_manager.get_access_token()
            if not token:
                return None
            
            headers = {
                'Authorization': f'Bearer {token}',
                'Accept': 'application/json',
                'Content-Type': 'application/json'
            }
            
            # Create order payload
            order = {
                "orderType": "LIMIT",
                "session": "NORMAL",
                "duration": "DAY",
                "orderStrategyType": "SINGLE",
                "price": round(limit_price * 1.01, 2),  # 1% above current for immediate fill
                "orderLegCollection": [
                    {
                        "instruction": "BUY",
                        "quantity": quantity,
                        "instrument": {
                            "symbol": symbol,
                            "assetType": "EQUITY"
                        }
                    }
                ]
            }
            
            url = f"{self.base_url}/accounts/{self.account_hash}/orders"
            response = requests.post(url, headers=headers, json=order)
            
            if response.status_code in [200, 201]:
                order_id = response.headers.get('Location', '').split('/')[-1]
                return {'orderId': order_id, 'status': 'SUBMITTED'}
            else:
                print(f"[AUTO] Order error: {response.status_code} - {response.text}")
                return None
                
        except Exception as e:
            print(f"[AUTO] Exception placing buy order: {e}")
            return None
    
    def _place_short_order(self, symbol, quantity, limit_price):
        """Place a short (sell) order"""
        try:
            token = self.auth_manager.get_access_token()
            if not token:
                return None
            
            headers = {
                'Authorization': f'Bearer {token}',
                'Accept': 'application/json',
                'Content-Type': 'application/json'
            }
            
            order = {
                "orderType": "LIMIT",
                "session": "NORMAL",
                "duration": "DAY",
                "orderStrategyType": "SINGLE",
                "price": round(limit_price * 0.99, 2),  # 1% below current for immediate fill
                "orderLegCollection": [
                    {
                        "instruction": "SELL_SHORT",
                        "quantity": quantity,
                        "instrument": {
                            "symbol": symbol,
                            "assetType": "EQUITY"
                        }
                    }
                ]
            }
            
            url = f"{self.base_url}/accounts/{self.account_hash}/orders"
            response = requests.post(url, headers=headers, json=order)
            
            if response.status_code in [200, 201]:
                order_id = response.headers.get('Location', '').split('/')[-1]
                return {'orderId': order_id, 'status': 'SUBMITTED'}
            else:
                print(f"[AUTO] Order error: {response.status_code} - {response.text}")
                return None
                
        except Exception as e:
            print(f"[AUTO] Exception placing short order: {e}")
            return None
    
    def _exit_position(self, exit_price, pnl_pct):
        """Exit the active position"""
        if not self.active_position:
            return
        
        symbol = self.active_position['symbol']
        direction = self.active_position['direction']
        shares = self.active_position['shares']
        
        print(f"\n{'='*80}")
        print(f"🔔 EXITING POSITION: {symbol}")
        print(f"{'='*80}")
        
        if self.paper_trading_mode:
            # Paper trading exit
            order_id = f"PAPER_EXIT_{int(time.time())}"
            pnl_dollars = (exit_price - self.entry_price) * shares if direction == 'UP' else (self.entry_price - exit_price) * shares
            
            # Return capital to paper balance
            self.available_capital += (exit_price * shares)
            
            print(f"[AUTO] ✅ PAPER EXIT ORDER PLACED")
            print(f"[AUTO] Entry: ${self.entry_price:.2f} → Exit: ${exit_price:.2f}")
            print(f"[AUTO] P&L: {pnl_pct:+.2f}% (${pnl_dollars:+,.2f})")
            print(f"[AUTO] Peak: ${self.peak_price:.2f}")
            print(f"[AUTO] Paper Balance: ${self.available_capital:,.2f}")
            print(f"[AUTO] Order ID: {order_id}")
            print(f"{'='*80}\n")
            
            # Track paper trade result
            for trade in self.paper_trades:
                if trade['order_id'] == self.active_position.get('order_id'):
                    trade['exit_price'] = exit_price
                    trade['exit_time'] = datetime.now()
                    trade['pnl'] = pnl_dollars
                    trade['pnl_pct'] = pnl_pct
                    break
            
            # Increment trade counter based on session
            self.trades_today += 1
            # Check which session the trade was made in based on entry time
            if self.active_position and self.active_position.get('entry_time'):
                entry_time = self.active_position['entry_time'].time()
                premarket_end = datetime.strptime('06:30', '%H:%M').time()
                if entry_time < premarket_end:
                    self.premarket_trades_today += 1
                    print(f"[AUTO] 📊 Premarket trades: {self.premarket_trades_today}/1")
                else:
                    self.market_hours_trades_today += 1
                    print(f"[AUTO] 📊 Market hours trades: {self.market_hours_trades_today}/1")
            
            # Track in trade history
            trade_result = {
                'date': datetime.now().strftime('%Y-%m-%d'),
                'time': datetime.now().strftime('%H:%M:%S'),
                'symbol': symbol,
                'direction': direction,
                'shares': shares,
                'entry_price': self.entry_price,
                'exit_price': exit_price,
                'pnl_dollars': pnl_dollars,
                'pnl_percent': pnl_pct,
                'peak_price': self.peak_price,
                'hold_time': str(datetime.now() - self.entry_time).split('.')[0],
                'result': 'WIN' if pnl_dollars > 0 else 'LOSS' if pnl_dollars < 0 else 'BREAK-EVEN'
            }
            self.trade_history.append(trade_result)
            
            # Display running statistics
            self._display_trade_stats()
            
            # Clear position
            self.active_position = None
            self.momentum_history.clear()
            
            print(f"[AUTO] 📊 Total trades today: {self.trades_today}/{self.max_trades_per_day} (PM: {self.premarket_trades_today}/1, MH: {self.market_hours_trades_today}/1)")
            if self.trades_today >= self.max_trades_per_day:
                print(f"[AUTO] 🛑 Daily trade limit reached. No more trades until tomorrow.")
            
            return
        
        # Live trading exit
        try:
            token = self.auth_manager.get_access_token()
            if not token:
                print("[AUTO] ❌ Failed to get auth token for exit")
                return
            
            headers = {
                'Authorization': f'Bearer {token}',
                'Accept': 'application/json',
                'Content-Type': 'application/json'
            }
            
            # Create exit order (opposite of entry)
            if direction == 'UP':
                instruction = "SELL"
            else:
                instruction = "BUY_TO_COVER"
            
            order = {
                "orderType": "MARKET",
                "session": "NORMAL",
                "duration": "DAY",
                "orderStrategyType": "SINGLE",
                "orderLegCollection": [
                    {
                        "instruction": instruction,
                        "quantity": shares,
                        "instrument": {
                            "symbol": symbol,
                            "assetType": "EQUITY"
                        }
                    }
                ]
            }
            
            url = f"{self.base_url}/accounts/{self.account_hash}/orders"
            response = requests.post(url, headers=headers, json=order)
            
            if response.status_code in [200, 201]:
                order_id = response.headers.get('Location', '').split('/')[-1]
                
                # Calculate final P&L
                pnl_dollars = (exit_price - self.entry_price) * shares if direction == 'UP' else (self.entry_price - exit_price) * shares
                
                print(f"[AUTO] ✅ EXIT ORDER PLACED")
                print(f"[AUTO] Entry: ${self.entry_price:.2f} → Exit: ${exit_price:.2f}")
                print(f"[AUTO] P&L: {pnl_pct:+.2f}% (${pnl_dollars:+,.2f})")
                print(f"[AUTO] Peak: ${self.peak_price:.2f}")
                print(f"[AUTO] Order ID: {order_id}")
                print(f"{'='*80}\n")
                
                # Track in trade history
                trade_result = {
                    'date': datetime.now().strftime('%Y-%m-%d'),
                    'time': datetime.now().strftime('%H:%M:%S'),
                    'symbol': symbol,
                    'direction': direction,
                    'shares': shares,
                    'entry_price': self.entry_price,
                    'exit_price': exit_price,
                    'pnl_dollars': pnl_dollars,
                    'pnl_percent': pnl_pct,
                    'peak_price': self.peak_price,
                    'hold_time': str(datetime.now() - self.entry_time).split('.')[0],
                    'result': 'WIN' if pnl_dollars > 0 else 'LOSS' if pnl_dollars < 0 else 'BREAK-EVEN'
                }
                self.trade_history.append(trade_result)
                
                # Display running statistics
                self._display_trade_stats()
                
                # Increment trade counter
                self.trades_today += 1
                # Check which session the trade was made in
                entry_time = self.active_position['entry_time'].time()
                premarket_end = datetime.strptime('06:30', '%H:%M').time()
                if entry_time < premarket_end:
                    self.premarket_trades_today += 1
                else:
                    self.market_hours_trades_today += 1
                
                # Clear position
                self.active_position = None
                self.momentum_history.clear()
                
                print(f"[AUTO] 📊 Total trades today: {self.trades_today}/{self.max_trades_per_day} (PM: {self.premarket_trades_today}/1, MH: {self.market_hours_trades_today}/1)")
                if self.trades_today >= self.max_trades_per_day:
                    print(f"[AUTO] 🛑 Daily trade limit reached. No more trades until tomorrow.")
            else:
                print(f"[AUTO] ❌ Exit order failed: {response.status_code}")
                
        except Exception as e:
            print(f"[AUTO] ❌ Exception during exit: {e}")
    
    def _get_current_price(self, symbol):
        """Get current price for symbol"""
        try:
            token = self.auth_manager.get_access_token()
            if not token:
                return None
            
            headers = {
                'Authorization': f'Bearer {token}',
                'Accept': 'application/json'
            }
            
            url = f"https://api.schwabapi.com/marketdata/v1/quotes"
            params = {'symbols': symbol, 'fields': 'quote'}
            response = requests.get(url, headers=headers, params=params)
            
            if response.status_code == 200:
                data = response.json()
                if symbol in data:
                    return data[symbol].get('quote', {}).get('lastPrice', 0)
            
            return None
            
        except Exception as e:
            return None
    
    def _get_current_momentum(self, symbol):
        """Get current momentum from Time & Sales"""
        try:
            self.tape.get_time_and_sales(symbol)
            tape_analysis = self.tape.analyze_tape(symbol, window_minutes=1)
            
            if not tape_analysis:
                return None
            
            volume_imbalance = tape_analysis.get('volume_imbalance', 0)
            velocity = tape_analysis.get('trade_velocity', 0)
            
            # Determine trend
            if volume_imbalance > 0.3:
                trend = 'STRONG UP' if volume_imbalance > 0.5 else 'UP'
            elif volume_imbalance < -0.3:
                trend = 'STRONG DOWN' if volume_imbalance < -0.5 else 'DOWN'
            else:
                trend = 'NEUTRAL'
            
            return {
                'imbalance': volume_imbalance,
                'velocity': velocity,
                'trend': trend,
                'timestamp': time.time()
            }
            
        except Exception as e:
            return None
    
    def _detect_momentum_drop(self):
        """
        Detect if momentum is dropping from peak
        
        Returns:
            bool: True if momentum drop detected
        """
        if len(self.momentum_history) < 3:
            return False
        
        # Get recent momentum values
        recent = list(self.momentum_history)
        
        # Calculate average imbalance for first half vs second half
        mid = len(recent) // 2
        first_half_avg = sum([m['imbalance'] for m in recent[:mid]]) / mid
        second_half_avg = sum([m['imbalance'] for m in recent[mid:]]) / (len(recent) - mid)
        
        direction = self.active_position['direction']
        
        # Check for momentum reversal
        if direction == 'UP':
            # For long positions, check if buying pressure is dropping
            momentum_change = second_half_avg - first_half_avg
            if momentum_change < -self.momentum_drop_threshold:
                print(f"[AUTO] ⚠️  Buying momentum dropping: {momentum_change:+.2f}")
                return True
        else:
            # For short positions, check if selling pressure is dropping
            momentum_change = first_half_avg - second_half_avg
            if momentum_change < -self.momentum_drop_threshold:
                print(f"[AUTO] ⚠️  Selling momentum dropping: {momentum_change:+.2f}")
                return True
        
        return False
    
    def _display_trade_stats(self):
        """Display running win/loss statistics after each trade"""
        if not self.trade_history:
            return
        
        wins = [t for t in self.trade_history if t['result'] == 'WIN']
        losses = [t for t in self.trade_history if t['result'] == 'LOSS']
        total = len(self.trade_history)
        
        win_rate = (len(wins) / total * 100) if total > 0 else 0
        total_pnl = sum([t['pnl_dollars'] for t in self.trade_history])
        avg_win = sum([t['pnl_dollars'] for t in wins]) / len(wins) if wins else 0
        avg_loss = sum([t['pnl_dollars'] for t in losses]) / len(losses) if losses else 0
        
        print(f"\n{'='*80}")
        print(f"📊 TRADE STATISTICS")
        print(f"{'='*80}")
        print(f"Total Trades:     {total}")
        print(f"Winning Trades:   {len(wins)} 🟢")
        print(f"Losing Trades:    {len(losses)} 🔴")
        print(f"Win Rate:         {win_rate:.1f}%")
        print(f"Total P&L:        ${total_pnl:+,.2f}")
        print(f"Average Win:      ${avg_win:+,.2f}")
        print(f"Average Loss:     ${avg_loss:+,.2f}")
        
        if self.paper_trading_mode:
            roi = ((self.available_capital - self.starting_balance) / self.starting_balance * 100)
            print(f"Starting Balance: ${self.starting_balance:,.2f}")
            print(f"Current Balance:  ${self.available_capital:,.2f}")
            print(f"ROI:              {roi:+.2f}%")
        
        print(f"{'='*80}\n")
        
        # Display last 5 trades
        print(f"📋 RECENT TRADES (Last {min(5, len(self.trade_history))}):")
        for i, trade in enumerate(reversed(self.trade_history[-5:]), 1):
            result_icon = '🟢' if trade['result'] == 'WIN' else '🔴' if trade['result'] == 'LOSS' else '⚪'
            print(f"  {result_icon} {trade['date']} {trade['time']} | {trade['symbol']:6} | "
                  f"{trade['direction']:>5} | Entry: ${trade['entry_price']:7.2f} → Exit: ${trade['exit_price']:7.2f} | "
                  f"P&L: ${trade['pnl_dollars']:+8.2f} ({trade['pnl_percent']:+.2f}%)")
        print(f"{'='*80}\n")
    
    def get_paper_trading_summary(self):
        """Get summary of paper trading results"""
        if not self.trade_history:
            return None
        
        total_trades = len(self.trade_history)
        if total_trades == 0:
            return None
        
        winning_trades = [t for t in self.trade_history if t['result'] == 'WIN']
        losing_trades = [t for t in self.trade_history if t['result'] == 'LOSS']
        
        total_pnl = sum([t['pnl_dollars'] for t in self.trade_history])
        win_rate = (len(winning_trades) / total_trades) * 100 if total_trades > 0 else 0
        avg_win = sum([t['pnl_dollars'] for t in winning_trades]) / len(winning_trades) if winning_trades else 0
        avg_loss = sum([t['pnl_dollars'] for t in losing_trades]) / len(losing_trades) if losing_trades else 0
        
        return {
            'total_trades': total_trades,
            'winning_trades': len(winning_trades),
            'losing_trades': len(losing_trades),
            'win_rate': win_rate,
            'total_pnl': total_pnl,
            'avg_win': avg_win,
            'avg_loss': avg_loss,
            'starting_balance': self.starting_balance,
            'ending_balance': self.available_capital,
            'roi': ((self.available_capital - self.starting_balance) / self.starting_balance) * 100
        }
    
    def display_full_trade_history(self):
        """Display complete trade history with detailed breakdown"""
        if not self.trade_history:
            print("\n[AUTO] No trades to display yet.\n")
            return
        
        print(f"\n{'='*100}")
        print(f"📊 COMPLETE TRADE HISTORY")
        print(f"{'='*100}")
        print(f"{'#':<4} {'Date':<12} {'Time':<10} {'Symbol':<8} {'Dir':<6} {'Shares':<7} "
              f"{'Entry':<9} {'Exit':<9} {'P&L $':<12} {'P&L %':<8} {'Result':<6}")
        print(f"{'-'*100}")
        
        for i, trade in enumerate(self.trade_history, 1):
            result_icon = '🟢' if trade['result'] == 'WIN' else '🔴' if trade['result'] == 'LOSS' else '⚪'
            print(f"{i:<4} {trade['date']:<12} {trade['time']:<10} {trade['symbol']:<8} "
                  f"{trade['direction']:<6} {trade['shares']:<7} "
                  f"${trade['entry_price']:<8.2f} ${trade['exit_price']:<8.2f} "
                  f"${trade['pnl_dollars']:+11.2f} {trade['pnl_percent']:+7.2f}% "
                  f"{result_icon} {trade['result']}")
        
        print(f"{'='*100}")
        self._display_trade_stats()    
    def save_trade_history(self, filename="trade_history.json"):
        """Save trade history to JSON file"""
        import json
        try:
            with open(filename, 'w') as f:
                json.dump({
                    'trades': self.trade_history,
                    'summary': self.get_paper_trading_summary()
                }, f, indent=2)
            print(f"[AUTO] ✅ Trade history saved to {filename}")
        except Exception as e:
            print(f"[AUTO] ❌ Error saving trade history: {e}")
    
    def get_position_status(self):
        """Get current position status"""
        if not self.active_position:
            return None
        
        symbol = self.active_position['symbol']
        current_price = self._get_current_price(symbol)
        
        if not current_price:
            return self.active_position
        
        direction = self.active_position['direction']
        shares = self.active_position['shares']
        
        if direction == 'UP':
            pnl = current_price - self.entry_price
            pnl_pct = (pnl / self.entry_price) * 100
        else:
            pnl = self.entry_price - current_price
            pnl_pct = (pnl / self.entry_price) * 100
        
        return {
            **self.active_position,
            'current_price': current_price,
            'pnl': pnl,
            'pnl_pct': pnl_pct,
            'pnl_dollars': pnl * shares,
            'peak_price': self.peak_price,
            'hold_time_minutes': (datetime.now() - self.entry_time).total_seconds() / 60
        }
