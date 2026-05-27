/**
 * Signal Generator
 * Combines Level 2 and Time & Sales analysis to generate trading signals
 */

export class SignalGenerator {
  constructor(config) {
    this.config = config;
    this.signalHistory = new Map(); // symbol -> recent signals
  }

  /**
   * Generate trading signal by combining L2 and T&S analysis
   * @param {Object} level2Analysis - Analysis from Level2Handler
   * @param {Object} timeSalesAnalysis - Analysis from TimeSalesHandler
   */
  generateSignal(level2Analysis, timeSalesAnalysis) {
    const symbol = level2Analysis?.symbol || timeSalesAnalysis?.symbol;
    if (!symbol) return null;

    // Calculate individual signal scores
    const l2Score = this.scoreLevel2Signals(level2Analysis);
    const tsScore = this.scoreTimeSalesSignals(timeSalesAnalysis);

    // Combine scores
    const combinedScore = this.combineScores(l2Score, tsScore);

    // Generate final signal
    const signal = this.interpretCombinedScore(symbol, combinedScore, level2Analysis, timeSalesAnalysis);

    // Store signal in history
    this.addToHistory(symbol, signal);

    return signal;
  }

  /**
   * Score Level 2 signals
   */
  scoreLevel2Signals(analysis) {
    if (!analysis || !this.config.ENABLE_LEVEL2_SIGNALS) {
      return { total: 0, components: {} };
    }

    let score = 0;
    const components = {};

    // Imbalance score (-1 to +1)
    if (analysis.imbalance) {
      const imbalanceSignal = analysis.imbalance.signal;
      if (imbalanceSignal === 'STRONG_BUY') {
        components.imbalance = 1.0;
      } else if (imbalanceSignal === 'BUY') {
        components.imbalance = 0.5;
      } else if (imbalanceSignal === 'STRONG_SELL') {
        components.imbalance = -1.0;
      } else if (imbalanceSignal === 'SELL') {
        components.imbalance = -0.5;
      } else {
        components.imbalance = 0;
      }
      score += components.imbalance * 0.4; // 40% weight
    }

    // Large orders score
    if (analysis.largeOrders && analysis.largeOrders.length > 0) {
      const supportOrders = analysis.largeOrders.filter(o => o.type === 'SUPPORT').length;
      const resistanceOrders = analysis.largeOrders.filter(o => o.type === 'RESISTANCE').length;
      components.largeOrders = (supportOrders - resistanceOrders) / Math.max(supportOrders + resistanceOrders, 1);
      score += components.largeOrders * 0.3; // 30% weight
    }

    // Spread score (tighter spread = better)
    if (analysis.spread) {
      const spreadPercent = analysis.spread.percent;
      components.spread = spreadPercent < 0.1 ? 0.2 : (spreadPercent < 0.2 ? 0.1 : 0);
      score += components.spread * 0.3; // 30% weight
    }

    return { total: score, components };
  }

  /**
   * Score Time & Sales signals
   */
  scoreTimeSalesSignals(analysis) {
    if (!analysis || !this.config.ENABLE_TIMESALES_SIGNALS) {
      return { total: 0, components: {} };
    }

    let score = 0;
    const components = {};

    // Momentum score (-1 to +1)
    if (analysis.momentum) {
      if (analysis.momentum.direction === 'BULLISH') {
        components.momentum = analysis.momentum.strength;
      } else if (analysis.momentum.direction === 'BEARISH') {
        components.momentum = -analysis.momentum.strength;
      } else {
        components.momentum = 0;
      }
      score += components.momentum * 0.35; // 35% weight
    }

    // Volume surge score
    if (analysis.volumeSurge && analysis.volumeSurge.detected) {
      components.volumeSurge = Math.min(analysis.volumeSurge.ratio / 5, 1.0);
      score += components.volumeSurge * 0.25; // 25% weight
    }

    // Tick direction score
    if (analysis.tickDirection) {
      const signal = analysis.tickDirection.signal;
      if (signal === 'BULLISH') {
        components.tickDirection = 0.5;
      } else if (signal === 'BEARISH') {
        components.tickDirection = -0.5;
      } else {
        components.tickDirection = 0;
      }
      score += components.tickDirection * 0.2; // 20% weight
    }

    // VWAP position score
    if (analysis.vwap) {
      components.vwap = Math.max(-0.3, Math.min(0.3, analysis.vwap.deviation / 100));
      score += components.vwap * 0.2; // 20% weight
    }

    return { total: score, components };
  }

  /**
   * Combine L2 and T&S scores
   */
  combineScores(l2Score, tsScore) {
    // Weight Level 2 slightly higher for scalping (60/40 split)
    const l2Weight = 0.6;
    const tsWeight = 0.4;

    const combinedScore = (l2Score.total * l2Weight) + (tsScore.total * tsWeight);

    return {
      combined: combinedScore,
      level2: l2Score,
      timeSales: tsScore,
      confidence: this.calculateConfidence(l2Score, tsScore)
    };
  }

  /**
   * Calculate signal confidence
   */
  calculateConfidence(l2Score, tsScore) {
    // Confidence is higher when both sources agree
    const agreement = Math.abs(l2Score.total - tsScore.total);
    const averageStrength = (Math.abs(l2Score.total) + Math.abs(tsScore.total)) / 2;
    
    // Lower agreement penalty = higher confidence
    const confidence = averageStrength * (1 - Math.min(agreement, 1) * 0.5);
    
    return Math.max(0, Math.min(1, confidence));
  }

  /**
   * Interpret combined score into actionable signal
   */
  interpretCombinedScore(symbol, combinedScore, level2Analysis, timeSalesAnalysis) {
    const threshold = this.config.SIGNAL_CONFIDENCE_THRESHOLD || 0.7;
    const score = combinedScore.combined;
    const confidence = combinedScore.confidence;

    let action = 'HOLD';
    let strength = 'NEUTRAL';
    let reasons = [];

    // Determine action based on score and confidence
    if (confidence >= threshold) {
      if (score > 0.5) {
        action = 'BUY';
        strength = 'STRONG';
        reasons.push('Strong bullish signals from both L2 and T&S');
      } else if (score > 0.2) {
        action = 'BUY';
        strength = 'MODERATE';
        reasons.push('Moderate bullish signals');
      } else if (score < -0.5) {
        action = 'SELL';
        strength = 'STRONG';
        reasons.push('Strong bearish signals from both L2 and T&S');
      } else if (score < -0.2) {
        action = 'SELL';
        strength = 'MODERATE';
        reasons.push('Moderate bearish signals');
      }
    } else {
      reasons.push('Insufficient confidence - signals are mixed');
    }

    // Add specific reasons from analysis
    this.addDetailedReasons(reasons, level2Analysis, timeSalesAnalysis);

    return {
      symbol,
      timestamp: Date.now(),
      action,
      strength,
      score: score.toFixed(3),
      confidence: confidence.toFixed(3),
      reasons,
      details: {
        level2: level2Analysis,
        timeSales: timeSalesAnalysis,
        scores: combinedScore
      }
    };
  }

  /**
   * Add detailed reasons from analysis
   */
  addDetailedReasons(reasons, l2Analysis, tsAnalysis) {
    // Level 2 reasons
    if (l2Analysis?.imbalance?.signal !== 'NEUTRAL') {
      reasons.push(`L2: ${l2Analysis.imbalance.signal} (ratio: ${l2Analysis.imbalance.ratio.toFixed(2)})`);
    }
    if (l2Analysis?.largeOrders?.length > 0) {
      reasons.push(`L2: ${l2Analysis.largeOrders.length} large orders detected`);
    }

    // Time & Sales reasons
    if (tsAnalysis?.volumeSurge?.detected) {
      reasons.push(`T&S: Volume surge (${tsAnalysis.volumeSurge.ratio.toFixed(1)}x normal)`);
    }
    if (tsAnalysis?.momentum?.direction !== 'NEUTRAL') {
      reasons.push(`T&S: ${tsAnalysis.momentum.direction} momentum (${(tsAnalysis.momentum.strength * 100).toFixed(0)}%)`);
    }
    if (tsAnalysis?.blockTrades?.detected) {
      reasons.push(`T&S: ${tsAnalysis.blockTrades.count} block trades detected`);
    }
  }

  /**
   * Add signal to history
   */
  addToHistory(symbol, signal) {
    if (!this.signalHistory.has(symbol)) {
      this.signalHistory.set(symbol, []);
    }
    
    const history = this.signalHistory.get(symbol);
    history.push(signal);
    
    // Keep only last 100 signals
    if (history.length > 100) {
      history.shift();
    }
  }

  /**
   * Get signal history for a symbol
   */
  getSignalHistory(symbol, count = 10) {
    const history = this.signalHistory.get(symbol) || [];
    return history.slice(-count);
  }

  /**
   * Get current signal for a symbol
   */
  getCurrentSignal(symbol) {
    const history = this.signalHistory.get(symbol) || [];
    return history[history.length - 1] || null;
  }

  /**
   * Clear old signals
   */
  cleanup(maxAge = 3600000) { // 1 hour default
    const now = Date.now();
    for (const [symbol, history] of this.signalHistory.entries()) {
      const recentSignals = history.filter(s => now - s.timestamp < maxAge);
      this.signalHistory.set(symbol, recentSignals);
    }
  }
}
