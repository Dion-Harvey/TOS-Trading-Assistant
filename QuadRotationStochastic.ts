#
# Quad Rotation Stochastic - Buy/Sell Arrows Only
# Shows arrows when all 4 stochastics align within a timeframe
#

input over_bought = 80;
input over_sold = 20;
input priceH = high;
input priceL = low;
input priceC = close;
input averageType = AverageType.SIMPLE;
input lookbackFast = 3;   # Lookback for first 3 faster stochastics
input lookbackSlow = 12;  # Lookback for 4th slower stochastic (60,10)

# Four Stochastic Settings: 9,3; 14,3; 40,4; 60,10
input K1Period = 9;
input D1Period = 3;
input K2Period = 14;
input D2Period = 3;
input K3Period = 40;
input D3Period = 4;
input K4Period = 60;
input D4Period = 10;

# Calculate all 4 Stochastic K values
def Stoch1K = reference StochasticFull(over_bought, over_sold, K1Period, D1Period, priceH, priceL, priceC, 1, averageType).FullK;
def Stoch2K = reference StochasticFull(over_bought, over_sold, K2Period, D2Period, priceH, priceL, priceC, 1, averageType).FullK;
def Stoch3K = reference StochasticFull(over_bought, over_sold, K3Period, D3Period, priceH, priceL, priceC, 1, averageType).FullK;
def Stoch4K = reference StochasticFull(over_bought, over_sold, K4Period, D4Period, priceH, priceL, priceC, 1, averageType).FullK;

# Check if first 3 (faster) stochastics crossed within short timeframe
def Stoch1CrossedUp = Highest(Stoch1K crosses above over_sold, lookbackFast) > 0;
def Stoch2CrossedUp = Highest(Stoch2K crosses above over_sold, lookbackFast) > 0;
def Stoch3CrossedUp = Highest(Stoch3K crosses above over_sold, lookbackFast) > 0;

# Check if 4th (slower) stochastic crossed within longer timeframe
def Stoch4CrossedUp = Highest(Stoch4K crosses above over_sold, lookbackSlow) > 0;

# Same for downward crosses
def Stoch1CrossedDown = Highest(Stoch1K crosses below over_bought, lookbackFast) > 0;
def Stoch2CrossedDown = Highest(Stoch2K crosses below over_bought, lookbackFast) > 0;
def Stoch3CrossedDown = Highest(Stoch3K crosses below over_bought, lookbackFast) > 0;
def Stoch4CrossedDown = Highest(Stoch4K crosses below over_bought, lookbackSlow) > 0;

# All 4 must have crossed up AND all still above oversold
def allAlignedBuy = Stoch1CrossedUp and Stoch2CrossedUp and Stoch3CrossedUp and Stoch4CrossedUp 
                    and Stoch1K > over_sold and Stoch2K > over_sold 
                    and Stoch3K > over_sold and Stoch4K > over_sold;

# All 4 must have crossed down AND all still below overbought  
def allAlignedSell = Stoch1CrossedDown and Stoch2CrossedDown and Stoch3CrossedDown and Stoch4CrossedDown
                     and Stoch1K < over_bought and Stoch2K < over_bought 
                     and Stoch3K < over_bought and Stoch4K < over_bought;

# Trigger signal only once when alignment first occurs
def buyTrigger = allAlignedBuy and !allAlignedBuy[1];
def sellTrigger = allAlignedSell and !allAlignedSell[1];

# Generate Buy/Sell signals
plot BuySignal = if buyTrigger then low else Double.NaN;
plot SellSignal = if sellTrigger then high else Double.NaN;

# Style the arrows
BuySignal.SetPaintingStrategy(PaintingStrategy.ARROW_UP);
BuySignal.SetLineWeight(3);
BuySignal.SetDefaultColor(Color.GREEN);

SellSignal.SetPaintingStrategy(PaintingStrategy.ARROW_DOWN);
SellSignal.SetLineWeight(3);
SellSignal.SetDefaultColor(Color.RED);
