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
BINANCE = "https://data-api.binance.vision/api/v3"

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
        r = requests.get(f"{BINANCE}/ticker/price?symbol=PAXGUSDT", timeout=10)
        return float(r.json()["price"])
    except Exception as e:
        print("Price error:", e)
        return None

def get_klines():
    try:
        r = requests.get(f"{BINANCE}/klines?symbol=PAXGUSDT&interval=15m&limit=100", timeout=10)
        data = r.json()
        df = pd.DataFrame(data, columns=["open_time","open","high","low","close","volume","close_time","qav","num_trades","taker_base","taker_quote","ignore"])
        df["close"] = df["close"].astype(float)
        df["high"] = df["high"].astype(float)
        df["low"] = df["low"].astype(float)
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
                    if df is not None:
                        last = df.iloc[-1]
                        msg = f"💰 *PAXG Price:* ${price:.2f}\n📊 *15m:* O:{last['open']} H:{last['high']} L:{last['low']} C:{last['close']}\n⏰ {time.strftime('%H:%M:%S')}"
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
                    send_msg(chat_id, f"✅ *ShadowBot Activated!*\n💰 PAXG: ${price:.2f}\n\nCommands:\n/status - Check price\n/price - Live price")
                else:
                    send_msg(chat_id, "✅ *ShadowBot Activated!*\nPrice loading... Send /status")
            elif text == "/status" or text == "/price":
                price = get_price()
                if price:
                    send_msg(chat_id, f"💰 *PAXG Price:* ${price:.2f}")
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