from flask import Flask, request
import requests
import threading
import time
import os
import json
import pandas as pd
from datetime import datetime

app = Flask(__name__)
TOKEN = "9122406848:AAFxS05Ve3zkXbQy3-5JIzHfBC8orJpzMQg"
URL = f"https://api.telegram.org/bot{TOKEN}/"
CHAT_ID_FILE = "chat_id.json"
TRACKER_FILE = "tracker.json"
AI_FILE = "ai_history.json"
SETTINGS_FILE = "settings.json"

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

def load_ai():
    try:
        with open(AI_FILE, "r") as f:
            return json.load(f)
    except:
        return {"signals": [], "learned": {"buy_winrate": 0, "sell_winrate": 0, "streak_loss": 0, "tighten": False}}

def save_ai(data):
    with open(AI_FILE, "w") as f:
        json.dump(data, f)

def load_settings():
    try:
        with open(SETTINGS_FILE, "r") as f:
            return json.load(f)
    except:
        return {"running": True, "signal_only": False}

def save_settings(data):
    with open(SETTINGS_FILE, "w") as f:
        json.dump(data, f)

def send_msg(text):
    global CHAT_ID
    if CHAT_ID:
        try:
            requests.post(URL + "sendMessage", json={"chat_id": CHAT_ID, "text": text}, timeout=10)
        except Exception as e:
            print(f"Send failed: {e}")

def get_live_price():
    try:
        url = "https://query1.finance.yahoo.com/v8/finance/chart/GC=F?interval=1m&range=1d"
        r = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
        data = r.json()
        price = data["chart"]["result"][0]["meta"]["regularMarketPrice"]
        return float(price)
    except Exception as e:
        print(f"live price failed: {e}")
        try:
            url2 = "https://query1.finance.yahoo.com/v8/finance/chart/XAUUSD=X?interval=1m&range=1d"
            r2 = requests.get(url2, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
            data2 = r2.json()
            price2 = data2["chart"]["result"][0]["meta"]["regularMarketPrice"]
            return float(price2)
        except Exception as e2:
            print(f"backup price failed: {e2}")
            return None

def get_data(interval, limit=100):
    try:
        yahoo_interval = interval
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/GC=F?interval={yahoo_interval}&range=5d"
        r = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
        data = r.json()
        result = data["chart"]["result"][0]
        quotes = result["indicators"]["quote"][0]
        df = pd.DataFrame({
            "open": quotes["open"],
            "high": quotes["high"],
            "low": quotes["low"],
            "close": quotes["close"],
            "volume": quotes["volume"]
        })
        df = df.dropna()
        df = df.tail(limit)
        return df
    except Exception as e:
        print(f"get_data failed {interval}: {e}")
        return None

def calculate_ema(series, period):
    return series.ewm(span=period, adjust=False).mean()

def calculate_macd(df):
    ema12 = calculate_ema(df['close'], 12)
    ema26 = calculate_ema(df['close'], 26)
    macd_line = ema12 - ema26
    signal_line = macd_line.ewm(span=9, adjust=False).mean()
    return macd_line, signal_line

def check_1h_trend():
    df_1h = get_data("1h", 100)
    if df_1h is None:
        return "WAIT", get_live_price()
    df_1h['ema5'] = calculate_ema(df_1h['close'], 5)
    df_1h['ema8'] = calculate_ema(df_1h['close'], 8)
    df_1h['ema13'] = calculate_ema(df_1h['close'], 13)
    macd, signal = calculate_macd(df_1h)
    df_1h['macd'] = macd
    df_1h['signal'] = signal
    last = df_1h.iloc[-1]
    price = get_live_price() or float(last['close'])
    bullish = last['ema5'] > last['ema8'] > last['ema13'] and last['macd'] > last['signal']
    bearish = last['ema5'] < last['ema8'] < last['ema13'] and last['macd'] < last['signal']
    if bullish:
        return "BUY", price
    elif bearish:
        return "SELL", price
    else:
        return "WAIT", price

def check_pullback(trend):
    df_15m = get_data("15m", 100)
    df_5m = get_data("5m", 100)
    if df_15m is None or df_5m is None:
        return False, None, None, None
    for df in [df_15m, df_5m]:
        df['ema5'] = calculate_ema(df['close'], 5)
        df['ema8'] = calculate_ema(df['close'], 8)
        df['ema13'] = calculate_ema(df['close'], 13)
    last_15m = df_15m.iloc[-1]
    last_5m = df_5m.iloc[-1]
    price = get_live_price() or float(last_5m['close'])
    ema8_15m = float(last_15m['ema8'])
    ema13_15m = float(last_15m['ema13'])
    ema8_5m = float(last_5m['ema8'])
    ema13_5m = float(last_5m['ema13'])
    ai = load_ai()
    tighten = ai.get("learned", {}).get("tighten", False)
    distance = 1.5 if tighten else 2.0
    if trend == "BUY":
        if abs(price - ema8_15m) < distance or abs(price - ema13_15m) < distance or abs(price - ema8_5m) < distance or abs(price - ema13_5m) < distance:
            return True, ema13_15m, price, "15M/5M Pullback to 8/13 EMA"
    elif trend == "SELL":
        if abs(price - ema8_15m) < distance or abs(price - ema13_15m) < distance or abs(price - ema8_5m) < distance or abs(price - ema13_5m) < distance:
            return True, ema13_15m, price, "15M/5M Pullback to 8/13 EMA"
    return False, ema13_15m, price, "No pullback yet"

def record_signal(trend, price):
    ai = load_ai()
    ai["signals"].append({"trend": trend, "price": price, "time": datetime.now().strftime("%Y-%m-%d %H:%M"), "result": "PENDING"})
    if len(ai["signals"]) > 200:
        ai["signals"] = ai["signals"][-200:]
    save_ai(ai)

def update_ai_learning(result):
    ai = load_ai()
    tracker = load_tracker()
    signals = ai["signals"]
    for s in reversed(signals):
        if s["result"] == "PENDING":
            s["result"] = result
            break
    buy_trades = [s for s in signals if s["trend"] == "BUY" and s["result"] != "PENDING"]
    sell_trades = [s for s in signals if s["trend"] == "SELL" and s["result"] != "PENDING"]
    buy_wins = len([s for s in buy_trades if s["result"] == "WIN"])
    sell_wins = len([s for s in sell_trades if s["result"] == "WIN"])
    buy_wr = (buy_wins / len(buy_trades) * 100) if buy_trades else 0
    sell_wr = (sell_wins / len(sell_trades) * 100) if sell_trades else 0
    streak = 0
    for t in reversed(tracker["trades"][-10:]):
        if t == "LOSS":
            streak += 1
        else:
            break
    tighten = streak >= 3
    ai["learned"] = {"buy_winrate": buy_wr, "sell_winrate": sell_wr, "streak_loss": streak, "tighten": tighten}
    save_ai(ai)
    return ai["learned"]

def check_trading():
    while True:
        try:
            settings = load_settings()
            if not settings.get("running", True):
                print("Bot stopped, skipping")
                time.sleep(300)
                continue
            trend, price = check_1h_trend()
            if price is None:
                print("Price None, skipping")
                time.sleep(300)
                continue
            signal_only = settings.get("signal_only", False)
            if trend in ["BUY", "SELL"]:
                entry, sl_price, price2, reason = check_pullback(trend)
                if entry:
                    record_signal(trend, price2)
                    if trend == "BUY":
                        sl = sl_price - 1
                        tp = price2 + (price2 - sl) * 2.5
                        msg = f"BUY SIGNAL! XAUUSD CFD\nPrice: {price2:.2f}\nSL: {sl:.2f}\nTP: {tp:.2f}\nLot: 0.01 RR 1:2.5\n1H Trend BUY + {reason}!\n\nAfter trade, send /win or /loss!"
                        send_msg(msg)
                    else:
                        sl = sl_price + 1
                        tp = price2 - (sl - price2) * 2.5
                        msg = f"SELL SIGNAL! XAUUSD CFD\nPrice: {price2:.2f}\nSL: {sl:.2f}\nTP: {tp:.2f}\nLot: 0.01 RR 1:2.5\n1H Trend SELL + {reason}!\n\nAfter trade, send /win or /loss!"
                        send_msg(msg)
                else:
                    if not signal_only:
                        msg = f"Trend: {trend} - Price: {price:.2f}\n1H Trend is {trend}, waiting for pullback to 8/13 EMA on 15M/5M..."
                        send_msg(msg)
            else:
                if not signal_only:
                    msg = f"Trend: WAIT - Price: {price:.2f}\n1H Trend not clear, waiting..."
                    send_msg(msg)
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
            CHAT_ID = new_chat_id
            save_chat_id(CHAT_ID)
        text = data['message'].get('text', '')
        tracker = load_tracker()
        if text == '/start':
            reply = "Hello! I am Shadowbot XAUUSD CFD! I check your strategy every 5 minutes: 1H EMA 5/8/13 + MACD, then 15M/5M pullback to 8/13 EMA!\n\nCommands:\n/status - Price & Trend\n/winrate - Win rate tracker\n/win - Record win (+2.5R)\n/loss - Record loss (-1R)\n/learn - AI learning\n/history - Last signals\n/stop - Stop checking\n/startcheck - Start checking again\n/signalonly - Only send BUY/SELL\n/all - Send everything\n/reset - Reset tracker"
        elif text == '/status':
            trend, price = check_1h_trend()
            if price:
                reply = f"XAUUSD CFD Price now