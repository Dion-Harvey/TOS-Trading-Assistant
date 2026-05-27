"""
Configuration settings for the ThinkOrSwim trading bot

This module loads settings from environment variables or a config file.
NEVER commit your API keys or secrets to source control!
"""

import os
import json
from pathlib import Path


class Settings:
    """Bot configuration settings"""
    
    def __init__(self):
        """Load settings from environment or config file"""
        
        # Try to load from api_keys.json first
        config_file = Path(__file__).parent / 'api_keys.json'
        
        if config_file.exists():
            with open(config_file, 'r') as f:
                config = json.load(f)
        else:
            config = {}
        
        # Schwab API credentials
        self.CLIENT_ID = os.getenv('SCHWAB_CLIENT_ID', config.get('client_id', ''))
        self.CLIENT_SECRET = os.getenv('SCHWAB_CLIENT_SECRET', config.get('client_secret', ''))
        self.REDIRECT_URI = os.getenv('SCHWAB_REDIRECT_URI', config.get('redirect_uri', 'https://localhost'))
        
        # Account settings
        self.ACCOUNT_HASH = os.getenv('SCHWAB_ACCOUNT_HASH', config.get('account_hash', ''))
        
        # Bot settings
        self.SCAN_INTERVAL = int(os.getenv('SCAN_INTERVAL', config.get('scan_interval', 5)))
        self.STOP_LOSS_PCT = float(os.getenv('STOP_LOSS_PCT', config.get('stop_loss_pct', -2.0)))
        self.TAKE_PROFIT_PCT = float(os.getenv('TAKE_PROFIT_PCT', config.get('take_profit_pct', 3.0)))
        
        # Validate required settings
        self._validate()
    
    def _validate(self):
        """Validate that required settings are present"""
        if not self.CLIENT_ID:
            print("⚠️  Warning: SCHWAB_CLIENT_ID not set")
        if not self.CLIENT_SECRET:
            print("⚠️  Warning: SCHWAB_CLIENT_SECRET not set")
        if not self.ACCOUNT_HASH:
            print("⚠️  Warning: SCHWAB_ACCOUNT_HASH not set")
    
    def has_credentials(self):
        """Check if all required credentials are present"""
        return bool(self.CLIENT_ID and self.CLIENT_SECRET and self.ACCOUNT_HASH)


# Example api_keys.json structure (DO NOT commit this file!)
EXAMPLE_CONFIG = """
{
  "client_id": "YOUR_SCHWAB_CLIENT_ID",
  "client_secret": "YOUR_SCHWAB_CLIENT_SECRET",
  "redirect_uri": "https://localhost",
  "account_hash": "YOUR_ACCOUNT_HASH_ID"
}
"""

# Global settings instance
settings = Settings()
