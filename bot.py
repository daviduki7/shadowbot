from flask import Flask, request
import requests
import threading
import time
import os

app = Flask(__name__)
TOKEN = "9122406848:AAFxS05Ve3zkXbQy3-5JIzHfBC8orJpzMQg"
URL = f"https://api.telegram.org/bot{TOKEN}/"
CHAT_ID = None

def send_msg(text):
    if CHAT_ID:
        requests.post(URL + "sendMessage", json={"chat_id": CHAT_ID, "text": text})

def get_gold_price():
    try:
        r = requests.get("https://data-api.binance.vision/api/v3/ticker/price?symbol=PAXGUSDT", timeout=10)
        return float(r.json()['price'])
    except:
        pass
    try:
        r = requests.get("https://api.coingecko.com/api/v3/simple/price?ids=pax-gold&vs_currencies=usd", timeout=10)
        return float(r.json()['pax-gold']['usd'])
    except:
        pass
    try:
        r = requests.get("https://api.metals.live/v1/spot/gold", timeout=10)
        return float(r.json()[0]['price'])
    except:
        pass
    try:
        r = requests.get("https://api.goldprice.org/v1/latest/price/XAU/USD", timeout=10)
        return float(r.json()['price'])
    except:
        return None

def check_trading():
    while True:
        try:
            price = get_gold_price()
            if price:
                send_msg(f"Bot checking XAUUSD - Price: {price:.2f} - Bot dey work!")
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
            reply = "Hello! I am Shadowbot XAUUSD! I go check Gold every 15min!"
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
