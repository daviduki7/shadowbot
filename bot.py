from flask import Flask, request
import requests
import threading
import time
import yfinance as yf
import pandas as pd

app = Flask(__name__)
TOKEN = "9122406848:AAFxS05Ve3zkXbQy3-5JIzHfBC8orJpzMQg"
URL = f"https://api.telegram.org/bot{TOKEN}/"
CHAT_ID = None

def send_msg(text):
    if CHAT_ID:
        requests.post(URL + "sendMessage", json={"chat_id": CHAT_ID, "text": text})

def check_trading():
    global CHAT_ID
    while True:
        try:
            # Get Gold data - Daily, H1, 15m
            daily = yf.download("GC=F", period="60d", interval="1d", progress=False)
            h1 = yf.download("GC=F", period="5d", interval="1h", progress=False)
            m15 = yf.download("GC=F", period="2d", interval="15m", progress=False)
            
            if daily.empty or h1.empty or m15.empty:
                time.sleep(900)
                continue
            
            # STEP 1: Daily Bias - 50 EMA
            daily['EMA50'] = daily['Close'].ewm(span=50, adjust=False).mean()
            last_daily = daily.iloc[-1]
            bias = "BUY" if last_daily['Close'] > last_daily['EMA50'] else "SELL"
            
            # STEP 2: H1 CHOCH - break last High/Low
            last_high = h1['High'].iloc[-20:-1].max()
            last_low = h1['Low'].iloc[-20:-1].min()
            current_h1 = h1.iloc[-1]['Close']
            choch = False
            if bias == "BUY" and current_h1 > last_high:
                choch = True
            if bias == "SELL" and current_h1 < last_low:
                choch = True
            
            # STEP 3: 15m Entry - 9/21 EMA
            m15['EMA9'] = m15['Close'].ewm(span=9, adjust=False).mean()
            m15['EMA21'] = m15['Close'].ewm(span=21, adjust=False).mean()
            m15['EMA50'] = m15['Close'].ewm(span=50, adjust=False).mean()
            last = m15.iloc[-1]
            prev = m15.iloc[-2]
            
            entry = False
            if bias == "BUY":
                if prev['EMA9'] < prev['EMA21'] and last['EMA9'] > last['EMA21'] and last['Close'] > last['EMA21']:
                    entry = True
            else:
                if prev['EMA9'] > prev['EMA21'] and last['EMA9'] < last['EMA21'] and last['Close'] < last['EMA21']:
                    entry = True
            
            price = float(last['Close'])
            if entry and choch:
                sl = price - 10 if bias == "BUY" else price + 10
                tp = price + 20 if bias == "BUY" else price - 20
                msg = f"🚨 XAUUSD SIGNAL 🚨\n\nBias: {bias}\nPrice: {price:.2f}\nSL: {sl:.2f}\nTP: {tp:.2f}\n\nCHOCH don happen! 9/21 cross don happen!"
                send_msg(msg)
            elif CHAT_ID:
                # Send status every 15min so you know bot dey work
                send_msg(f"✅ Bot checking XAUUSD...\nBias: {bias} | Price: {price:.2f}\nCHOCH: {choch} | Entry: {entry}")
        except Exception as e:
            print(e)
        time.sleep(900)  # check every 15 minutes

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
            reply = "Hello! I am Shadowbot XAUUSD!\n\nI go check Gold every 15min and send you signal when BUY/SELL ready!\n\nType /status to check now!"
        elif text == '/status':
            reply = "Checking XAUUSD now... wait 10 seconds, I go send you update!"
            threading.Thread(target=check_trading, daemon=True).start()
        else:
            reply = f"You said: {text}"
        requests.post(URL + "sendMessage", json={"chat_id": CHAT_ID, "text": reply})
    return "ok", 200

if __name__ == '__main__':
    threading.Thread(target=check_trading, daemon=True).start()
    app.run(host='0.0.0.0', port=10000)a
