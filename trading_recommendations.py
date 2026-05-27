"""
Trading Recommendations Generator
Analyzes volume profile data and generates buy/sell order suggestions
"""

def analyze_volume_profile_for_trades(price_levels, current_price):
    """
    Analyze volume profile and generate buy/sell recommendations
    
    Args:
        price_levels: List of price level data from volume profile
        current_price: Current market price
    
    Returns:
        dict with recommendations
    """
    if not price_levels:
        return None
    
    # Sort by price
    sorted_levels = sorted(price_levels, key=lambda x: x.get('price', 0), reverse=True)
    
    # Find key levels
    hvn_levels = []  # High Volume Nodes
    strong_buy_levels = []
    strong_sell_levels = []
    poc = None  # Point of Control (highest volume)
    
    max_vol = 0
    for level in sorted_levels:
        price = level.get('price', 0)
        total_vol = level.get('total_vol', 0)
        buy_vol = level.get('buy_vol', 0)
        sell_vol = level.get('sell_vol', 0)
        imb_pct = level.get('imbalance_pct', 0)
        
        # Find POC (highest volume level)
        if total_vol > max_vol:
            max_vol = total_vol
            poc = price
        
        # High Volume Nodes (support/resistance)
        if total_vol > 0:
            hvn_levels.append({
                'price': price,
                'volume': total_vol,
                'imbalance': imb_pct
            })
        
        # Strong buy levels (high buy imbalance + volume)
        if imb_pct > 70 and buy_vol > sell_vol * 2:
            strong_buy_levels.append(price)
        
        # Strong sell levels (high sell imbalance + volume)
        if imb_pct < -70 and sell_vol > buy_vol * 2:
            strong_sell_levels.append(price)
    
    # Sort HVN by volume
    hvn_levels.sort(key=lambda x: x['volume'], reverse=True)
    top_hvns = hvn_levels[:5]
    
    # Generate recommendations
    recommendations = {
        'current_price': current_price,
        'poc': poc,
        'buy_targets': [],
        'sell_targets': [],
        'stop_loss': None,
        'analysis': []
    }
    
    # Find levels above and below current price
    resistance_levels = [l for l in top_hvns if l['price'] > current_price]
    support_levels = [l for l in top_hvns if l['price'] < current_price]
    
    # Sell targets (resistance levels above)
    for level in resistance_levels[:3]:
        distance = ((level['price'] - current_price) / current_price) * 100
        recommendations['sell_targets'].append({
            'price': level['price'],
            'distance': distance,
            'volume': level['volume'],
            'type': 'HVN Resistance'
        })
    
    # Buy support levels (below current price)
    for level in support_levels[:3]:
        distance = ((current_price - level['price']) / current_price) * 100
        recommendations['buy_targets'].append({
            'price': level['price'],
            'distance': distance,
            'volume': level['volume'],
            'type': 'HVN Support'
        })
    
    # POC-based recommendations
    if poc and poc != current_price:
        distance = current_price - poc
        distance_pct = (abs(distance) / current_price) * 100
        
        if abs(distance) > 0.02 and distance_pct < 20:  # Not too far
            if distance > 0:
                # Price above POC - target POC for mean reversion
                recommendations['analysis'].append(
                    f"Price ${distance:.2f} above POC - Mean reversion opportunity"
                )
                recommendations['sell_targets'].insert(0, {
                    'price': poc,
                    'distance': -((poc - current_price) / current_price) * 100,
                    'volume': max_vol,
                    'type': 'POC Mean Reversion'
                })
            else:
                # Price below POC - buy opportunity
                recommendations['analysis'].append(
                    f"Price ${abs(distance):.2f} below POC - Bounce opportunity"
                )
                recommendations['buy_targets'].insert(0, {
                    'price': poc,
                    'distance': ((poc - current_price) / current_price) * 100,
                    'volume': max_vol,
                    'type': 'POC Target'
                })
    
    # Stop loss recommendation
    if strong_sell_levels:
        # Use strongest sell level below current price as stop
        below_stops = [p for p in strong_sell_levels if p < current_price]
        if below_stops:
            recommendations['stop_loss'] = max(below_stops)
    elif support_levels:
        # Use first major support as stop
        recommendations['stop_loss'] = support_levels[0]['price']
    
    return recommendations


def format_trading_recommendations(recommendations):
    """
    Format trading recommendations for display
    
    Args:
        recommendations: dict from analyze_volume_profile_for_trades
    
    Returns:
        str: Formatted recommendation text
    """
    if not recommendations:
        return "⚠️ No recommendations available"
    
    output = []
    output.append("=" * 100)
    output.append("💰 TRADING RECOMMENDATIONS")
    output.append("=" * 100)
    
    current = recommendations['current_price']
    poc = recommendations.get('poc')
    
    output.append(f"\n📍 Current Price: ${current:.2f}")
    if poc:
        output.append(f"📊 POC (High Volume): ${poc:.2f}")
    
    # Analysis notes
    if recommendations.get('analysis'):
        output.append(f"\n📈 ANALYSIS:")
        for note in recommendations['analysis']:
            output.append(f"   • {note}")
    
    # Sell targets
    if recommendations.get('sell_targets'):
        output.append(f"\n🎯 SELL TARGETS (Take Profit Zones):")
        for i, target in enumerate(recommendations['sell_targets'][:3], 1):
            price = target['price']
            dist = target['distance']
            ttype = target['type']
            output.append(
                f"   {i}. ${price:.2f} (+{dist:.1f}%) - {ttype}"
            )
    
    # Buy supports
    if recommendations.get('buy_targets'):
        output.append(f"\n✅ BUY/SUPPORT LEVELS (Entry Zones):")
        for i, target in enumerate(recommendations['buy_targets'][:3], 1):
            price = target['price']
            dist = target['distance']
            ttype = target['type']
            output.append(
                f"   {i}. ${price:.2f} (-{dist:.1f}%) - {ttype}"
            )
    
    # Stop loss
    if recommendations.get('stop_loss'):
        stop = recommendations['stop_loss']
        stop_dist = ((current - stop) / current) * 100
        output.append(f"\n🛡️ STOP LOSS:")
        output.append(f"   ${stop:.2f} (-{stop_dist:.1f}%) - Below major support")
    
    output.append("\n" + "=" * 100)
    output.append("")
    
    return "\n".join(output)


def generate_quick_suggestions(price_levels, current_price):
    """
    Generate quick one-line buy/sell suggestions
    
    Args:
        price_levels: List of price level data
        current_price: Current price
    
    Returns:
        str: Quick suggestion text
    """
    recommendations = analyze_volume_profile_for_trades(price_levels, current_price)
    
    if not recommendations:
        return "⚠️ Insufficient data for recommendations"
    
    suggestions = []
    
    # Quick sell target
    if recommendations.get('sell_targets'):
        first_target = recommendations['sell_targets'][0]
        suggestions.append(
            f"💵 SELL @ ${first_target['price']:.2f} (+{first_target['distance']:.1f}%)"
        )
    
    # Quick buy/support
    if recommendations.get('buy_targets'):
        first_buy = recommendations['buy_targets'][0]
        suggestions.append(
            f"💰 BUY @ ${first_buy['price']:.2f} (-{first_buy['distance']:.1f}%)"
        )
    
    # Stop
    if recommendations.get('stop_loss'):
        stop = recommendations['stop_loss']
        stop_dist = ((current_price - stop) / current_price) * 100
        suggestions.append(
            f"🛑 STOP @ ${stop:.2f} (-{stop_dist:.1f}%)"
        )
    
    return " | ".join(suggestions)


# Example usage for testing
if __name__ == "__main__":
    # Sample data from your bot
    sample_data = [
        {'price': 1.10, 'total_vol': 30000000000, 'buy_vol': 12000000000, 'sell_vol': 18000000000, 'imbalance_pct': -12.0},
        {'price': 1.20, 'total_vol': 22000000000, 'buy_vol': 11000000000, 'sell_vol': 11000000000, 'imbalance_pct': -1.5},
        {'price': 1.06, 'total_vol': 15000000000, 'buy_vol': 3800000000, 'sell_vol': 11200000000, 'imbalance_pct': -51.5},
        {'price': 1.23, 'total_vol': 15000000000, 'buy_vol': 9000000000, 'sell_vol': 6000000000, 'imbalance_pct': 19.5},
        {'price': 1.04, 'total_vol': 14000000000, 'buy_vol': 2500000000, 'sell_vol': 11500000000, 'imbalance_pct': -55.0},
        {'price': 1.07, 'total_vol': 13000000000, 'buy_vol': 4000000000, 'sell_vol': 9000000000, 'imbalance_pct': -36.7},
        {'price': 1.11, 'total_vol': 12500000000, 'buy_vol': 7900000000, 'sell_vol': 4600000000, 'imbalance_pct': 31.2},
        {'price': 1.12, 'total_vol': 12500000000, 'buy_vol': 11700000000, 'sell_vol': 800000000, 'imbalance_pct': 87.4},
        {'price': 1.09, 'total_vol': 12000000000, 'buy_vol': 400000000, 'sell_vol': 11600000000, 'imbalance_pct': -91.6},
        {'price': 1.08, 'total_vol': 10800000000, 'buy_vol': 9800000000, 'sell_vol': 1000000000, 'imbalance_pct': 81.4},
    ]
    
    current_price = 1.03
    
    print(f"\n{'='*100}")
    print(f"TESTING WITH LRHC @ ${current_price}")
    print(f"{'='*100}\n")
    
    # Test detailed recommendations
    recommendations = analyze_volume_profile_for_trades(sample_data, current_price)
    formatted = format_trading_recommendations(recommendations)
    print(formatted)
    
    # Test quick suggestions
    print("\n📱 QUICK SUGGESTION LINE:")
    print("=" * 100)
    quick = generate_quick_suggestions(sample_data, current_price)
    print(quick)
    print("=" * 100)
