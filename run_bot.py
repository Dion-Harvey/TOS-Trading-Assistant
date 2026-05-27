"""
Helper script to properly parse authorization code and run the bot
"""
import sys
import os
from urllib.parse import urlparse, parse_qs

# Add the current directory to path (bot is now in workspace)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from auth.authentication_manager import AuthenticationManager, interactive_auth_setup
from bot.trading_bot import TradingBot
from config.settings import settings


def extract_auth_code(input_string):
    """
    Extract authorization code from either:
    - Full URL: https://...?code=ABC123&session=...
    - Just the code: ABC123
    """
    input_string = input_string.strip()
    
    # If it looks like a URL, parse it
    if input_string.startswith('http'):
        try:
            parsed = urlparse(input_string)
            params = parse_qs(parsed.query)
            if 'code' in params:
                # Get the code and decode %40 back to @
                code = params['code'][0]
                return code
        except:
            pass
    
    # Otherwise, assume it's just the code
    return input_string


def main():
    """Main entry point with improved code parsing"""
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
        print("=" * 80)
        print("CHARLES SCHWAB API - AUTHENTICATION SETUP")
        print("=" * 80)
        
        # Generate auth URL
        auth_url = auth_manager.get_authorization_url()
        print("\nStep 1: Visit this URL to authorize the application:")
        print("-" * 80)
        print(auth_url)
        print("-" * 80)
        
        print("\nStep 2: After authorizing, you'll be redirected to your redirect_uri.")
        print("Copy the ENTIRE URL from your browser address bar.")
        print("\nExample: https://developer.schwab.com/oauth2-redirect.html?code=C0.abc123...&session=...")
        print("(You can paste the whole URL - I'll extract the code automatically)")
        print("-" * 80)
        
        user_input = input("\nPaste the redirect URL or just the code: ").strip()
        
        if not user_input:
            print("\n✗ No input provided. Exiting.")
            return
        
        # Extract the actual code
        auth_code = extract_auth_code(user_input)
        print(f"\n✓ Extracted code: {auth_code[:20]}...")
        
        print("\nStep 3: Exchanging code for access token...")
        success = auth_manager.exchange_code_for_token(auth_code)
        
        if not success:
            print("\n" + "=" * 80)
            print("✗ AUTHENTICATION FAILED")
            print("=" * 80)
            print("Please check your credentials and try again.")
            print("\nTips:")
            print("- Make sure you authorized within 30 seconds")
            print("- The code can only be used once")
            print("- Get a new code by visiting the URL again")
            return
        
        print("\n✓ Authentication successful!")
    else:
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
    print("="*80)
    
    # Manual stock selection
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


if __name__ == "__main__":
    main()
