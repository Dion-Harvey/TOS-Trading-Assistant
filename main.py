"""
ThinkOrSwim Day Trading Bot - Main Entry Point

This script initializes the authentication and starts the trading bot.
"""

from auth.authentication_manager import AuthenticationManager, interactive_auth_setup
from bot.trading_bot import TradingBot
from config.settings import settings


def main():
    """Main entry point"""
    print("=" * 80)
    print("THINKORSWIM DAY TRADING BOT")
    print("=" * 80)
    
    # Check if credentials are configured
    if not settings.has_credentials():
        print("\n⚠️  API credentials not configured!")
        print("\nPlease either:")
        print("1. Copy config/api_keys.json.example to config/api_keys.json and fill in your credentials")
        print("2. Set environment variables: SCHWAB_CLIENT_ID, SCHWAB_CLIENT_SECRET, SCHWAB_ACCOUNT_HASH")
        return
    
    # Initialize authentication
    auth_manager = AuthenticationManager(
        client_id=settings.CLIENT_ID,
        client_secret=settings.CLIENT_SECRET,
        redirect_uri=settings.REDIRECT_URI
    )
    
    # Check if we need to run initial OAuth flow
    if not auth_manager.is_token_valid() and not auth_manager.refresh_token:
        print("\n⚠️  No valid tokens found. Running initial authentication setup...")
        auth_manager = interactive_auth_setup(
            settings.CLIENT_ID,
            settings.CLIENT_SECRET,
            settings.REDIRECT_URI
        )
        
        if not auth_manager:
            print("\n✗ Authentication failed. Exiting.")
            return
    
    # Ensure we have a valid token
    token = auth_manager.get_access_token()
    if not token:
        print("\n✗ Unable to obtain access token. Exiting.")
        return
    
    print("\n✓ Authentication successful!")
    print("-" * 80)
    
    # Initialize the trading bot
    bot = TradingBot(
        auth_manager=auth_manager,
        account_hash=settings.ACCOUNT_HASH
    )
    
    print("\n" + "="*80)
    print("📊 BOT CONFIGURATION")
    print("="*80)
    print("✓ Level 2 (Order Book) - ENABLED")
    print("✓ Time & Sales (Tape) - ENABLED")
    print("✓ Manual Stock Selection - ENABLED")
    print("✓ Pre-Market Monitoring - ENABLED")
    print("✓ Gapper Momentum Scalping - AVAILABLE")
    print("="*80)
    
    # Choose mode
    print("\n📋 SELECT TRADING MODE")
    print("1. Manual Stock Selection (default)")
    print("2. 🚀 Gapper Momentum Scalping Mode")
    
    mode_input = input("\nSelect mode (1 or 2, press Enter for default): ").strip()
    
    if mode_input == "2":
        # Enable gapper momentum mode
        print("\n" + "="*80)
        print("🚀 GAPPER MOMENTUM SCALPING MODE SELECTED")
        print("="*80)
        print("\nSelect Scanner Aggressiveness:")
        print("1. Aggressive (5%+ gap, 3x volume)")
        print("2. Moderate (10%+ gap, 5x volume) - RECOMMENDED")
        print("3. Conservative (15%+ gap, 8x volume)")
        
        scanner_mode_input = input("\nScanner mode (1-3, press Enter for Moderate): ").strip()
        
        if scanner_mode_input == "1":
            bot.gapper_scanner.set_scanner_mode('aggressive')
        elif scanner_mode_input == "3":
            bot.gapper_scanner.set_scanner_mode('conservative')
        else:
            bot.gapper_scanner.set_scanner_mode('moderate')
        
        # Ask about auto trading
        print("\n" + "="*80)
        print("🤖 AUTOMATIC TRADING MODE")
        print("="*80)
        print("\nWould you like to enable AUTOMATIC trade execution?")
        print("Bot will automatically:")
        print("  • Pick the top gapper")
        print("  • Enter position using Time & Sales confirmation")
        print("  • Exit at peak momentum (before drop)")
        print("\n⚠️  WARNING: This executes REAL trades on your account!")
        print("Make sure you tested in paper trading first.")
        
        auto_trade_input = input("\nEnable automatic trading? (yes/no, default: no): ").strip().lower()
        
        if auto_trade_input in ['yes', 'y']:
            # Ask about paper trading mode
            paper_mode_input = input("\nPaper trading mode? (yes/no, default: yes): ").strip().lower()
            paper_mode = paper_mode_input not in ['no', 'n']
            
            if paper_mode:
                auto_trade = True
                print("\n✅ Paper Trading Mode - All trades will be simulated")
                print("   Starting balance: $25,000")
                print("\n✅ Automatic trading ENABLED")
                print("   Position sizing: 98% of available capital per trade")
                print("   Shares calculated automatically based on stock price")
            else:
                print("\n⚠️  ⚠️  ⚠️  FINAL WARNING ⚠️  ⚠️  ⚠️")
                print("You are about to enable LIVE TRADING with REAL MONEY.")
                print("The bot will execute real trades without further confirmation.")
                confirm = input("\nType 'CONFIRM' to proceed: ").strip()
                
                if confirm == 'CONFIRM':
                    auto_trade = True
                    paper_mode = False
                    print("\n✅ LIVE TRADING ENABLED")
                    print("   Position sizing: 98% of available capital per trade")
                    print("   Shares calculated automatically based on stock price")
                else:
                    auto_trade = False
                    paper_mode = True
                    print("\n❌ Automatic trading cancelled")
        else:
            auto_trade = False
            paper_mode = True
        
        print("\nThe bot will:")
        print("   1. Scan for stocks that gapped at market open")
        print("   2. Apply your 3 ThinkorSwim scanner criteria:")
        print("      • Scanner 1: ((close - close[1]) / close[1]) * 100 > threshold")
        print("      • Scanner 2: ((open - close[1]) / close[1]) * 100 > threshold")
        print("      • Scanner 3: close > highest(close, 100)[1]")
        print("   3. Identify momentum patterns and direction")
        
        if auto_trade:
            print("   4. 🤖 AUTOMATICALLY execute trades on the top gapper")
            print("   5. 🤖 EXIT at peak momentum before drop")
        else:
            print("   4. Provide real-time scalping signals with entry/exit targets")
            print("   5. Monitor for optimal momentum riding opportunities")
        
        print("\nPress Ctrl+C to stop the bot")
        print("="*80)
        
        # Disable auto-scan and manual selection for gapper mode
        bot.auto_scan = False
        
        # Enable auto trader with paper trading mode
        if auto_trade:
            bot.auto_trader.enable_auto_trading(paper_trading=paper_mode)
        
        # Start the bot with gapper mode
        try:
            bot.enable_gapper_mode(auto_trade=auto_trade)
            bot.start()  # Always start, even if no gappers found yet
        except KeyboardInterrupt:
            print("\n\nShutting down...")
            bot.stop()
    else:
        # Manual stock selection mode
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
        
        print("="*80)
        print("\n🎯 The bot will:")
        print("   1. Monitor your selected stocks")
        print("   2. Analyze Level 2 + Time & Sales")
        print("   3. Send PRE-BUY/SELL signals (40-50% confidence)")
        print("   4. Send FULL BUY/SELL signals (60%+ confidence)")
        print("\nPress Ctrl+C to stop the bot")
        print("="*80)
        
        # Disable auto-scan since we're doing manual selection
        bot.auto_scan = False
        
        # Start the bot
        try:
            bot.start()
        except KeyboardInterrupt:
            print("\n\nShutting down...")
            bot.stop()
            
            # Display final trade statistics if auto-trading was enabled
            if hasattr(bot, 'auto_trader') and bot.auto_trader and bot.auto_trader.trade_history:
                print("\n" + "="*80)
                print("📊 FINAL TRADE SUMMARY")
                print("="*80)
                bot.auto_trader.display_full_trade_history()
                
                # Offer to save trade history
                save_input = input("\n💾 Save trade history to file? (y/n): ").strip().lower()
                if save_input in ['y', 'yes']:
                    bot.auto_trader.save_trade_history()


if __name__ == "__main__":
    main()
