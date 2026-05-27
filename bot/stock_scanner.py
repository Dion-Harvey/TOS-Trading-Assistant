"""
Stock Scanner for Day Trading Opportunities

Ross Cameron Scanner Parameters:
- Relative Volume: 5x+ daily average
- Float: Under 20M shares
- Price: $10 or under
- Daily Change: +10% or higher

These are optimized for momentum day trading and gapper strategies.
"""

import requests
from datetime import datetime, timedelta


class StockScanner:
    """
    Scans market for high-potential day trading stocks
    Using Ross Cameron's proven scanner methodology
    """
    
    def __init__(self, auth_manager):
        """
        Initialize the stock scanner with Ross Cameron parameters
        
        Args:
            auth_manager: Authenticated AuthenticationManager instance
        """
        self.auth_manager = auth_manager
        self.base_url = "https://api.schwabapi.com/marketdata/v1"
        
        # Ross Cameron Scanner Criteria
        self.min_relative_volume = 5.0  # 5x average volume
        self.max_float = 20_000_000  # 20 million shares (low float)
        self.max_price = 10.0  # $10 or under
        self.min_percent_change = 10.0  # 10%+ gain
        
    def scan_market(self, max_results=100):
        """
        Scan the market for stocks matching criteria
        
        Args:
            max_results: Maximum number of stocks to scan
            
        Returns:
            list: Top 3 stocks matching all criteria
        """
        print("\n" + "="*80)
        print("ROSS CAMERON STOCK SCANNER - Searching for Day Trading Opportunities")
        print("="*80)
        print(f"Criteria:")
        print(f"  ✓ Relative Volume: {self.min_relative_volume}x or higher")
        print(f"  ✓ Float: Under {self.max_float:,} shares")
        print(f"  ✓ Price: ${self.max_price} or under")
        print(f"  ✓ Daily Change: +{self.min_percent_change}% or higher")
        print("="*80)
        
        # Step 1: Get list of active/gainer stocks
        candidates = self.get_market_movers()
        print(f"\n[SCAN] Found {len(candidates)} initial candidates")
        
        # Step 2: Filter by criteria
        filtered_stocks = []
        
        for symbol in candidates[:max_results]:
            try:
                # Get detailed quote data
                quote = self.get_quote(symbol)
                if not quote:
                    continue
                
                # Get fundamental data (float)
                fundamentals = self.get_fundamentals(symbol)
                if not fundamentals:
                    continue
                
                # Check all criteria
                if self._meets_criteria(symbol, quote, fundamentals):
                    stock_data = self._build_stock_data(symbol, quote, fundamentals)
                    filtered_stocks.append(stock_data)
                    print(f"[SCAN] ✓ {symbol}: Price=${stock_data['price']:.2f}, "
                          f"Change={stock_data['percent_change']:+.1f}%, "
                          f"RelVol={stock_data['relative_volume']:.1f}x, "
                          f"Float={stock_data['float']:,.0f}")
                
            except Exception as e:
                print(f"[SCAN] Error scanning {symbol}: {e}")
                continue
        
        # Step 3: Sort by score and return top 3
        filtered_stocks.sort(key=lambda x: x['score'], reverse=True)
        top_3 = filtered_stocks[:3]
        
        print(f"\n{'='*80}")
        print(f"TOP 3 STOCKS SELECTED:")
        print(f"{'='*80}")
        
        for i, stock in enumerate(top_3, 1):
            print(f"\n#{i} - {stock['symbol']}")
            print(f"   Price: ${stock['price']:.2f}")
            print(f"   Change: {stock['percent_change']:+.2f}%")
            print(f"   Volume: {stock['volume']:,} (Rel: {stock['relative_volume']:.1f}x)")
            print(f"   Float: {stock['float']:,.0f} shares")
            print(f"   Score: {stock['score']:.1f}")
        
        print(f"{'='*80}\n")
        
        return top_3
    
    def get_market_movers(self):
        """
        Get list of stocks with significant price movement
        
        Returns:
            list: List of stock symbols
        """
        try:
            token = self.auth_manager.get_access_token()
            if not token:
                return self._get_fallback_universe()
            
            headers = {
                'Authorization': f'Bearer {token}',
                'Accept': 'application/json'
            }
            
            # Try to get movers from Schwab API
            url = f"{self.base_url}/movers/$DJI"
            params = {
                'direction': 'up',
                'change': 'percent'
            }
            
            response = requests.get(url, headers=headers, params=params, timeout=10)
            
            if response.status_code == 200:
                data = response.json()
                # Handle different response formats
                symbols = []
                if isinstance(data, list):
                    symbols = [item.get('symbol') for item in data if isinstance(item, dict) and item.get('symbol')]
                elif isinstance(data, dict):
                    # May have a 'screeners' or 'movers' key
                    for key in ['screeners', 'movers', 'data']:
                        if key in data and isinstance(data[key], list):
                            symbols = [item.get('symbol') for item in data[key] if isinstance(item, dict) and item.get('symbol')]
                            if symbols:
                                break
                
                if symbols:
                    # Add user-specified stocks to check
                    symbols.extend(['KTTA', 'ADTX'])
                    return symbols
                    
        except Exception as e:
            print(f"[SCAN] Error getting market movers: {e}")
        
        # Fallback: Use a predefined universe including user stocks
        return self._get_fallback_universe()
    
    def _get_fallback_universe(self):
        """
        Fallback list of commonly traded small-cap/penny stocks
        
        Returns:
            list: List of stock symbols
        """
        # This is a sample list - you'd want to maintain a larger universe
        return [
            # User-specified stocks
            'KTTA', 'ADTX',
            # Common meme/small-cap stocks
            'AMC', 'GME', 'PLUG', 'SNDL', 'NOK', 'NAKD', 'EXPR', 'KOSS',
            'BB', 'CLOV', 'WISH', 'CLNE', 'WKHS', 'RIDE', 'GOEV', 'NKLA',
            'MVIS', 'OCGN', 'SENS', 'ATOS', 'AMC', 'SPCE', 'SOFI', 'PLTR'
        ]
    
    def get_quote(self, symbol):
        """
        Get quote data for a symbol
        
        Args:
            symbol: Stock ticker
            
        Returns:
            dict: Quote data
        """
        try:
            token = self.auth_manager.get_access_token()
            if not token:
                return None
            
            headers = {
                'Authorization': f'Bearer {token}',
                'Accept': 'application/json'
            }
            
            url = f"{self.base_url}/quotes"
            params = {'symbols': symbol}
            
            response = requests.get(url, headers=headers, params=params, timeout=10)
            
            if response.status_code == 200:
                data = response.json()
                return data.get(symbol, {}).get('quote', {})
            
            return None
            
        except Exception as e:
            print(f"[SCAN] Error getting quote for {symbol}: {e}")
            return None
    
    def get_fundamentals(self, symbol):
        """
        Get fundamental data including float
        
        Args:
            symbol: Stock ticker
            
        Returns:
            dict: Fundamental data
        """
        try:
            token = self.auth_manager.get_access_token()
            if not token:
                return None
            
            headers = {
                'Authorization': f'Bearer {token}',
                'Accept': 'application/json'
            }
            
            # Get fundamental data
            url = f"{self.base_url}/instruments"
            params = {
                'symbol': symbol,
                'projection': 'fundamental'
            }
            
            response = requests.get(url, headers=headers, params=params, timeout=10)
            
            if response.status_code == 200:
                data = response.json()
                if data:
                    return data[0].get('fundamental', {})
            
            return None
            
        except Exception as e:
            print(f"[SCAN] Error getting fundamentals for {symbol}: {e}")
            return None
    
    def _is_otc_stock(self, symbol, quote, fundamentals):
        """
        Check if stock is an OTC (Over-The-Counter) stock
        
        Args:
            symbol: Stock symbol
            quote: Quote data
            fundamentals: Fundamental data
            
        Returns:
            bool: True if stock is OTC
        """
        # Check for common OTC symbol patterns
        otc_suffixes = ['.PK', '.OB', 'F', 'Y']  # Pink sheets, OTC Bulletin Board
        for suffix in otc_suffixes:
            if symbol.endswith(suffix):
                return True
        
        # Check exchange information from quote data
        exchange = quote.get('exchangeName', '').upper()
        security_status = quote.get('securityStatus', '').upper()
        asset_main_type = quote.get('assetMainType', '').upper()
        
        # Common OTC exchanges and status indicators
        otc_indicators = ['OTC', 'PINK', 'OTCBB', 'GREY', 'OTCQB', 'OTCQX']
        for indicator in otc_indicators:
            if indicator in exchange or indicator in security_status:
                return True
        
        # Check if asset type indicates OTC
        if asset_main_type and 'OTC' in asset_main_type:
            return True
        
        # Check fundamentals for exchange info
        if fundamentals:
            fund_exchange = fundamentals.get('exchange', '').upper()
            for indicator in otc_indicators:
                if indicator in fund_exchange:
                    return True
        
        return False
    
    def _meets_criteria(self, symbol, quote, fundamentals):
        """
        Check if a stock meets all criteria
        
        Args:
            symbol: Stock symbol
            quote: Quote data
            fundamentals: Fundamental data
            
        Returns:
            bool: True if meets all criteria
        """
        try:
            # OTC check - reject OTC stocks
            if self._is_otc_stock(symbol, quote, fundamentals):
                return False
            
            # Price check
            price = quote.get('lastPrice', 0)
            if price <= 0 or price > self.max_price:
                return False
            
            # Percent change check
            percent_change = quote.get('netPercentChangeInDouble', 0)
            if percent_change < self.min_percent_change:
                return False
            
            # Volume check
            volume = quote.get('totalVolume', 0)
            avg_volume = fundamentals.get('avg10DaysVolume', 1) if fundamentals else 1
            
            if avg_volume <= 0:
                avg_volume = 1  # Avoid division by zero
            
            relative_volume = volume / avg_volume
            if relative_volume < self.min_relative_volume:
                return False
            
            # Float check (optional - skip if not available)
            shares_outstanding = fundamentals.get('sharesOutstanding', 0) if fundamentals else 0
            if shares_outstanding > 0 and shares_outstanding > self.max_float:
                return False
            
            return True
            
        except Exception as e:
            print(f"[SCAN] Error checking criteria for {symbol}: {e}")
            return False
    
    def _build_stock_data(self, symbol, quote, fundamentals):
        """
        Build comprehensive stock data dictionary
        
        Args:
            symbol: Stock symbol
            quote: Quote data
            fundamentals: Fundamental data
            
        Returns:
            dict: Complete stock data with score
        """
        price = quote.get('lastPrice', 0)
        percent_change = quote.get('netPercentChangeInDouble', 0)
        volume = quote.get('totalVolume', 0)
        avg_volume = fundamentals.get('avg10DaysVolume', 1)
        relative_volume = volume / avg_volume if avg_volume > 0 else 0
        float_shares = fundamentals.get('sharesOutstanding', 0)
        
        # Calculate score (higher is better)
        score = 0
        
        # Relative volume score (0-40 points)
        score += min(relative_volume * 4, 40)
        
        # Percent change score (0-30 points)
        score += min(percent_change, 30)
        
        # Lower float = higher score (0-20 points)
        float_score = (1 - (float_shares / self.max_float)) * 20
        score += max(float_score, 0)
        
        # Lower price = higher score (0-10 points)
        price_score = (1 - (price / self.max_price)) * 10
        score += max(price_score, 0)
        
        return {
            'symbol': symbol,
            'price': price,
            'percent_change': percent_change,
            'volume': volume,
            'avg_volume': avg_volume,
            'relative_volume': relative_volume,
            'float': float_shares,
            'score': score,
            'timestamp': datetime.now().isoformat()
        }
