from flask import Flask, request
import requests
import threading
import time
import os
import json
import pandas as pd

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
    with open(CHAT_ID_FILE, "w") as f:
        json.dump({"chat_id": chat_id}, f)

def send_msg(chat_id, text):
    try:
        requests.post(URL + "sendMessage", json={"chat_id": chat_id, "text": text, "parse_mode": "Markdown"})
    except Exception as e:
        print("Send error:", e)

def get_price():
    try:
        url = "https://query1.finance.yahoo.com/v8/finance/chart/GC=F?interval=1m&range=1d"
        r = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
        data = r.json()
        price = data["chart"]["result"][0]["meta"]["regularMarketPrice"]
        return float(price)
    except Exception as e:
        print("Price error:", e)
        try:
            url2 = "https://query1.finance.yahoo.com/v8/finance/chart/XAUUSD=X?interval=1m&range=1d"
            r2 = requests.get(url2, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
            data2 = r2.json()
            price2 = data2["chart"]["result"][0]["meta"]["regularMarketPrice"]
            return float(price2)
        except Exception as e2:
            print("Backup price error:", e2)
            return None

def get_klines():
    try:
        url = "https://query1.finance.yahoo.com/v8/finance/chart/GC=F?interval=15m&range=1d"
        r = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
        data = r.json()
        result = data["chart"]["result"][0]
        timestamps = result["timestamp"]
        quotes = result["indicators"]["quote"][0]
        df = pd.DataFrame({
            "open": quotes["open"],
            "high": quotes["high"],
            "low": quotes["low"],
            "close": quotes["close"],
            "volume": quotes["volume"]
        })
        df = df.dropna()
        return df
    except Exception as e:
        print("Kline error:", e)
        return None

def check_trading():
    while True:
        try:
            chat_id = load_chat_id()
            if chat_id:
                price = get_price()
                if price:
                    df = get_klines()
                    if df is not None and len(df) >= 2:
                        last = df.iloc[-1]
                        msg = f"💰 *XAUUSD Price:* ${price:.2f}\n📊 *15m:* O:{last['open']:.2f} H:{last['high']:.2f} L:{last['low']:.2f} C:{last['close']:.2f}\n⏰ {time.strftime('%H:%M:%S')}"
                        send_msg(chat_id, msg)
                    else:
                        msg = f"💰 *XAUUSD Price:* ${price:.2f}\n⏰ {time.strftime('%H:%M:%S')}"
                        send_msg(chat_id, msg)
        except Exception as e:
            print("Trading error:", e)
        time.sleep(900)

@app.route("/", methods=["GET"])
def home():
    return "Bot is running!"

@app.route("/webhook", methods=["POST"])
def webhook():
    try:
        data = request.get_json(force=True)
        print("Webhook data:", data)
        if "message" in data:
            chat_id = data["message"]["chat"]["id"]
            text = data["message"].get("text", "")
            save_chat_id(chat_id)
            if text == "/start":
                price = get_price()
                if price:
                    send_msg(chat_id, f"✅ *ShadowBot Activated!*\n💰 XAUUSD: ${price:.2f}\n\nCommands:\n/status - Check price\n/price - Live price")
                else:
                    send_msg(chat_id, "✅ *ShadowBot Activated!*\nPrice loading... Send /status")
            elif text == "/status" or text == "/price":
                price = get_price()
                if price:
                    send_msg(chat_id, f"💰 *XAUUSD Price:* ${price:.2f}")
                else:
                    send_msg(chat_id, "⚠️ Price no load, try again!")
            else:
                send_msg(chat_id, "✅ Bot is working! Send /status")
        return "ok", 200
    except Exception as e:
        print("Webhook error:", e)
        return "ok", 200

if __name__ == "__main__":
    threading.Thread(target=check_trading, daemon=True).start()
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)