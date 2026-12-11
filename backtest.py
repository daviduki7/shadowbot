import yfinance as yf
import pandas as pd
import numpy as np

# 1. Get Old XAUUSD Data - 2 years
df_1h = yf.download("GC=F", interval="60m", period="2y") # Gold Futures = XAUUSD
df_1h['EMA5'] = df_1h['Close'].ewm(span=5).mean()
df_1h['EMA8'] = df_1h['Close'].ewm(span=8).mean()
df_1h['EMA13'] = df_1h['Close'].ewm(span=13).mean()

# MACD
exp1 = df_1h['Close'].ewm(span=12).mean()
exp2 = df_1h['Close'].ewm(span=26).mean()
df_1h['MACD'] = exp1 - exp2
df_1h['Signal'] = df_1h['MACD'].ewm(span=9).mean()

# RSI
delta = df_1h['Close'].diff()
gain = delta.where(delta>0, 0).rolling(14).mean()
loss = -delta.where(delta<0, 0).rolling(14).mean()
df_1h['RSI'] = 100 - (100 / (1 + gain/loss))

# 2. Backtest Loop
wins = 0
losses = 0
total_R = 0

for i in range(50, len(df_1h)):
    row = df_1h.iloc[i]
    hour = row.name.hour  # London/NY filter
    
    # Session Filter: 8am - 8pm Lagos = 7am - 19pm UTC
    if not (7 <= hour <= 19):
        continue

    # BUY Condition
    uptrend = row['EMA5'] > row['EMA8'] > row['EMA13']
    macd_buy = row['MACD'] > row['Signal']
    rsi_buy = 40 < row['RSI'] < 65

    if uptrend and macd_buy and rsi_buy:
        # Simulate: SL = 1R, TP = 2.5R
        # In real backtest, we check next candles if TP hit before SL
        # For simple version:
        future = df_1h.iloc[i+1:i+10]['Close']
        entry = row['Close']
        # ATR approx = 0.4% of price for Gold
        atr = entry * 0.004
        sl = entry - 1.5 * atr
        tp = entry + 2.5 * (1.5 * atr)
        
        # Check outcome
        for price in future:
            if price >= tp:
                wins += 1
                total_R += 2.5
                break
            if price <= sl:
                losses += 1
                total_R -= 1
                break

print(f"Wins: {wins}, Losses: {losses}")
print(f"Win Rate: {wins/(wins+losses)*100:.1f}%")
print(f"Total R: {total_R}")
print(f"Expectancy: {total_R/(wins+losses):.2f}R per trade")