# Thinkorswim Level 2 + Time & Sales Trading Bot

A sophisticated trading bot that analyzes Level 2 (Market Depth) and Time & Sales data to generate buy and sell signals for scalping and day trading. Now includes **Gapper Momentum Scalping Mode** for automated daily gapper detection and momentum trading.

**Note**: This bot works with the Charles Schwab API (successor to TD Ameritrade).

## Features

- **Level 2 Analysis**: Real-time order book analysis to detect support/resistance levels, bid-ask imbalances, and large orders
- **Time & Sales Tracking**: Monitors tick-by-tick transactions to identify momentum, volume surges, and institutional activity
- **Signal Generation**: Combines L2 and T&S data to generate actionable buy/sell signals
- **🚀 NEW: Gapper Momentum Scalping**: Automatically identifies daily gappers and rides momentum for maximum scalping gains
- **🔍 NEW: Enhanced Hidden Liquidity Detection**: 7 advanced algorithms to spot hidden buyers/sellers and institutional activity
  - Iceberg order detection
  - Smart order routing algorithms
  - Hidden order refills (reserve orders)
  - Institutional footprint analysis
  - Order flow toxicity
  - Delta divergence patterns
  - Liquidity vacuum detection
- **Multi-Timeframe Analysis**: 1-minute, 2-minute, and 5-minute timeframe comparisons
- **Volume Profile Analysis**: Identifies high-volume nodes and price levels
- **Configurable Strategies**: Customizable thresholds and parameters for different trading styles
- **Real-time Dashboard**: Live monitoring with signal confidence scores

## Project Structure

```
thinkorswim-bot/
├── src/
│   ├── index.js                 # Main entry point
│   ├── config/
│   │   └── config.js            # Configuration loader
│   ├── data/
│   │   ├── level2Handler.js     # Level 2 data processor
│   │   └── timeSalesHandler.js  # Time & Sales data processor
│   ├── signals/
│   │   └── signalGenerator.js   # Signal generation logic
│   └── utils/
│       ├── logger.js            # Logging utility
│       └── helpers.js           # Helper functions
├── .env                         # Environment variables (create from .env.example)
├── .env.example                 # Example environment configuration
├── package.json
└── README.md
```

## Setup

### Quick Start

1. **Install Python Dependencies**:
```bash
pip install -r requirements.txt
```

2. **Configure API Keys**:
   - Copy `config/api_keys.json.example` to `config/api_keys.json`
   - Fill in your Schwab API credentials

3. **Run the Bot**:
```bash
python main.py
```

4. **Choose Your Mode**:
   - **Option 1**: Manual Stock Selection (monitor specific stocks)
   - **Option 2**: 🚀 Gapper Momentum Scalping Mode (auto-detect daily gappers)
   - **Option 3**: 🔍 Hidden Liquidity Scanner (detect institutional activity)
   - **Option 4**: 🎯 Breakout Prediction Scanner (find high-probability breakouts)

### Gapper Momentum Scalping Mode (NEW!)

This mode automatically:
1. Scans for stocks that gapped 3%+ at market open
2. Identifies momentum patterns and direction
3. Provides real-time scalping signals with entry/exit targets
4. Monitors for optimal momentum riding opportunities

**Quick Start Guide**: See [GAPPER_MOMENTUM_GUIDE.md](GAPPER_MOMENTUM_GUIDE.md)
**Quick Reference**: See [GAPPER_QUICK_REF.md](GAPPER_QUICK_REF.md)

### Hidden Liquidity Scanner (NEW!)

Run the enhanced scanner to detect hidden institutional activity:
```bash
python run_hidden_liquidity_scanner.py
```

**Features:**
- Detects iceberg orders and hidden order refills
- Identifies smart order routing algorithms
- Tracks institutional footprint and block trades
- Finds liquidity vacuums and toxic order flow
- Analyzes delta divergence patterns

**Full Guide**: See [HIDDEN_LIQUIDITY_GUIDE.md](HIDDEN_LIQUIDITY_GUIDE.md)

### Breakout Prediction Scanner (NEW!)

Predict high-probability breakouts using hidden liquidity analysis:
```bash
python scan_breakouts.py
```

**How it works:**
- Analyzes hidden accumulation near resistance levels
- Detects institutional positioning before breakouts
- Identifies liquidity vacuums for rapid moves
- Distinguishes REAL vs FAKE breakouts
- Provides probability scores (0-100%) and trade setups

**Example output:**
```
🎯 HIGH PROBABILITY BREAKOUT: 82%
Entry: $150.05
Target: $152.50
Stop: $149.80
Risk/Reward: 3.1:1

✅ BULLISH FACTORS:
   Hidden accumulation detected (3 patterns) +25pts
   Institutional activity detected +15pts
   Liquidity vacuum above = rapid breakout potential +20pts
```

## Documentation

- **[SETUP_GUIDE.md](SETUP_GUIDE.md)**: Complete setup instructions
- **[BREAKOUT_PREDICTION_GUIDE.md](BREAKOUT_PREDICTION_GUIDE.md)**: 🆕 How to predict high-probability breakouts
- **[HIDDEN_LIQUIDITY_GUIDE.md](HIDDEN_LIQUIDITY_GUIDE.md)**: 🆕 Enhanced hidden liquidity detection guide
- **[GAPPER_MOMENTUM_GUIDE.md](GAPPER_MOMENTUM_GUIDE.md)**: Comprehensive gapper scalping guide
- **[GAPPER_QUICK_REF.md](GAPPER_QUICK_REF.md)**: Quick reference card
- **[QUICK_START_SCALPING.md](QUICK_START_SCALPING.md)**: General scalping strategies
- **[TIMEFRAME_COMPARISON.md](TIMEFRAME_COMPARISON.md)**: Multi-timeframe analysis guide

## Signal Types

### Level 2 Signals
- **Bid-Ask Imbalance**: Detects when one side of the order book is significantly larger
- **Large Order Detection**: Identifies significant orders that could move the market
- **Support/Resistance**: Tracks price levels with large orders

### Time & Sales Signals
- **Volume Surge**: Detects unusual volume spikes
- **Momentum**: Identifies aggressive buying or selling
- **Large Block Trades**: Tracks institutional activity

## Disclaimer

This bot is for educational purposes only. Trading involves significant risk. Always test thoroughly in a paper trading environment before using real capital.

## License

MIT
