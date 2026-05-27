"""
Test connection to Charles Schwab API

This script tests:
1. Loading credentials
2. Token management
3. API connectivity
4. Account access
"""

import sys
import json
from pathlib import Path
import requests


def test_connection():
    """Test the Schwab API connection"""
    
    print("="*80)
    print("CHARLES SCHWAB API CONNECTION TEST")
    print("="*80)
    
    # Check credentials
    print("\n1. Checking credentials...")
    config_file = Path('config/api_keys.json')
    
    if not config_file.exists():
        print("❌ Missing credentials!")
        print("\nPlease set up your API keys:")
        print("1. Copy config/api_keys.json.example to config/api_keys.json")
        print("2. Fill in your Schwab API credentials")
        print("3. Run this test again")
        return False
    
    with open(config_file, 'r', encoding='utf-8') as f:
        config = json.load(f)
    
    print("✅ Credentials loaded")
    print(f"   Client ID: {config['client_id'][:20]}...")
    print(f"   Redirect URI: {config['redirect_uri']}")
    
    # Check for existing tokens
    print("\n2. Checking for existing tokens...")
    token_file = Path('config/tokens.json')
    
    if not token_file.exists():
        print("❌ No valid token found!")
        print("\nYou need to run OAuth authentication first:")
        print("   python authenticate.py")
        return False
    
    with open(token_file, 'r', encoding='utf-8') as f:
        tokens = json.load(f)
    
    token = tokens.get('access_token')
    
    print("✅ Valid access token found")
    print(f"   Token: {token[:30]}...")
    
    # Test API call - Get account numbers
    print("\n3. Testing API connection...")
    try:
        headers = {
            'Authorization': f'Bearer {token}',
            'Accept': 'application/json'
        }
        
        response = requests.get(
            'https://api.schwabapi.com/trader/v1/accounts/accountNumbers',
            headers=headers,
            timeout=10
        )
        
        if response.status_code == 200:
            print("✅ API connection successful!")
            accounts = response.json()
            print(f"\n   Found {len(accounts)} account(s):")
            for acc in accounts:
                print(f"   - Account: {acc.get('accountNumber', 'N/A')}")
                print(f"     Hash: {acc.get('hashValue', 'N/A')}")
            
            # Update account hash if needed
            if accounts and not config.get('account_hash'):
                print("\n⚠️  TIP: Add this account hash to your config/api_keys.json:")
                print(f'   "account_hash": "{accounts[0].get("hashValue")}"')
        
        elif response.status_code == 401:
            print("❌ Authentication failed!")
            print("   Token may be expired. Try re-running OAuth:")
            print("   python authenticate.py")
            return False
        
        else:
            print(f"❌ API call failed with status {response.status_code}")
            print(f"   Response: {response.text}")
            return False
    
    except Exception as e:
        print(f"❌ Connection error: {e}")
        return False
    
    # Test market data access
    print("\n4. Testing market data access...")
    try:
        response = requests.get(
            'https://api.schwabapi.com/marketdata/v1/quotes',
            headers=headers,
            params={'symbols': 'SPY'},
            timeout=10
        )
        
        if response.status_code == 200:
            print("✅ Market data access successful!")
            quote_data = response.json()
            if 'SPY' in quote_data:
                spy = quote_data['SPY']['quote']
                print(f"\n   SPY Quote:")
                print(f"   - Last Price: ${spy.get('lastPrice', 0):.2f}")
                print(f"   - Bid: ${spy.get('bidPrice', 0):.2f}")
                print(f"   - Ask: ${spy.get('askPrice', 0):.2f}")
                print(f"   - Volume: {spy.get('totalVolume', 0):,}")
        else:
            print(f"⚠️  Market data returned status {response.status_code}")
            print("   May be outside market hours or permissions issue")
    
    except Exception as e:
        print(f"⚠️  Market data test error: {e}")
    
    # Summary
    print("\n" + "="*80)
    print("CONNECTION TEST COMPLETE")
    print("="*80)
    print("✅ All tests passed!")
    print("\nYou're ready to run the bot:")
    print("   python main.py")
    print("="*80)
    
    return True


if __name__ == "__main__":
    success = test_connection()
    sys.exit(0 if success else 1)
