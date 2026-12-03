from flask import Flask, request
import requests
import threading
import time
import os
import pandas as pd
import json

app = Flask(__name__)
TOKEN = "9122406848:AAFxS05Ve3zkXbQy3-5JIzHfBC8orJpzMQg"
URL = f"https://api.telegram.org/bot{TOKEN}/"
CHAT_ID_FILE = "chat_id.json"
TRACKER_FILE = "tracker.json"

def load_chat_id():
    try:
        with open(CHAT_ID_FILE, "r") as f:
            data = json.load(f)
            return data.get("chat_id")
    except:
        return None

def save_chat_id(chat_id):
    try:
        with open(CHAT_ID_FILE, "w") as f:
            json.dump({"chat_id": chat_id}, f)
    except:
        pass

CHAT_ID = load_chat_id()

def load_tracker():
    try:
        with open(TRACKER_FILE, "r") as f:
            return json.load(f)
    except:
        return {"wins": 0, "losses": 0, "total_pnl_r": 0.0, "trades": []}

def save_tracker(data):
    with open(TRACKER_FILE, "w") as f:
        json.dump(data, f)

def send_msg(text):
    global CHAT_ID
    if CHAT_ID:
        try:
            requests.post(URL + "sendMessage", json={"chat_id": CHAT_ID, "text": text}, timeout=10)
        except Exception as e:
            print(f"Send failed: {e}")

# NEW: XAUUSD CFD via Binance PAXGUSDT - no API key needed, matches Exness/Deriv!
def get_data(interval, period="5d"):
    try:
        # Map intervals to Binance
        interval_map = {"1h": "1h", "15m": "15m", "5m": "5m"}
        bin_interval = interval_map.get(interval, "1h")
        # Binance klines API - PAXGUSDT = Gold CFD style
        url = f"https://api.binance.com/api/v3/klines?symbol=PAXGUSDT&interval={bin_interval}&limit=500"
        resp = requests.get(url, timeout=10)
        data = resp.json()
        if not data or isinstance(data, dict):
            print(f"Binance failed: {data}")
            return None
        # Convert to DataFrame like yfinance format
        df = pd.DataFrame(data, columns=["open_time","open","high","low","close","volume","close_time","quote_volume","trades","taker_buy_base","taker_buy_quote","ignore"])
        df["close"] = df["close"].astype(float)
        df["open"] = df["open"].astype(float)
        df["high"] = df["high"].astype(float)
        df["low"] = df["low"].astype(float)
        df["volume"] = df["volume"].astype(float)
        df = df[["open","high","low","close","volume"]]
        df.columns = ["open","high","low","close","volume"]
        return df
    except Exception as e:
        print(f"get_data failed {interval}: {e}")
        return None

def calculate_ema(df, period):
    return df['close'].ewm(span=period, adjust=False).mean()

def calculate_macd(df):
    ema12 = calculate_ema(df, 12)
    ema26 = calculate_ema(df, 26)
    macd_line = ema12 - ema26
    signal_line = macd_line.ewm(span=9, adjust=False).mean()
    return macd_line, signal_line

def check_1h_trend():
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

def check_pullback(trend):
    df_15m = get_data("15m", "5d")
    df_5m = get_data("5m", "2d")
    if df_15m is None or df_5m is None:
        return False, None, None, None
    for df in [df_15m, df_5m]:
        df['ema5'] = calculate_ema(df, 5)
        df['ema8'] = calculate_ema(df, 8)
        df['ema13'] = calculate_ema(df, 13)
    last_15m = df_15m.iloc[-1]
    last_5m = df_5m.iloc[-1]
    price = float(last_5m['close'])
    ema8_15m = float(last_15m['ema8'])
    ema13_15m = float(last_15m['ema13'])
    ema8_5m = float(last_5m['ema8'])
    ema13_5m = float(last_5m['ema13'])
    if trend == "BUY":
        if abs(price - ema8_15m) < 2 or abs(price - ema13_15m) < 2 or abs(price - ema8_5m) < 2 or abs(price - ema13_5m) < 2:
            return True, ema13_15m, price, "15M/5M Pullback to 8/13 EMA"
    elif trend == "SELL":
        if abs(price - ema8_15m) < 2 or abs(price - ema13_15m) < 2 or abs(price - ema8_5m) < 2 or abs(price - ema13_5m) < 2:
            return True, ema13_15m, price, "15M/5M Pullback to 8/13 EMA"
    return False, ema13_15m, price, "No pullback yet"

def check_trading():
    while True:
        try:
            trend, price = check_1h_trend()
            if price is None:
                print("Price None, skipping this round")
                time.sleep(300)
                continue
            if trend in ["BUY", "SELL"]:
                entry, sl_price, price2, reason = check_pullback(trend)
                if entry:
                    if trend == "BUY":
                        sl = sl_price - 1
                        tp = price2 + (price2 - sl) * 2.5
                        send_msg(f"BUY SIGNAL! XAUUSD CFD\nPrice: {price2:.2f}\nSL: {sl:.2f}\nTP: {tp:.2f}\nLot: 0.01 RR 1:2.5\n1H Trend BUY + {reason}!\n\nAfter trade, send /win or /loss!")
                    else:
                        sl = sl_price + 1
                        tp = price2 - (sl - price2) * 2.5
                        send_msg(f"SELL SIGNAL! XAUUSD CFD\nPrice: {price2:.2f}\nSL: {sl:.2f}\nTP: {tp:.2f}\nLot: 0.01 RR 1:2.5\n1H Trend SELL + {reason}!\n\nAfter trade, send /win or /loss!")
                else:
                    send_msg(f"Trend: {trend} - Price: {price:.2f}\n1H Trend is {trend}, waiting for pullback to 8/13 EMA on 15M/5M...")
            else:
                send_msg(f"Trend: WAIT - Price: {price:.2f}\n1H Trend not clear, waiting...")
        except Exception as e:
            print(f"check_trading error: {e}")
        time.sleep(300)

@app.route('/')
def home():
    return "Bot is alive! Shadowbot XAUUSD CFD trading bot running!"

@app.route('/webhook', methods=['POST'])
def webhook():
    global CHAT_ID
    data = request.get_json()
    if data and 'message' in data:
        new_chat_id = data['message']['chat']['id']
        if new_chat_id != CHAT_ID:
            CHAT