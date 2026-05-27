"""
Simple Trading Signal Generator
Analyzes volume profile output and adds buy/sell recommendations
"""


def parse_volume_profile_line(line):
    """Parse a single line from volume profile output"""
    try:
        # Remove emoji and split
        parts = line.split()
        if len(parts) < 8 or '$' not in parts[1]:
            return None
        
        # Extract data
        price = float(parts[1].replace('$', '').replace(',', ''))
        total_vol = int(parts[2].replace(',', ''))
        buy_vol = int(parts[3].replace(',', ''))
        sell_vol = int(parts[4].replace(',', ''))
        imb_pct = float(parts[6].replace('%', '').replace('+', ''))
        
        return {
            'price': price,
            'total_vol': total_vol,
            'buy_vol': buy_vol,
            'sell_vol': sell_vol,
            'imbalance_pct': imb_pct
        }
    except:
        return None


def generate_simple_recommendations(current_price, price_levels):
    """
    Generate simple buy/sell recommendations
    
    Args:
        current_price: Current market price
        price_levels: List of parsed volume profile levels
    
    Returns:
        str: Formatted recommendations
    """
    if not price_levels or current_price <= 0:
        return ""
    
    # Find POC (highest volume)
    poc = max(price_levels, key=lambda x: x['total_vol'])
    
    # Find strong buy levels (high buy imbalance, > 70%)
    buy_levels = [l for l in price_levels if l['imbalance_pct'] > 70]
    buy_levels.sort(key=lambda x: x['total_vol'], reverse=True)
    
    # Find strong sell levels (high sell imbalance, < -70%)
    sell_levels = [l for l in price_levels if l['imbalance_pct'] < -70]
    sell_levels.sort(key=lambda x: x['total_vol'], reverse=True)
    
    # Levels above and below current price
    above = [l for l in price_levels if l['price'] > current_price]
    below = [l for l in price_levels if l['price'] < current_price]
    
    # Sort by volume
    above.sort(key=lambda x: x['total_vol'], reverse=True)
    below.sort(key=lambda x: x['total_vol'], reverse=True)
    
    # Build recommendations
    output = []
    output.append("")
    output.append("=" * 100)
    output.append("💰 TRADE SUGGESTIONS")
    output.append("=" * 100)
    
    # Current status
    poc_dist = current_price - poc['price']
    poc_pct = (poc_dist / current_price) * 100
    
    output.append(f"📍 Current: ${current_price:.2f} | POC: ${poc['price']:.2f} ({poc_pct:+.1f}%)")
    
    # Determine trade direction
    if poc_dist < -0.02:  # Price below POC
        # BUY NOW, target POC
        output.append(f"\n💰 RECOMMENDATION: BUY at ${current_price:.2f} (current price)")
        output.append(f"\n🎯 PROFIT TARGETS:")
        
        # Add POC as first target
        poc_gain = ((poc['price'] - current_price) / current_price) * 100
        vol_b = poc['total_vol'] / 1_000_000_000
        output.append(f"   1. ${poc['price']:.2f} (+{poc_gain:.1f}%) - {vol_b:.1f}B vol - POC (Mean Reversion)")
        
        # Add other resistance levels
        count = 2
        for level in above[:3]:
            if level['price'] == poc['price']:
                continue  # Skip POC, already added
            dist = ((level['price'] - current_price) / current_price) * 100
            vol_b = level['total_vol'] / 1_000_000_000
            imb = level['imbalance_pct']
            
            if imb > 70:
                zone_type = "Strong Buy Wall"
            elif imb < -70:
                zone_type = "Sell Wall"
            else:
                zone_type = "Volume Cluster"
            
            output.append(f"   {count}. ${level['price']:.2f} (+{dist:.1f}%) - {vol_b:.1f}B vol - {zone_type}")
            count += 1
            if count > 4:
                break
        
        # Add support levels as stops
        if below:
            output.append(f"\n🛡️ SUPPORT LEVELS (Stop Loss Zones):")
            for i, level in enumerate(below[:2], 1):
                dist = ((current_price - level['price']) / current_price) * 100
                vol_b = level['total_vol'] / 1_000_000_000
                imb = level['imbalance_pct']
                
                if imb > 70:
                    zone_type = "Buy Support"
                else:
                    zone_type = "Volume Support"
                
                output.append(f"   {i}. ${level['price']:.2f} (-{dist:.1f}%) - {vol_b:.1f}B vol - {zone_type}")
    
    elif poc_dist > 0.02:  # Price above POC
        # LONG ONLY MODE - Skip sell recommendations
        output.append(f"\n⏳ WAIT FOR BETTER ENTRY - Price above high volume area")
        output.append(f"\n💡 Watch for price to pull back to support levels:")
        
        # Show potential buy-back levels
        count = 1
        for level in below[:3]:
            dist = ((current_price - level['price']) / current_price) * 100
            vol_b = level['total_vol'] / 1_000_000_000
            imb = level['imbalance_pct']
            
            if imb > 70:
                zone_type = "Strong Buy Zone"
            else:
                zone_type = "Support Level"
            
            output.append(f"   {count}. ${level['price']:.2f} (-{dist:.1f}%) - {vol_b:.1f}B vol - {zone_type}")
            count += 1
            if count > 4:
                break
        
        # Add resistance as reference levels (not stops)
        if above:
            output.append(f"\n🛡️ RESISTANCE LEVELS (Stop Loss Zones):")
            for i, level in enumerate(above[:2], 1):
                dist = ((level['price'] - current_price) / current_price) * 100
                vol_b = level['total_vol'] / 1_000_000_000
                output.append(f"   {i}. ${level['price']:.2f} (+{dist:.1f}%) - {vol_b:.1f}B vol")
    
    else:
        # At POC - show both directions
        output.append(f"\n⚖️ AT POC - Wait for direction or trade breakout")
        
        if above:
            output.append(f"\n📈 IF BREAKS UP:")
            for i, level in enumerate(above[:2], 1):
                dist = ((level['price'] - current_price) / current_price) * 100
                vol_b = level['total_vol'] / 1_000_000_000
                output.append(f"   ${level['price']:.2f} (+{dist:.1f}%) - {vol_b:.1f}B vol")
        
        if below:
            output.append(f"\n📉 IF BREAKS DOWN:")
            for i, level in enumerate(below[:2], 1):
                dist = ((current_price - level['price']) / current_price) * 100
                vol_b = level['total_vol'] / 1_000_000_000
                output.append(f"   ${level['price']:.2f} (-{dist:.1f}%) - {vol_b:.1f}B vol")
    
    output.append("=" * 100)
    output.append("")
    
    return "\n".join(output)


# Test with sample data
if __name__ == "__main__":
    # Sample LRHC data
    sample_text = """
⚪ $  1.10   30,000,000,000   12,000,000,000   18,000,000,000   -6,000,000,000     -12.0%            0            0  
⚪ $  1.20   22,000,000,000   11,000,000,000   11,000,000,000   -0               -1.5%            0            0    
🔴 $  1.06   15,000,000,000   3,800,000,000   11,200,000,000   -7,400,000,000     -51.5%            0            0   
⚪ $  1.23   15,000,000,000   9,000,000,000   6,000,000,000   +3,000,000,000     +19.5%            0            0    
🔴 $  1.04   14,000,000,000   2,500,000,000   11,500,000,000   -9,000,000,000     -55.0%            0            0   
🔴 $  1.07   13,000,000,000   4,000,000,000   9,000,000,000   -5,000,000,000     -36.7%            0            0    
🟢 $  1.11   12,500,000,000   7,900,000,000   4,600,000,000   +3,300,000,000     +31.2%            0            0    
🟢 $  1.12   12,500,000,000   11,700,000,000   800,000,000   +10,900,000,000     +87.4%            0            0   
🔴 $  1.09   12,000,000,000   400,000,000   11,600,000,000   -11,200,000,000     -91.6%            0            0   
🟢 $  1.08   10,800,000,000   9,800,000,000   1,000,000,000   +8,800,000,000     +81.4%            0            0  
    """
    
    # Parse data
    levels = []
    for line in sample_text.strip().split('\n'):
        parsed = parse_volume_profile_line(line)
        if parsed:
            levels.append(parsed)
    
    # Generate recommendations
    current_price = 1.03
    recommendations = generate_simple_recommendations(current_price, levels)
    
    print(f"\nTesting with LRHC @ ${current_price}")
    print(recommendations)
