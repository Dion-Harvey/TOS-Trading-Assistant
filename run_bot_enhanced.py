"""
Enhanced Bot Runner with Trading Recommendations
Extends the base bot to add buy/sell order suggestions to every output
"""
import sys
import os
from urllib.parse import urlparse, parse_qs

# Add paths
sys.path.insert(0, r'c:\Users\miste\Documents\thinkorswim-bot')
sys.path.insert(0, os.path.dirname(__file__))

from auth.authentication_manager import AuthenticationManager
from bot.trading_bot import TradingBot
from config.settings import settings
from trading_recommendations import analyze_volume_profile_for_trades, format_trading_recommendations, generate_quick_suggestions


# Monkey-patch the bot's display method to add recommendations
original_display_volume_profile = None


def enhanced_display_volume_profile(self, symbol):
    """
    Enhanced version that adds trading recommendations after volume profile
    """
    # Call original display method
    if original_display_volume_profile:
        original_display_volume_profile(self, symbol)
    
    # Get current price and volume profile data
    try:
        if hasattr(self, 'vp_manager') and hasattr(self, 'quotes') and symbol in self.quotes:
            current_price = self.quotes[symbol].get('lastPrice', 0)
            
            # Get volume profile data
            profile = self.vp_manager.get_profile(symbol, 5)  # 5-min profile
            
            if profile and hasattr(profile, 'get_price_levels'):
                price_levels = profile.get_price_levels()
                
                if price_levels and current_price > 0:
                    # Convert to format expected by recommendation engine
                    formatted_levels = []
                    for level in price_levels:
                        formatted_levels.append({
                            'price': level.get('price', 0),
                            'total_vol': level.get('volume', 0),
                            'buy_vol': level.get('buy_volume', 0),
                            'sell_vol': level.get('sell_volume', 0),
                            'imbalance_pct': level.get('imbalance_pct', 0)
                        })
                    
                    # Generate and display recommendations
                    recommendations = analyze_volume_profile_for_trades(formatted_levels, current_price)
                    if recommendations:
                        # Quick one-liner
                        quick = generate_quick_suggestions(formatted_levels, current_price)
                        print(f"\n💡 {quick}\n")
                        
                        # Detailed recommendations every 5th update
                        if not hasattr(self, '_rec_counter'):
                            self._rec_counter = 0
                        self._rec_counter += 1
                        
                        if self._rec_counter % 5 == 0:
                            formatted = format_trading_recommendations(recommendations)
                            print(formatted)
    except Exception as e:
        # Silently fail if recommendations can't be generated
        pass


def extract_auth_code(input_string):
    """Extract authorization code from URL or raw string"""
    input_string = input_string.strip()
    
    if input_string.startswith('http'):
        try:
            parsed = urlparse(input_string)
            params = parse_qs(parsed.query)
            if 'code' in params:
                return params['code'][0]
        except:
            pass
    
    return input_string


def main():
    """Main entry point with recommendations enabled"""
    print("=" * 80)
    print("THINKORSWIM DAY TRADING BOT - ENHANCED WITH RECOMMENDATIONS")
    print("=" * 80)
    
    # Check credentials
    if not settings.has_credentials():
        print("\n⚠️  API credentials not configured!")
        print("\nPlease either:")
        print("1. Copy config/api_keys.json.example to config/api_keys.json and fill in credentials")
        print("2. Set environment variables: SCHWAB_CLIENT_ID, SCHWAB_CLIENT_SECRET, SCHWAB_ACCOUNT_HASH")
        return
    
    # Initialize authentication
    auth_manager = AuthenticationManager(
        client_id=settings.CLIENT_ID,
        client_secret=settings.CLIENT_SECRET,
        redirect_uri=settings.REDIRECT_URI
    )
    
    # Authentication flow
    if not auth_manager.is_token_valid() and not auth_manager.refresh_token:
        print("\n⚠️  No valid tokens found. Running initial authentication setup...")
        print("=" * 80)
        print("CHARLES SCHWAB API - AUTHENTICATION SETUP")
        print("=" * 80)
        
        auth_url = auth_manager.get_authorization_url()
        print("\nStep 1: Visit this URL to authorize the application:")
        print("-" * 80)
        print(auth_url)
        print("-" * 80)
        
        print("\nStep 2: After authorizing, copy the ENTIRE URL from your browser.")
        print("-" * 80)
        
        user_input = input("\nPaste the redirect URL or just the code: ").strip()
        
        if not user_input:
            print("\n✗ No input provided. Exiting.")
            return
        
        auth_code = extract_auth_code(user_input)
        print(f"\n✓ Extracted code: {auth_code[:20]}...")
        
        print("\nStep 3: Exchanging code for access token...")
        success = auth_manager.exchange_code_for_token(auth_code)
        
        if not success:
            print("\n" + "=" * 80)
            print("✗ AUTHENTICATION FAILED")
            print("=" * 80)
            return
        
        print("\n✓ Authentication successful!")
    else:
        token = auth_manager.get_access_token()
        if not token:
            print("\n✗ Unable to obtain access token. Exiting.")
            return
        
        print("\n✓ Authentication successful!")
    
    print("-" * 80)
    
    # Initialize bot
    bot = TradingBot(
        auth_manager=auth_manager,
        account_hash=settings.ACCOUNT_HASH
    )
    
    # Patch the bot to add recommendations
    global original_display_volume_profile
    if hasattr(bot, '_display_volume_profile'):
        original_display_volume_profile = bot._display_volume_profile
        bot._display_volume_profile = lambda symbol: enhanced_display_volume_profile(bot, symbol)
    
    print("\n" + "=" * 80)
    print("📊 BOT CONFIGURATION")
    print("=" * 80)
    print("✓ Level 2 (Order Book) - ENABLED")
    print("✓ Time & Sales (Tape) - ENABLED")
    print("✓ Trading Recommendations - ENABLED ⭐ NEW!")
    print("✓ Manual Stock Selection - ENABLED")
    print("=" * 80)
    
    # Stock selection
    print("\n📋 MANUAL STOCK SELECTION")
    print("Enter stock symbols to monitor (comma-separated)")
    print("Examples: KTTA,ADTX  or  SPY,QQQ,AAPL")
    print("Press Enter for default (SPY, QQQ)")
    
    user_input = input("\nStocks to monitor: ").strip()
    
    if user_input:
        symbols = [s.strip().upper() for s in user_input.split(',')]
        for symbol in symbols:
            bot.add_to_watchlist(symbol)
        print(f"\n✓ Monitoring: {', '.join(symbols)}")
    else:
        bot.add_to_watchlist('SPY')
        bot.add_to_watchlist('QQQ')
        print("\n✓ Monitoring: SPY, QQQ (default)")
    
    print("=" * 80)
    print("\n🎯 The bot will:")
    print("   1. Monitor your selected stocks")
    print("   2. Analyze Level 2 + Time & Sales")
    print("   3. Show BUY/SELL order suggestions ⭐")
    print("   4. Display support/resistance targets")
    print("   5. Send trading signals (40%+ confidence)")
    print("\nPress Ctrl+C to stop the bot")
    print("=" * 80)
    
    # Disable auto-scan
    bot.auto_scan = False
    
    # Start the bot
    try:
        bot.start()
    except KeyboardInterrupt:
        print("\n\nShutting down...")
        bot.stop()


if __name__ == "__main__":
    main()
