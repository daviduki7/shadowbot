from flask import Flask, request
import requests
import threading
import time
import os
import yfinance as yf
import pandas as pd

app = Flask(__name__)
TOKEN = "9122406848:AAFxS05Ve3zkXbQy3-5JIzHfBC8orJpzMQg"
URL = f"https://api.telegram.org/bot{TOKEN}/"
CHAT_ID = None

def send_msg(text):
    if CHAT_ID:
        requests.post(URL + "sendMessage", json={"chat_id": CHAT_ID, "text": text})

def get_data(interval, period="5d"):
    try:
        df = yf.download("GC=F", interval=interval, period=period, progress=False, auto_adjust=True)
        if df.empty:
            return None
        df = df.reset_index()
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = [c[0].lower() if isinstance(c, tuple) else str(c).lower() for c in df.columns]
        else:
            df.columns = [str(c).lower() for c in df.columns]
        return df
    except Exception as e:
        print(e)
        return None

def calculate_ema(df, period):
    return df['close'].ewm(span=period, adjust=False).mean()

def calculate_macd(df):
    ema12 = calculate_ema(df, 12)
    ema26 = calculate_ema(df, 26)
    macd_line = ema12 - ema26
    signal_line = macd_line.ewm(span=9, adjust=False).mean()
    return macd_line, signal_line

def check_trend():
    df_1h = get_data("1h", "5d")
    if df_1h is None:
        return "WAIT", None
    df_1h['ema5'] = calculate_ema(df_1h, 5)
    df_1h['ema8'] = calculate_ema(df_1h, 8)
    df_1h['ema13'] = calculate_ema(df_1h, 13)
    macd, signal = calculate_macd(df_1h)
    df_1h['macd'] = macd
    df_1h['signal'] = signal
    last = df_1h.iloc[-1]
    price = float(last['close'])
    bullish = last['ema5'] > last['ema8'] > last['ema13'] and last['macd'] > last['signal']
    bearish = last['ema5'] < last['ema8'] < last['ema13'] and last['macd'] < last['signal']
    if bullish:
        return "BUY", price
    elif bearish:
        return "SELL", price
    else:
        return "WAIT", price

def check_entry(trend):
    df_15m = get_data("15m", "5d")
    df_5m = get_data("5m", "2d")
    if df_15m is None or df_5m is None:
        return False, None, None
    for df in [df_15m, df_5m]:
        df['ema5'] = calculate_ema(df, 5)
        df['ema8'] = calculate_ema(df, 8)
        df['ema13'] = calculate_ema(df, 13)
    last_15m = df_15m.iloc[-1]
    last_5m = df_5m.iloc[-1]
    price = float(last_5m['close'])
    if trend in ["BUY", "SELL"]:
        if abs(price - float(last_15m['ema8'])) < 2 or abs(price - float(last_15m['ema13'])) < 2:
            return True, float(last_15m['ema13']), price
    return False, None, price

def check_trading():
    while True:
        try:
            trend, price = check_trend()
            if trend in ["BUY", "SELL"]:
                entry, sl_price, price2 = check_entry(trend)
                if entry:
                    if trend == "BUY":
                        sl = sl_price - 1
                        tp = price2 + (price2 - sl) * 2.5
                        send_msg(f"BUY SIGNAL! XAUUSD\nPrice: {price2:.2f}\nSL: {sl:.2f}\nTP: {tp:.2f}\nLot: 0.01 RR 1:2.5\n1H Trend + 15M/5M Pullback to 8/13 EMA!")
                    else:
                        sl = sl_price + 1
                        tp = price2 - (sl - price2) * 2.5
                        send_msg(f"SELL SIGNAL! XAUUSD\nPrice: {price2:.2f}\nSL: {sl:.2f}\nTP: {tp:.2f}\nLot: 0.01 RR 1:2.5\n1H Trend + 15M/5M Pullback to 8/13 EMA!")
                else:
                    send_msg(f"Trend: {trend} - Price: {price:.2f} - No entry yet, waiting for pullback to 8/13 EMA...")
            else:
                send_msg(f"Trend: WAIT - Price: {price:.2f} - Trend not clear, waiting...")
        except Exception as e:
            print(e)
        time.sleep(900)

@app.route('/')
def home():
    return "Bot is alive! Shadowbot XAUUSD trading bot running!"

@app.route('/webhook', methods=['POST'])
def webhook():
    global CHAT_ID
    data = request.get_json()
    if data and 'message' in data:
        CHAT_ID = data['message']['chat']['id']
        text = data['message'].get('text', '')
        if text == '/start':
            reply = "Hello! I am Shadowbot XAUUSD! I go check your strategy every 15min: 1H EMA5/8/13 + MACD, 15M/5M pullback!"
        elif text == '/status':
            trend, price = check_trend()
            if price:
                reply = f"XAUUSD Price now: {price:.2f} - Trend: {trend}"
            else:
                reply = "Price no show now, but bot dey work!"
        else:
            reply = f"You said: {text}"
        requests.post(URL + "sendMessage", json={"chat_id": CHAT_ID, "text": reply})
    return "ok", 200

if __name__ == '__main__':
    threading.Thread(target=check_trading, daemon=True).start()
    port = int(os.environ.get("PORT", 10000))
    app.run(host='0.0.0.0', port=port)