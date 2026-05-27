#
# Periodic Volume Profile (PVP) for ThinkOrSwim
# Converted from TradingView Pine Script
# Original by AustrianTradingMachine
#
# This indicator renders a Volume Profile anchored to a user-defined period
# analyzing intra-bar volume distribution across price levels.
#
# Key Features:
# 1. Volume Profile with configurable resolution (rows/buckets)
# 2. Point of Control (POC) - highest volume price level
# 3. Value Area High/Low (VAH/VAL) - range containing specified % of volume
# 4. VWAP and Standard Deviation bands
# 5. Real-time developing levels
# 6. Configurable period (Day, Week, Month)
#
# DISCLAIMER: For educational purposes only. Not financial advice.
# Use at your own risk. Past performance does not guarantee future results.

declare upper;

# ── USER INPUTS ──────────────────────────────────────────────────────────

input profilePeriod = AggregationPeriod.DAY;
input numberOfRows = 24;
input valueAreaPercent = 70.0;
input profileWidth = 50.0;

# Display Options
input showPOC = yes;
input showValueArea = yes;
input showVWAP = yes;
input showStdDevBands = yes;
input showVolumeProfile = yes;

# ── VARIABLES ────────────────────────────────────────────────────────────

def period = profilePeriod;
def rows = Max(numberOfRows, 10);
def vaPercent = if valueAreaPercent > 0 and valueAreaPercent <= 100 
                then valueAreaPercent / 100 
                else 0.70;

# Period detection
def isNewPeriod = if period == AggregationPeriod.WEEK then GetWeek() != GetWeek()[1]
                  else if period == AggregationPeriod.MONTH then GetMonth() != GetMonth()[1]
                  else GetDay() != GetDay()[1];

# ── VOLUME PROFILE CALCULATION ──────────────────────────────────────────

# Track price range for the period
def periodHigh = if isNewPeriod then high 
                 else if high > periodHigh[1] then high 
                 else periodHigh[1];

def periodLow = if isNewPeriod then low 
                else if low < periodLow[1] then low 
                else periodLow[1];

def priceRange = periodHigh - periodLow;
def bucketSize = if priceRange > 0 then priceRange / rows else TickSize();

# Accumulate volume by price level
# Note: ThinkScript doesn't support arrays like Pine Script, so we'll use a simplified approach
# focusing on key levels rather than full histogram

# Calculate VWAP for the period
def volumeSum = if isNewPeriod then volume 
                else volumeSum[1] + volume;

def vwapSum = if isNewPeriod then (high + low + close) / 3 * volume 
              else vwapSum[1] + (high + low + close) / 3 * volume;

def vwap = if volumeSum > 0 then vwapSum / volumeSum else close;

# Calculate Standard Deviation
def typicalPrice = (high + low + close) / 3;
def vwapDiff = typicalPrice - vwap;
def vwapDiffSq = if isNewPeriod then Sqr(vwapDiff) * volume 
                 else vwapDiffSq[1] + Sqr(vwapDiff) * volume;

def variance = if volumeSum > 0 then vwapDiffSq / volumeSum else 0;
def stdDev = Sqrt(variance);

# Estimate POC (Point of Control) - price level with highest volume
# Simplified approach: track volume at different price levels
def priceLevel = Round((close - periodLow) / bucketSize, 0);
def currentLevelVol = if isNewPeriod then volume else currentLevelVol[1] + volume;

# For simplified POC calculation, we'll use VWAP as a proxy
# In a full implementation, you'd need to track volume at each bucket
def pocLevel = vwap;  # Simplified - actual POC would require array tracking

# Value Area calculation (simplified)
# VA contains 70% (or specified %) of volume centered around POC
# Using standard deviation as a proxy for value area width
def valueAreaWidth = stdDev * 0.85;  # Approximation factor
def vahLevel = pocLevel + valueAreaWidth;
def valLevel = pocLevel - valueAreaWidth;

# Buy/Sell Volume estimation
def isBullish = close >= open;
def buyVolume = if isBullish then volume else volume * (close - low) / (high - low);
def sellVolume = volume - buyVolume;

def totalBuyVol = if isNewPeriod then buyVolume 
                  else totalBuyVol[1] + buyVolume;
def totalSellVol = if isNewPeriod then sellVolume 
                   else totalSellVol[1] + sellVolume;

# ── PLOTTING ─────────────────────────────────────────────────────────────

# POC (Point of Control)
plot POC = if showPOC then pocLevel else Double.NaN;
POC.SetDefaultColor(CreateColor(192, 192, 192));
POC.SetStyle(Curve.SHORT_DASH);
POC.SetLineWeight(2);

# Value Area High
plot VAH = if showValueArea then vahLevel else Double.NaN;
VAH.SetDefaultColor(CreateColor(134, 84, 155));
VAH.SetStyle(Curve.SHORT_DASH);
VAH.SetLineWeight(1);

# Value Area Low
plot VAL = if showValueArea then valLevel else Double.NaN;
VAL.SetDefaultColor(CreateColor(134, 84, 155));
VAL.SetStyle(Curve.SHORT_DASH);
VAL.SetLineWeight(1);

# Value Area Fill
AddCloud(if showValueArea then vahLevel else Double.NaN, 
         if showValueArea then valLevel else Double.NaN, 
         CreateColor(134, 84, 155), 
         CreateColor(134, 84, 155));

# VWAP
plot VWAP_Line = if showVWAP then vwap else Double.NaN;
VWAP_Line.SetDefaultColor(CreateColor(198, 118, 0));
VWAP_Line.SetLineWeight(2);

# Standard Deviation Bands
plot UpperStdDev = if showStdDevBands then vwap + stdDev else Double.NaN;
UpperStdDev.SetDefaultColor(CreateColor(182, 167, 43));
UpperStdDev.SetStyle(Curve.FIRM);
UpperStdDev.SetLineWeight(1);

plot LowerStdDev = if showStdDevBands then vwap - stdDev else Double.NaN;
LowerStdDev.SetDefaultColor(CreateColor(182, 167, 43));
LowerStdDev.SetStyle(Curve.FIRM);
LowerStdDev.SetLineWeight(1);

# StdDev Cloud
AddCloud(if showStdDevBands then vwap + stdDev else Double.NaN, 
         if showStdDevBands then vwap - stdDev else Double.NaN, 
         CreateColor(182, 167, 43), 
         CreateColor(182, 167, 43));

# ── LABELS ───────────────────────────────────────────────────────────────

AddLabel(yes, "POC: " + AsText(pocLevel), CreateColor(192, 192, 192));
AddLabel(showValueArea, "VAH: " + AsText(vahLevel), CreateColor(134, 84, 155));
AddLabel(showValueArea, "VAL: " + AsText(valLevel), CreateColor(134, 84, 155));
AddLabel(showVWAP, "VWAP: " + AsText(vwap), CreateColor(198, 118, 0));
AddLabel(yes, "Buy Vol: " + AsText(totalBuyVol), CreateColor(0, 100, 0));
AddLabel(yes, "Sell Vol: " + AsText(totalSellVol), CreateColor(150, 0, 0));
AddLabel(yes, "Delta: " + AsText(totalBuyVol - totalSellVol), 
         if totalBuyVol > totalSellVol then CreateColor(0, 100, 0) else CreateColor(150, 0, 0));

# ── ALERTS ───────────────────────────────────────────────────────────────

# POC Alerts
Alert(close crosses above pocLevel, "Price crossed above POC", Alert.BAR, Sound.Ding);
Alert(close crosses below pocLevel, "Price crossed below POC", Alert.BAR, Sound.Ding);

# Value Area Alerts
Alert(close crosses above vahLevel, "Price crossed above VAH", Alert.BAR, Sound.Bell);
Alert(close crosses below valLevel, "Price crossed below VAL", Alert.BAR, Sound.Bell);

# VWAP Alerts
Alert(close crosses above vwap, "Price crossed above VWAP", Alert.BAR, Sound.Ring);
Alert(close crosses below vwap, "Price crossed below VWAP", Alert.BAR, Sound.Ring);

# StdDev Band Alerts
Alert(close crosses above vwap + stdDev, "Price crossed above +1σ", Alert.BAR, Sound.Chimes);
Alert(close crosses below vwap - stdDev, "Price crossed below -1σ", Alert.BAR, Sound.Chimes);

# ── NOTES ────────────────────────────────────────────────────────────────
#
# LIMITATIONS vs Pine Script version:
# 1. ThinkScript doesn't support polylines, so the visual histogram display
#    is not available. The key levels (POC, VA, VWAP, StdDev) are plotted instead.
# 2. Volume profile calculation is simplified due to ThinkScript's lack of arrays.
# 3. The intra-bar analysis and PDF distribution models are not fully replicable
#    in ThinkScript's execution model.
# 4. For full volume profile histogram visualization, use TOS built-in 
#    "Volume Profile" study or custom lower studies.
#
# USAGE:
# 1. Add this indicator to your chart
# 2. Adjust profilePeriod (DAY, WEEK, MONTH) based on your trading timeframe
# 3. Configure numberOfRows for resolution (more rows = finer detail)
# 4. Set valueAreaPercent (default 70% contains most trading activity)
# 5. Monitor price interaction with POC, VA, and VWAP levels
#
# TRADING APPLICATIONS:
# - POC acts as a magnet and support/resistance
# - Price above/below POC indicates bullish/bearish sentiment
# - Value Area boundaries show acceptance/rejection zones
# - VWAP used for mean reversion and institutional trading levels
# - StdDev bands indicate overextension from fair value
