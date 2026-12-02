from flask import Flask, request
import requests
import threading
import time
import os

app = Flask(__name__)
TOKEN = "9122406848:AAFxS05Ve3zkXbQy3-5JIzHfBC8orJpzMQg"
URL = f"https://api.telegram.org/bot{TOKEN}/"
CHAT_ID = None
last_price = None

def send_msg(text):
    if CHAT_ID:
        requests.post(URL + "sendMessage", json={"chat_id": CHAT_ID, "text": text})

def get_gold_price():
    try:
        r = requests.get("https://api.gold-api.com/price/XAU", timeout=10)
        data = r.json()
        return float(data['price'])
    except:
        try:
            r2 = requests.get("https://api.metals.live/v1/spot/gold", timeout=10)
            data2 = r2.json()
            return float(data2['price'])
        except:
            return None

def check_trading():
    global last_price
    while True:
        try:
            price = get_gold_price()
            if price:
                if last_price is None:
                    send_msg(f"XAUUSD Price: {price:.2f} - Bot dey monitor!")
                elif price > last_price + 5:
                    send_msg(f"BUY SIGNAL! XAUUSD don rise! Price: {price:.2f} - Previous: {last_price:.2f}")
                elif price < last_price - 5:
                    send_msg(f"SELL SIGNAL! XAUUSD don fall! Price: {price:.2f} - Previous: {last_price:.2f}")
                else:
                    send_msg(f"XAUUSD Price: {price:.2f} - No signal yet, still watching!")
                last_price = price
            else:
                send_msg("Bot checking XAUUSD - Price no show, but bot dey work!")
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
            reply = "Hello! I am Shadowbot XAUUSD! I go check Gold every 15min and send BUY/SELL signal!"
        elif text == '/status':
            price = get_gold_price()
            if price:
                reply = f"XAUUSD Price now: {price:.2f}"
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