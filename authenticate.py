"""
Simple OAuth Authentication Script for Charles Schwab
Run this to get your access tokens
"""

import json
import base64
import requests
from pathlib import Path
from urllib.parse import unquote

# Load credentials
config_file = Path('config/api_keys.json')
with open(config_file, 'r') as f:
    config = json.load(f)

CLIENT_ID = config['client_id']
CLIENT_SECRET = config['client_secret']
REDIRECT_URI = config['redirect_uri']

print("=" * 80)
print("CHARLES SCHWAB API - OAUTH AUTHENTICATION")
print("=" * 80)

# Step 1: Generate authorization URL
auth_url = f"https://api.schwabapi.com/v1/oauth/authorize?response_type=code&client_id={CLIENT_ID}&redirect_uri={REDIRECT_URI}"

print("\nSTEP 1: Copy this URL and open it in your browser:")
print("-" * 80)
print(auth_url)
print("-" * 80)

print("\nSTEP 2: Log into Schwab and authorize the application")
print("You'll be redirected to a page showing the authorization code")

print("\nSTEP 3: Copy the authorization code")
print("Option 1: Copy just the code from the page")
print("Option 2: Copy the ENTIRE URL from your browser address bar")
auth_input = input("\nPaste the code OR full URL here: ").strip()

# Extract code from URL if full URL was pasted
if 'code=' in auth_input:
    auth_code = auth_input.split('code=')[1].split('&')[0]
    # URL decode the code
    auth_code = unquote(auth_code)
    print(f"Extracted code: {auth_code[:20]}...")
else:
    auth_code = auth_input

# Step 4: Exchange code for tokens
print("\nSTEP 4: Exchanging code for access token...")

auth_string = f"{CLIENT_ID}:{CLIENT_SECRET}"
auth_bytes = auth_string.encode('ascii')
auth_b64 = base64.b64encode(auth_bytes).decode('ascii')

headers = {
    'Authorization': f'Basic {auth_b64}',
    'Content-Type': 'application/x-www-form-urlencoded'
}

data = {
    'grant_type': 'authorization_code',
    'code': auth_code,
    'redirect_uri': REDIRECT_URI
}

response = requests.post('https://api.schwabapi.com/v1/oauth/token', headers=headers, data=data)

if response.status_code == 200:
    tokens = response.json()
    
    # Save tokens
    token_file = Path('config/tokens.json')
    
    from datetime import datetime, timedelta
    tokens['expires_at'] = (datetime.now() + timedelta(seconds=tokens['expires_in'])).isoformat()
    
    with open(token_file, 'w') as f:
        json.dump(tokens, f, indent=2)
    
    print("\n" + "=" * 80)
    print("✅ AUTHENTICATION SUCCESSFUL!")
    print("=" * 80)
    print(f"Tokens saved to: {token_file}")
    print("\nYou can now run the bot:")
    print("  python main.py")
    print("=" * 80)
else:
    print("\n" + "=" * 80)
    print("❌ AUTHENTICATION FAILED")
    print("=" * 80)
    print(f"Status Code: {response.status_code}")
    print(f"Response: {response.text}")
    print("\nPlease check:")
    print("  - Your client_id and client_secret are correct")
    print("  - The authorization code is valid (not expired)")
    print("  - Your redirect_uri matches exactly what's registered")
    print("=" * 80)
