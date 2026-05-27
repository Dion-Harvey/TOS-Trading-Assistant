"""Quick start script - automatically monitors BTTC without prompts"""

from auth.authentication_manager import AuthenticationManager
from bot.trading_bot import TradingBot
from config.settings import settings

def main():
    print("="*80)
    print("QUICK START - MONITORING BTTC")
    print("="*80)
    
    # Initialize authentication
    auth_manager = AuthenticationManager(
        client_id=settings.CLIENT_ID,
        client_secret=settings.CLIENT_SECRET,
        redirect_uri=settings.REDIRECT_URI
    )
    
    # Ensure we have a valid token
    token = auth_manager.get_access_token()
    if not token:
        print("\n✗ Unable to obtain access token. Exiting.")
        return
    
    print("\n✓ Authentication successful!")
    
    # Initialize the trading bot
    bot = TradingBot(
        auth_manager=auth_manager,
        account_hash=settings.ACCOUNT_HASH
    )
    
    # Disable auto-scan and pre-market monitoring
    bot.auto_scan = False
    bot.premarket_monitoring = False
    
    # Add BTTC to watchlist
    bot.add_to_watchlist('BTTC')
    print(f"\n✓ Monitoring: BTTC")
    print("="*80)
    print("\nPress Ctrl+C to stop the bot")
    print("="*80)
    
    # Start the bot
    try:
        bot.start()
    except KeyboardInterrupt:
        print("\n\nShutting down...")
        bot.stop()

if __name__ == "__main__":
    main()
