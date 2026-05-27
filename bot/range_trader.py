"""
Range Trading Advisor

Detects consolidation patterns and recommends buy/sell prices
for taking advantage of price fluctuations in ranging markets.
"""

from datetime import datetime, timedelta


class RangeTrader:
    """Provides buy/sell recommendations for range-bound stocks"""
    
    def __init__(self, min_consolidation_time=5):
        """
        Initialize range trader
        
        Args:
            min_consolidation_time: Minimum minutes of consolidation to detect a range
        """
        self.min_consolidation_time = min_consolidation_time
        self.consolidation_zones = {}  # symbol -> consolidation data
    
    def detect_consolidation(self, symbol, price_history, current_price, support_levels, resistance_levels):
        """
        Detect if a stock is consolidating (trading in a range)
        
        Args:
            symbol: Stock ticker
            price_history: List of recent price data
            current_price: Current stock price
            support_levels: List of support level dicts from PriceLevelAnalyzer
            resistance_levels: List of resistance level dicts from PriceLevelAnalyzer
            
        Returns:
            dict: Consolidation analysis or None if not consolidating
        """
        if not support_levels or not resistance_levels:
            return None
        
        # Get strongest support and resistance
        strongest_support = support_levels[0]['price']
        strongest_resistance = resistance_levels[0]['price']
        
        # Calculate range
        range_size = strongest_resistance - strongest_support
        range_pct = (range_size / strongest_support) * 100
        
        # Check if current price is within the range
        if not (strongest_support <= current_price <= strongest_resistance):
            return None
        
        # Range should be reasonable for scalping (0.5% to 10%)
        if not (0.5 <= range_pct <= 10):
            return None
        
        # Calculate where price is in the range (0 = support, 1 = resistance)
        position_in_range = (current_price - strongest_support) / range_size if range_size > 0 else 0.5
        
        consolidation = {
            'symbol': symbol,
            'is_consolidating': True,
            'support': strongest_support,
            'resistance': strongest_resistance,
            'range_size': range_size,
            'range_pct': range_pct,
            'current_price': current_price,
            'position_in_range': position_in_range,
            'mid_point': (strongest_support + strongest_resistance) / 2,
            'support_strength': support_levels[0].get('strength', 0),
            'resistance_strength': resistance_levels[0].get('strength', 0),
            'timestamp': datetime.now()
        }
        
        # Store consolidation zone
        self.consolidation_zones[symbol] = consolidation
        
        return consolidation
    
    def generate_trade_recommendations(self, consolidation_data, risk_reward_ratio=2.0):
        """
        Generate buy/sell price recommendations for range trading
        
        Args:
            consolidation_data: Consolidation analysis dict
            risk_reward_ratio: Desired risk/reward ratio
            
        Returns:
            dict: Trade recommendations with entry/exit prices
        """
        if not consolidation_data or not consolidation_data.get('is_consolidating'):
            return None
        
        support = consolidation_data['support']
        resistance = consolidation_data['resistance']
        current_price = consolidation_data['current_price']
        range_size = consolidation_data['range_size']
        position_in_range = consolidation_data['position_in_range']
        mid_point = consolidation_data['mid_point']
        
        # Calculate buffer zones (don't buy exactly at support/resistance)
        buffer_pct = 0.002  # 0.2% buffer
        buy_buffer = support * buffer_pct
        sell_buffer = resistance * buffer_pct
        
        recommendations = {
            'symbol': consolidation_data['symbol'],
            'current_price': current_price,
            'range': {
                'support': support,
                'resistance': resistance,
                'mid_point': mid_point,
                'size': range_size,
                'size_pct': consolidation_data['range_pct']
            },
            'position_in_range': position_in_range,
            'timestamp': datetime.now().isoformat()
        }
        
        # Buy recommendations (near support)
        if position_in_range < 0.3:  # Lower 30% of range
            recommendations['action'] = 'BUY ZONE'
            recommendations['buy_prices'] = {
                'aggressive': current_price,  # Buy now
                'conservative': support + buy_buffer,  # Wait for support
                'optimal': support + (range_size * 0.1)  # 10% above support
            }
            recommendations['sell_targets'] = {
                'quick_scalp': current_price + (range_size * 0.3),  # 30% of range
                'mid_target': mid_point,  # Middle of range
                'full_target': resistance - sell_buffer  # Near resistance
            }
            recommendations['stop_loss'] = support - (range_size * 0.1)  # Below support
            
        # Sell recommendations (near resistance) - DISABLED IN LONG ONLY MODE
        elif position_in_range > 0.7:  # Upper 30% of range
            # LONG ONLY MODE - Don't recommend selling/shorting
            recommendations['action'] = 'HOLD/WAIT'
            recommendations['wait_for_buy'] = support + buy_buffer
            recommendations['wait_for_sell'] = resistance - sell_buffer
            recommendations['reasoning'] = 'Price near resistance - LONG ONLY mode (no short signals)'
            
        # Hold zone (middle of range)
        else:
            recommendations['action'] = 'HOLD/WAIT'
            recommendations['wait_for_buy'] = support + buy_buffer
            recommendations['wait_for_sell'] = resistance - sell_buffer
            recommendations['reasoning'] = 'Price in middle of range - wait for better entry'
        
        # Calculate potential profit
        if 'buy_prices' in recommendations:
            recommendations['potential_profit'] = {
                'to_mid': ((mid_point - current_price) / current_price) * 100,
                'to_resistance': ((resistance - current_price) / current_price) * 100
            }
        elif 'sell_prices' in recommendations:
            recommendations['potential_profit'] = {
                'to_mid': ((current_price - mid_point) / current_price) * 100,
                'to_support': ((current_price - support) / current_price) * 100
            }
        
        return recommendations
    
    def print_trade_recommendations(self, recommendations):
        """
        Print formatted trade recommendations to console
        
        Args:
            recommendations: Trade recommendations dict
        """
        if not recommendations:
            return
        
        symbol = recommendations['symbol']
        current_price = recommendations['current_price']
        action = recommendations['action']
        range_data = recommendations['range']
        
        print(f"\n{'='*100}")
        print(f"💰 RANGE TRADING RECOMMENDATIONS - {symbol}")
        print(f"{'='*100}")
        print(f"Current Price: ${current_price:.2f}")
        print(f"Range: ${range_data['support']:.2f} - ${range_data['resistance']:.2f} "
              f"(${range_data['size']:.2f} or {range_data['size_pct']:.1f}%)")
        print(f"Position: {recommendations['position_in_range']*100:.0f}% through range")
        print(f"{'='*100}")
        
        # Action-specific recommendations
        if action == 'BUY ZONE':
            print(f"\n🟢 **{action}** - Price near support, good buying opportunity")
            print(f"\n📍 BUY PRICE OPTIONS:")
            buy_prices = recommendations['buy_prices']
            print(f"   🚀 Aggressive:   ${buy_prices['aggressive']:.2f}  (Buy NOW)")
            print(f"   ⭐ Optimal:      ${buy_prices['optimal']:.2f}  (Best risk/reward)")
            print(f"   🛡️  Conservative: ${buy_prices['conservative']:.2f}  (Wait for support)")
            
            print(f"\n🎯 SELL TARGET OPTIONS:")
            sell_targets = recommendations['sell_targets']
            print(f"   💰 Quick Scalp:  ${sell_targets['quick_scalp']:.2f}  "
                  f"(+{((sell_targets['quick_scalp']-current_price)/current_price)*100:.1f}%)")
            print(f"   💵 Mid Target:   ${sell_targets['mid_target']:.2f}  "
                  f"(+{((sell_targets['mid_target']-current_price)/current_price)*100:.1f}%)")
            print(f"   💸 Full Target:  ${sell_targets['full_target']:.2f}  "
                  f"(+{((sell_targets['full_target']-current_price)/current_price)*100:.1f}%)")
            
            print(f"\n🛑 STOP LOSS: ${recommendations['stop_loss']:.2f}")
            
            if 'potential_profit' in recommendations:
                print(f"\n📊 POTENTIAL PROFIT:")
                print(f"   To Mid-Range:  +{recommendations['potential_profit']['to_mid']:.2f}%")
                print(f"   To Resistance: +{recommendations['potential_profit']['to_resistance']:.2f}%")
        
        elif action == 'SELL ZONE':
            # LONG ONLY MODE - This should not appear, but keep for safety
            print(f"\n⚠️  **LONG ONLY MODE** - Sell signals disabled")
            print(f"\n⏳ WAIT FOR PULLBACK - Price near resistance at ${current_price:.2f}")
            print(f"   Watch for price to pull back to support around ${range_data['support']:.2f}")
            
        elif action == 'HOLD/WAIT':
            print(f"\n⚪ **{action}** - {recommendations['reasoning']}")
            print(f"\n⏰ WAIT FOR BETTER ENTRY:")
            print(f"   Buy when price drops to:  ${recommendations['wait_for_buy']:.2f}")
            print(f"   Sell when price rises to: ${recommendations['wait_for_sell']:.2f}")
            print(f"   Mid-point reference:      ${range_data['mid_point']:.2f}")
        
        print(f"{'='*100}\n")
    
    def get_active_ranges(self):
        """
        Get all currently active consolidation ranges
        
        Returns:
            dict: Dictionary of active ranges by symbol
        """
        # Remove stale data (older than 5 minutes)
        cutoff_time = datetime.now() - timedelta(minutes=5)
        active_ranges = {}
        
        for symbol, data in self.consolidation_zones.items():
            if data['timestamp'] > cutoff_time:
                active_ranges[symbol] = data
        
        return active_ranges
