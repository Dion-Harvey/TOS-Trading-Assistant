/**
 * Configuration Loader
 * Loads and manages bot configuration from environment variables
 */

import dotenv from 'dotenv';

// Load environment variables
dotenv.config();

export const config = {
  // Data Provider Settings
  // Note: TD Ameritrade API discontinued - use alternative providers
  DATA_PROVIDER: process.env.DATA_PROVIDER || 'alpaca',
  
  // Interactive Brokers
  IB_HOST: process.env.IB_HOST || '127.0.0.1',
  IB_PORT: parseInt(process.env.IB_PORT) || 7497,
  IB_CLIENT_ID: parseInt(process.env.IB_CLIENT_ID) || 1,
  
  // Alpaca Markets
  ALPACA_API_KEY: process.env.ALPACA_API_KEY || '',
  ALPACA_SECRET_KEY: process.env.ALPACA_SECRET_KEY || '',
  ALPACA_PAPER: process.env.ALPACA_PAPER === 'true',
  
  // Polygon.io
  POLYGON_API_KEY: process.env.POLYGON_API_KEY || '',

  // Trading Configuration
  SYMBOLS: (process.env.SYMBOLS || 'SPY,QQQ').split(',').map(s => s.trim()),
  TIMEFRAME: process.env.TIMEFRAME || '1m',

  // Level 2 Settings
  L2_IMBALANCE_THRESHOLD: parseFloat(process.env.L2_IMBALANCE_THRESHOLD) || 2.0,
  L2_LARGE_ORDER_SIZE: parseInt(process.env.L2_LARGE_ORDER_SIZE) || 1000,
  L2_DEPTH_LEVELS: parseInt(process.env.L2_DEPTH_LEVELS) || 10,

  // Time & Sales Settings
  TS_VOLUME_SURGE_MULTIPLIER: parseFloat(process.env.TS_VOLUME_SURGE_MULTIPLIER) || 3.0,
  TS_BLOCK_TRADE_SIZE: parseInt(process.env.TS_BLOCK_TRADE_SIZE) || 5000,
  TS_LOOKBACK_SECONDS: parseInt(process.env.TS_LOOKBACK_SECONDS) || 60,

  // Signal Generation
  SIGNAL_CONFIDENCE_THRESHOLD: parseFloat(process.env.SIGNAL_CONFIDENCE_THRESHOLD) || 0.7,
  ENABLE_LEVEL2_SIGNALS: process.env.ENABLE_LEVEL2_SIGNALS !== 'false',
  ENABLE_TIMESALES_SIGNALS: process.env.ENABLE_TIMESALES_SIGNALS !== 'false',

  // Risk Management
  MAX_POSITION_SIZE: parseInt(process.env.MAX_POSITION_SIZE) || 100,
  STOP_LOSS_PERCENT: parseFloat(process.env.STOP_LOSS_PERCENT) || 0.5,
  TAKE_PROFIT_PERCENT: parseFloat(process.env.TAKE_PROFIT_PERCENT) || 1.0,

  // Logging
  LOG_LEVEL: process.env.LOG_LEVEL || 'info',
  LOG_TO_FILE: process.env.LOG_TO_FILE === 'true'
};

/**
 * Validate configuration
 */
export function validateConfig() {
  const errors = [];

  // Validate data provider configuration
  const provider = config.DATA_PROVIDER.toLowerCase();
  
  if (provider === 'alpaca' && !config.ALPACA_API_KEY) {
    errors.push('ALPACA_API_KEY is required when using Alpaca as data provider');
  }
  
  if (provider === 'polygon' && !config.POLYGON_API_KEY) {
    errors.push('POLYGON_API_KEY is required when using Polygon.io as data provider');
  }

  if (config.SYMBOLS.length === 0) {
    errors.push('At least one symbol must be specified');
  }

  if (config.L2_IMBALANCE_THRESHOLD <= 1.0) {
    errors.push('L2_IMBALANCE_THRESHOLD must be greater than 1.0');
  }

  if (config.SIGNAL_CONFIDENCE_THRESHOLD < 0 || config.SIGNAL_CONFIDENCE_THRESHOLD > 1) {
    errors.push('SIGNAL_CONFIDENCE_THRESHOLD must be between 0 and 1');
  }

  return errors;
}

/**
 * Display configuration
 */
export function displayConfig(logger) {
  logger.info('Bot Configuration:');
  logger.info(`  Data Provider: ${config.DATA_PROVIDER}`);
  logger.info(`  Symbols: ${config.SYMBOLS.join(', ')}`);
  logger.info(`  L2 Imbalance Threshold: ${config.L2_IMBALANCE_THRESHOLD}`);
  logger.info(`  L2 Large Order Size: ${config.L2_LARGE_ORDER_SIZE}`);
  logger.info(`  T&S Volume Surge Multiplier: ${config.TS_VOLUME_SURGE_MULTIPLIER}x`);
  logger.info(`  T&S Block Trade Size: ${config.TS_BLOCK_TRADE_SIZE}`);
  logger.info(`  Signal Confidence Threshold: ${config.SIGNAL_CONFIDENCE_THRESHOLD}`);
  logger.info(`  Level 2 Signals: ${config.ENABLE_LEVEL2_SIGNALS ? 'Enabled' : 'Disabled'}`);
  logger.info(`  Time & Sales Signals: ${config.ENABLE_TIMESALES_SIGNALS ? 'Enabled' : 'Disabled'}`);
}
