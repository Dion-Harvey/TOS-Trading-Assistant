"""
Price Level Analyzer

Analyzes buy/sell activity at specific price levels to identify
support/resistance and volume accumulation zones.
"""

from collections import defaultdict
from datetime import datetime, timedelta
import sys
import os

# Add path to import trading recommendations
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from simple_recommendations import generate_simple_recommendations, parse_volume_profile_line


class PriceLevelAnalyzer:
    """Analyzes volume and order flow at specific price levels"""
    
    def __init__(self, tick_size=0.01):
        """
        Initialize price level analyzer
        
        Args:
            tick_size: Price increment for grouping (default 0.01 = $0.01)
        """
        self.tick_size = tick_size
        
        # Price level data: symbol -> price -> {buy_volume, sell_volume, trade_count, etc}
        self.price_levels = {}
        
    def round_to_tick(self, price):
        """Round price to nearest tick size"""
        return round(price / self.tick_size) * self.tick_size
    
    def update_from_trades(self, symbol, trades):
        """
        Update price level data from time & sales trades
        
        Args:
            symbol: Stock ticker
            trades: List of trade dictionaries from TimeAndSalesManager
        """
        if symbol not in self.price_levels:
            self.price_levels[symbol] = defaultdict(lambda: {
                'buy_volume': 0,
                'sell_volume': 0,
                'neutral_volume': 0,
                'trade_count': 0,
                'last_trade_time': None,
                'vwap': 0.0,
                'total_value': 0.0
            })
        
        levels = self.price_levels[symbol]
        
        for trade in trades:
            price = self.round_to_tick(trade['price'])
            size = trade['size']
            condition = trade['condition']
            
            # Update volume by type
            if condition == 'BUY':
                levels[price]['buy_volume'] += size
            elif condition == 'SELL':
                levels[price]['sell_volume'] += size
            else:
                levels[price]['neutral_volume'] += size
            
            # Update metrics
            levels[price]['trade_count'] += 1
            levels[price]['last_trade_time'] = trade['timestamp']
            levels[price]['total_value'] += price * size
            
            # Calculate VWAP for this level
            total_vol = (levels[price]['buy_volume'] + 
                        levels[price]['sell_volume'] + 
                        levels[price]['neutral_volume'])
            if total_vol > 0:
                levels[price]['vwap'] = levels[price]['total_value'] / total_vol
    
    def update_from_order_book(self, symbol, order_book):
        """
        Update price level data from Level 2 order book
        
        Args:
            symbol: Stock ticker
            order_book: Order book dictionary from Level2Manager
        """
        if not order_book:
            return
        
        if symbol not in self.price_levels:
            self.price_levels[symbol] = defaultdict(lambda: {
                'buy_volume': 0,
                'sell_volume': 0,
                'neutral_volume': 0,
                'trade_count': 0,
                'last_trade_time': None,
                'vwap': 0.0,
                'total_value': 0.0,
                'bid_size': 0,
                'ask_size': 0,
                'bid_orders': 0,
                'ask_orders': 0
            })
        
        levels = self.price_levels[symbol]
        
        # Add bid sizes (buy pressure)
        for bid in order_book.get('bids', []):
            price = self.round_to_tick(bid['price'])
            levels[price]['bid_size'] = bid['size']
            levels[price]['bid_orders'] = bid['orders']
        
        # Add ask sizes (sell pressure)
        for ask in order_book.get('asks', []):
            price = self.round_to_tick(ask['price'])
            levels[price]['ask_size'] = ask['size']
            levels[price]['ask_orders'] = ask['orders']
    
    def get_volume_profile(self, symbol, top_n=10):
        """
        Get the top N price levels by volume
        
        Args:
            symbol: Stock ticker
            top_n: Number of top levels to return
            
        Returns:
            list: List of (price, volume_data) tuples sorted by total volume
        """
        if symbol not in self.price_levels:
            return []
        
        levels = self.price_levels[symbol]
        
        # Calculate total volume for each level
        level_volumes = []
        for price, data in levels.items():
            total_volume = (data['buy_volume'] + 
                          data['sell_volume'] + 
                          data['neutral_volume'])
            
            if total_volume > 0:  # Only include levels with activity
                level_volumes.append((price, {
                    'total_volume': total_volume,
                    'buy_volume': data['buy_volume'],
                    'sell_volume': data['sell_volume'],
                    'neutral_volume': data['neutral_volume'],
                    'net_volume': data['buy_volume'] - data['sell_volume'],
                    'imbalance': ((data['buy_volume'] - data['sell_volume']) / total_volume 
                                 if total_volume > 0 else 0),
                    'trade_count': data['trade_count'],
                    'bid_size': data.get('bid_size', 0),
                    'ask_size': data.get('ask_size', 0)
                }))
        
        # Sort by total volume
        level_volumes.sort(key=lambda x: x[1]['total_volume'], reverse=True)
        
        return level_volumes[:top_n]

    # ── Bookmap-style Volume Profile metrics ──────────────────────────────────

    def get_poc(self, symbol):
        """
        Return the Point of Control (POC) — the price level with the highest
        traded volume for the session.

        Returns:
            dict: {'price': float, 'total_volume': int} or None
        """
        if symbol not in self.price_levels:
            return None

        levels = self.price_levels[symbol]
        best_price = None
        best_vol   = 0

        for price, data in levels.items():
            vol = data['buy_volume'] + data['sell_volume'] + data['neutral_volume']
            if vol > best_vol:
                best_vol   = vol
                best_price = price

        if best_price is None:
            return None
        return {'price': best_price, 'total_volume': best_vol}

    def get_value_area(self, symbol, va_pct=0.70):
        """
        Calculate the Value Area (VA) containing *va_pct* of the total session
        volume, centred on the POC.  Mirrors the TPO/volume profile convention
        used by Bookmap and Sierra Chart.

        Args:
            symbol: Ticker
            va_pct: Fraction of total volume to include (default 0.70 = 70 %)

        Returns:
            dict: {
                'poc':        float   — Point of Control price
                'vah':        float   — Value Area High
                'val':        float   — Value Area Low
                'va_volume':  int     — volume inside the value area
                'total_volume': int
            }
            Returns None if insufficient data.
        """
        if symbol not in self.price_levels:
            return None

        levels = self.price_levels[symbol]

        # Build sorted list of (price, volume)
        pv = []
        for price, data in levels.items():
            vol = data['buy_volume'] + data['sell_volume'] + data['neutral_volume']
            if vol > 0:
                pv.append((price, vol))

        if len(pv) < 3:
            return None

        pv.sort(key=lambda x: x[0])          # sort by price low → high
        total_vol = sum(v for _, v in pv)
        target    = total_vol * va_pct

        # Find POC index
        poc_idx  = max(range(len(pv)), key=lambda i: pv[i][1])
        poc_price = pv[poc_idx][0]

        # Expand outward from POC until we capture va_pct of volume
        lo = hi  = poc_idx
        va_vol   = pv[poc_idx][1]

        while va_vol < target:
            can_go_up   = hi + 1 < len(pv)
            can_go_down = lo - 1 >= 0

            if not can_go_up and not can_go_down:
                break

            up_vol   = pv[hi + 1][1] if can_go_up   else -1
            down_vol = pv[lo - 1][1] if can_go_down else -1

            if up_vol >= down_vol:
                hi    += 1
                va_vol += pv[hi][1]
            else:
                lo    -= 1
                va_vol += pv[lo][1]

        return {
            'poc':          poc_price,
            'vah':          pv[hi][0],
            'val':          pv[lo][0],
            'va_volume':    va_vol,
            'total_volume': total_vol,
        }

    def identify_support_resistance(self, symbol, min_volume=1000):
        """
        Identify key support and resistance levels
        
        Args:
            symbol: Stock ticker
            min_volume: Minimum volume to consider a level significant
            
        Returns:
            dict: Dictionary with 'support' and 'resistance' lists
        """
        if symbol not in self.price_levels:
            return {'support': [], 'resistance': []}
        
        levels = self.price_levels[symbol]
        support_levels = []
        resistance_levels = []
        
        for price, data in levels.items():
            total_volume = (data['buy_volume'] + 
                          data['sell_volume'] + 
                          data['neutral_volume'])
            
            if total_volume < min_volume:
                continue
            
            # Support: Strong buying pressure or large bids
            buy_ratio = data['buy_volume'] / total_volume if total_volume > 0 else 0
            if buy_ratio > 0.6 or data.get('bid_size', 0) > 5000:
                support_levels.append({
                    'price': price,
                    'buy_volume': data['buy_volume'],
                    'total_volume': total_volume,
                    'bid_size': data.get('bid_size', 0),
                    'strength': buy_ratio
                })
            
            # Resistance: Strong selling pressure or large asks
            sell_ratio = data['sell_volume'] / total_volume if total_volume > 0 else 0
            if sell_ratio > 0.6 or data.get('ask_size', 0) > 5000:
                resistance_levels.append({
                    'price': price,
                    'sell_volume': data['sell_volume'],
                    'total_volume': total_volume,
                    'ask_size': data.get('ask_size', 0),
                    'strength': sell_ratio
                })
        
        # Sort by volume (strongest first)
        support_levels.sort(key=lambda x: x['total_volume'], reverse=True)
        resistance_levels.sort(key=lambda x: x['total_volume'], reverse=True)
        
        return {
            'support': support_levels[:5],  # Top 5 support levels
            'resistance': resistance_levels[:5]  # Top 5 resistance levels
        }
    
    def get_order_book_depth(self, symbol, price_range=0.10):
        """
        Get order book depth within a price range
        
        Args:
            symbol: Stock ticker
            price_range: Price range to analyze (default $0.10)
            
        Returns:
            dict: Bid/ask depth at different price levels
        """
        if symbol not in self.price_levels:
            return None
        
        levels = self.price_levels[symbol]
        
        # Find current price (level with most recent activity)
        current_price = None
        latest_time = None
        
        for price, data in levels.items():
            if data['last_trade_time']:
                if latest_time is None or data['last_trade_time'] > latest_time:
                    latest_time = data['last_trade_time']
                    current_price = price
        
        if not current_price:
            return None
        
        # Get levels within range
        min_price = current_price - price_range
        max_price = current_price + price_range
        
        depth_profile = []
        for price in sorted(levels.keys()):
            if min_price <= price <= max_price:
                data = levels[price]
                depth_profile.append({
                    'price': price,
                    'bid_size': data.get('bid_size', 0),
                    'ask_size': data.get('ask_size', 0),
                    'bid_orders': data.get('bid_orders', 0),
                    'ask_orders': data.get('ask_orders', 0),
                    'total_traded': (data['buy_volume'] + 
                                   data['sell_volume'] + 
                                   data['neutral_volume'])
                })
        
        return {
            'current_price': current_price,
            'price_range': price_range,
            'depth_profile': depth_profile
        }
    
    def print_volume_profile(self, symbol, top_n=15):
        """
        Print formatted volume profile to console
        
        Args:
            symbol: Stock ticker
            top_n: Number of levels to display
        """
        profile = self.get_volume_profile(symbol, top_n)
        
        if not profile:
            return  # No data yet — suppress message while awaiting first stream ticks
        
        print(f"\n{'='*120}")
        print(f"📊 PRICE LEVEL VOLUME PROFILE - {symbol}")
        print(f"{'='*120}")
        print(f"{'Price':>8}  {'Total Vol':>12}  {'Buy Vol':>12}  {'Sell Vol':>12}  {'Net':>12}  {'Imb%':>8}  {'Bid Size':>10}  {'Ask Size':>10}")
        print(f"{'-'*120}")
        
        for price, data in profile:
            # Color code based on imbalance
            if data['imbalance'] > 0.3:
                indicator = "🟢"
            elif data['imbalance'] < -0.3:
                indicator = "🔴"
            else:
                indicator = "⚪"
            
            net_str = f"{data['net_volume']:+,}"
            imb_str = f"{data['imbalance']:+.1%}"
            
            print(f"{indicator} ${price:>6.2f}   {data["total_volume"]:>12,}   "
                  f"{data["buy_volume"]:>12,}   {data["sell_volume"]:>12,}   "
                  f"{net_str:>12}   {imb_str:>8}   "
                  f"{data["bid_size"]:>10,}   {data["ask_size"]:>10,}")
        
        print(f"{'='*120}\n")        
        # Add trading recommendations
        try:
            # Get current price (most recent trade)
            current_price = None
            latest_time = None
            
            if symbol in self.price_levels:
                for price, data in self.price_levels[symbol].items():
                    if data.get('last_trade_time'):
                        if latest_time is None or data['last_trade_time'] > latest_time:
                            latest_time = data['last_trade_time']
                            current_price = price
            
            # If we have a current price, generate recommendations
            if current_price and current_price > 0:
                # Convert profile data to format expected by recommendation engine
                levels_data = []
                for price_val, data in profile:
                    levels_data.append({
                        'price': price_val,
                        'total_vol': data['total_volume'],
                        'buy_vol': data['buy_volume'],
                        'sell_vol': data['sell_volume'],
                        'imbalance_pct': data['imbalance'] * 100
                    })
                
                # Generate and display recommendations
                if levels_data:
                    recommendations = generate_simple_recommendations(current_price, levels_data)
                    print(recommendations)
        except Exception as e:
            # Silently fail if recommendations can't be generated
            pass    
    def print_support_resistance(self, symbol):
        """
        Print support and resistance levels to console
        
        Args:
            symbol: Stock ticker
        """
        sr_levels = self.identify_support_resistance(symbol)
        
        print(f"\n{'='*80}")
        print(f"🎯 SUPPORT & RESISTANCE LEVELS - {symbol}")
        print(f"{'='*80}")
        
        # Support levels
        print(f"\n💚 SUPPORT LEVELS (Strong Buying)")
        print(f"{'-'*80}")
        if sr_levels['support']:
            print(f"{'Price':<12} {'Buy Volume':<15} {'Total Volume':<15} {'Bid Size':<12} {'Strength':<10}")
            print(f"{'-'*80}")
            for level in sr_levels['support']:
                print(f"${level['price']:<11.2f} {level['buy_volume']:<15,} "
                      f"{level['total_volume']:<15,} {level['bid_size']:<12,} "
                      f"{level['strength']:.1%}")
        else:
            print("No significant support levels identified")
        
        # Resistance levels
        print(f"\n❤️ RESISTANCE LEVELS (Strong Selling)")
        print(f"{'-'*80}")
        if sr_levels['resistance']:
            print(f"{'Price':<12} {'Sell Volume':<15} {'Total Volume':<15} {'Ask Size':<12} {'Strength':<10}")
            print(f"{'-'*80}")
            for level in sr_levels['resistance']:
                print(f"${level['price']:<11.2f} {level['sell_volume']:<15,} "
                      f"{level['total_volume']:<15,} {level['ask_size']:<12,} "
                      f"{level['strength']:.1%}")
        else:
            print("No significant resistance levels identified")
        
        print(f"{'='*80}\n")
    
    def clear_old_data(self, symbol, hours=24):
        """
        Clear price level data older than specified hours
        
        Args:
            symbol: Stock ticker
            hours: Age threshold in hours
        """
        if symbol not in self.price_levels:
            return
        
        cutoff_time = datetime.now() - timedelta(hours=hours)
        levels = self.price_levels[symbol]
        
        # Remove old levels
        old_prices = [
            price for price, data in levels.items()
            if data['last_trade_time'] and data['last_trade_time'] < cutoff_time
        ]
        
        for price in old_prices:
            del levels[price]



