/**
 * Logger Utility
 * Provides structured logging with different levels
 */

import fs from 'fs';
import path from 'path';

const LOG_LEVELS = {
  error: 0,
  warn: 1,
  info: 2,
  debug: 3
};

export class Logger {
  constructor(config) {
    this.config = config;
    this.logLevel = LOG_LEVELS[config.LOG_LEVEL] || LOG_LEVELS.info;
    this.logToFile = config.LOG_TO_FILE;
    
    if (this.logToFile) {
      this.setupLogFile();
    }
  }

  setupLogFile() {
    const logsDir = path.join(process.cwd(), 'logs');
    if (!fs.existsSync(logsDir)) {
      fs.mkdirSync(logsDir, { recursive: true });
    }
    
    const date = new Date().toISOString().split('T')[0];
    this.logFile = path.join(logsDir, `bot-${date}.log`);
  }

  formatMessage(level, message, data = null) {
    const timestamp = new Date().toISOString();
    let logMessage = `[${timestamp}] [${level.toUpperCase()}] ${message}`;
    
    if (data) {
      logMessage += `\n${JSON.stringify(data, null, 2)}`;
    }
    
    return logMessage;
  }

  writeToFile(message) {
    if (this.logToFile && this.logFile) {
      fs.appendFileSync(this.logFile, message + '\n');
    }
  }

  error(message, data = null) {
    if (this.logLevel >= LOG_LEVELS.error) {
      const formatted = this.formatMessage('error', message, data);
      console.error(`\x1b[31m${formatted}\x1b[0m`); // Red
      this.writeToFile(formatted);
    }
  }

  warn(message, data = null) {
    if (this.logLevel >= LOG_LEVELS.warn) {
      const formatted = this.formatMessage('warn', message, data);
      console.warn(`\x1b[33m${formatted}\x1b[0m`); // Yellow
      this.writeToFile(formatted);
    }
  }

  info(message, data = null) {
    if (this.logLevel >= LOG_LEVELS.info) {
      const formatted = this.formatMessage('info', message, data);
      console.log(`\x1b[36m${formatted}\x1b[0m`); // Cyan
      this.writeToFile(formatted);
    }
  }

  debug(message, data = null) {
    if (this.logLevel >= LOG_LEVELS.debug) {
      const formatted = this.formatMessage('debug', message, data);
      console.log(`\x1b[90m${formatted}\x1b[0m`); // Gray
      this.writeToFile(formatted);
    }
  }

  signal(signal) {
    const message = `SIGNAL: ${signal.action} ${signal.symbol} (Confidence: ${signal.confidence}, Strength: ${signal.strength})`;
    this.info(message, signal);
  }

  trade(action, symbol, details) {
    const message = `TRADE: ${action} ${symbol}`;
    this.info(message, details);
  }
}
