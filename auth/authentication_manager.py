"""
Charles Schwab OAuth 2.0 Authentication Manager

This module handles the complex OAuth 2.0 authentication flow required
by the Charles Schwab API (formerly TD Ameritrade).

OAuth 2.0 Flow:
1. Generate authorization URL
2. User logs in and authorizes the app
3. Receive authorization code
4. Exchange code for access token and refresh token
5. Use access token for API requests
6. Refresh token when access token expires
"""

import json
import time
import base64
import requests
from datetime import datetime, timedelta
from urllib.parse import urlencode, quote, urlparse, parse_qs


class AuthenticationManager:
    """Manages OAuth 2.0 authentication for Charles Schwab API"""
    
    def __init__(self, client_id, client_secret, redirect_uri, token_file='config/tokens.json'):
        """
        Initialize the authentication manager
        
        Args:
            client_id: Your Schwab API client ID (app key)
            client_secret: Your Schwab API client secret
            redirect_uri: Your registered redirect URI (must match exactly)
            token_file: Path to store tokens securely
        """
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri
        self.token_file = token_file
        
        # Schwab API endpoints
        self.auth_url = "https://api.schwabapi.com/v1/oauth/authorize"
        self.token_url = "https://api.schwabapi.com/v1/oauth/token"
        
        # Token storage
        self.access_token = None
        self.refresh_token = None
        self.token_expiry = None
        
        # Load existing tokens if available
        self._load_tokens()
    
    def get_authorization_url(self):
        """
        Generate the authorization URL for the user to visit
        
        Returns:
            str: The full authorization URL
        """
        params = {
            'response_type': 'code',
            'client_id': self.client_id,
            'redirect_uri': self.redirect_uri,
        }
        
        url = f"{self.auth_url}?{urlencode(params)}"
        return url
    
    def exchange_code_for_token(self, authorization_code):
        """
        Exchange the authorization code for access and refresh tokens
        
        Args:
            authorization_code: The code received after user authorization
            
        Returns:
            bool: True if successful, False otherwise
        """
        try:
            # Prepare the request
            auth_string = f"{self.client_id}:{self.client_secret}"
            auth_bytes = auth_string.encode('ascii')
            auth_b64 = base64.b64encode(auth_bytes).decode('ascii')
            
            headers = {
                'Authorization': f'Basic {auth_b64}',
                'Content-Type': 'application/x-www-form-urlencoded'
            }
            
            data = {
                'grant_type': 'authorization_code',
                'code': authorization_code,
                'redirect_uri': self.redirect_uri
            }
            
            # Make the request
            response = requests.post(self.token_url, headers=headers, data=data)
            
            if response.status_code == 200:
                token_data = response.json()
                self._store_tokens(token_data)
                print("[AUTH] ✓ Successfully obtained tokens")
                return True
            else:
                print(f"[AUTH] ✗ Token exchange failed: {response.status_code}")
                print(f"[AUTH] Response: {response.text}")
                return False
                
        except Exception as e:
            print(f"[AUTH] ✗ Error exchanging code for token: {e}")
            return False
    
    def refresh_access_token(self):
        """
        Refresh the access token using the refresh token
        
        Returns:
            bool: True if successful, False otherwise
        """
        if not self.refresh_token:
            print("[AUTH] ✗ No refresh token available")
            return False
        
        try:
            # Prepare the request
            auth_string = f"{self.client_id}:{self.client_secret}"
            auth_bytes = auth_string.encode('ascii')
            auth_b64 = base64.b64encode(auth_bytes).decode('ascii')
            
            headers = {
                'Authorization': f'Basic {auth_b64}',
                'Content-Type': 'application/x-www-form-urlencoded'
            }
            
            data = {
                'grant_type': 'refresh_token',
                'refresh_token': self.refresh_token
            }
            
            # Make the request
            response = requests.post(self.token_url, headers=headers, data=data)
            
            if response.status_code == 200:
                token_data = response.json()
                self._store_tokens(token_data)
                print("[AUTH] ✓ Successfully refreshed access token")
                return True
            else:
                print(f"[AUTH] ✗ Token refresh failed: {response.status_code}")
                print(f"[AUTH] Response: {response.text}")
                return False
                
        except Exception as e:
            print(f"[AUTH] ✗ Error refreshing token: {e}")
            return False
    
    def get_access_token(self):
        """
        Get a valid access token, refreshing if necessary
        
        Returns:
            str: Valid access token, or None if unable to obtain
        """
        # Check if token exists and is valid
        if self.is_token_valid():
            return self.access_token
        
        # Try to refresh the token
        if self.refresh_access_token():
            return self.access_token
        
        print("[AUTH] ✗ Unable to obtain valid access token")
        print("[AUTH] Please run the authorization flow again")
        return None
    
    def is_token_valid(self):
        """
        Check if the current access token is valid
        
        Returns:
            bool: True if valid, False otherwise
        """
        if not self.access_token or not self.token_expiry:
            return False
        
        # Add 5-minute buffer to avoid edge cases
        return datetime.now() < self.token_expiry - timedelta(minutes=5)
    
    def _store_tokens(self, token_data):
        """
        Store tokens and update internal state
        
        Args:
            token_data: Dictionary containing token information
        """
        self.access_token = token_data.get('access_token')
        self.refresh_token = token_data.get('refresh_token', self.refresh_token)
        
        # Calculate expiry time
        expires_in = token_data.get('expires_in', 1800)  # Default 30 minutes
        self.token_expiry = datetime.now() + timedelta(seconds=expires_in)
        
        # Save to file
        self._save_tokens()
    
    def _save_tokens(self):
        """Save tokens to file"""
        try:
            token_data = {
                'access_token': self.access_token,
                'refresh_token': self.refresh_token,
                'token_expiry': self.token_expiry.isoformat() if self.token_expiry else None
            }
            
            # Create directory if it doesn't exist
            import os
            token_dir = os.path.dirname(self.token_file)
            if token_dir and not os.path.exists(token_dir):
                os.makedirs(token_dir, exist_ok=True)
            
            with open(self.token_file, 'w') as f:
                json.dump(token_data, f, indent=2)
            
            print("[AUTH] ✓ Tokens saved successfully")
                
        except Exception as e:
            print(f"[AUTH] Warning: Could not save tokens: {e}")
    
    def _load_tokens(self):
        """Load tokens from file"""
        try:
            with open(self.token_file, 'r') as f:
                token_data = json.load(f)
            
            self.access_token = token_data.get('access_token')
            self.refresh_token = token_data.get('refresh_token')
            
            expiry_str = token_data.get('token_expiry')
            if expiry_str:
                self.token_expiry = datetime.fromisoformat(expiry_str)
            
            print("[AUTH] ✓ Loaded tokens from file")
            
        except FileNotFoundError:
            print("[AUTH] No existing tokens found")
        except Exception as e:
            print(f"[AUTH] Error loading tokens: {e}")


def interactive_auth_setup(client_id, client_secret, redirect_uri):
    """
    Interactive helper to complete the OAuth 2.0 flow
    
    This is a one-time setup process to obtain initial tokens.
    """
    print("=" * 80)
    print("CHARLES SCHWAB API - AUTHENTICATION SETUP")
    print("=" * 80)
    
    auth_manager = AuthenticationManager(client_id, client_secret, redirect_uri)
    
    # Step 1: Generate authorization URL
    auth_url = auth_manager.get_authorization_url()
    
    print("\nStep 1: Visit this URL to authorize the application:")
    print("-" * 80)
    print(auth_url)
    print("-" * 80)
    
    # Step 2: Get the authorization code
    print("\nStep 2: After authorizing, you'll be redirected to your redirect_uri.")
    print("Copy the 'code' parameter from the URL.")
    print("\nExample: https://your-redirect-uri?code=YOUR_CODE_HERE")
    print("-" * 80)
    
    auth_code = input("\nEnter the authorization code: ").strip()
    
    # Parse the code if user pasted the full URL
    if 'http' in auth_code or '?' in auth_code:
        # User pasted the full redirect URL, extract the code parameter
        try:
            parsed = urlparse(auth_code)
            params = parse_qs(parsed.query)
            if 'code' in params:
                auth_code = params['code'][0]
                print(f"[AUTH] Extracted code from URL: {auth_code[:20]}...")
        except Exception as e:
            print(f"[AUTH] Warning: Could not parse URL, using input as-is: {e}")
    
    # Remove any remaining URL parameters (like &session=...)
    if '&' in auth_code:
        auth_code = auth_code.split('&')[0]
    
    # URL decode if needed (e.g., %40 -> @)
    from urllib.parse import unquote
    auth_code = unquote(auth_code)
    
    # Step 3: Exchange code for tokens
    print("\nStep 3: Exchanging code for access token...")
    
    if auth_manager.exchange_code_for_token(auth_code):
        print("\n" + "=" * 80)
        print("✓ AUTHENTICATION SUCCESSFUL!")
        print("=" * 80)
        print(f"Access token saved to: {auth_manager.token_file}")
        print("You can now use the trading bot.")
        return auth_manager
    else:
        print("\n" + "=" * 80)
        print("✗ AUTHENTICATION FAILED")
        print("=" * 80)
        print("Please check your credentials and try again.")
        return None


# Example usage
if __name__ == "__main__":
    import sys
    sys.path.append('..')
    from config.settings import settings
    
    # Load credentials from config
    if not settings.has_credentials():
        print("\n" + "="*80)
        print("⚠️  SETUP REQUIRED")
        print("="*80)
        print("\nYou need to configure your API credentials first:")
        print("\n1. Copy config/api_keys.json.example to config/api_keys.json")
        print("2. Edit config/api_keys.json with your Schwab API credentials:")
        print("   - client_id (App Key from Schwab Developer Portal)")
        print("   - client_secret (Secret from Schwab Developer Portal)")
        print("   - redirect_uri (must be https://localhost)")
        print("\n3. Run this script again")
        print("\nSee SETUP_GUIDE.md for detailed instructions.")
        print("="*80)
        sys.exit(1)
    
    # Run the interactive setup
    print("\nUsing credentials from config/api_keys.json...")
    auth_manager = interactive_auth_setup(
        settings.CLIENT_ID,
        settings.CLIENT_SECRET,
        settings.REDIRECT_URI
    )
