from flask import Flask, request
import requests
import threading
import time
import os

app = Flask(__name__)
TOKEN = "9122406848:AAFxS05Ve3zkXbQy3-5JIzHfBC8orJpzMQg"
URL = f"https://api.telegram.org/bot{TOKEN}/"
CHAT_ID = None

META_TOKEN = "eyJhbGciOiJSUzUxMiIsInR5cCI6IkpXVCJ9.eyJfaWQiOiIwNTUwOGE2MjFmNDZjMmI1OWMzNzUzN2RmMDg1ZjEyMCIsImFjY2Vzc1J1bGVzIjpbeyJpZCI6InRyYWRpbmctYWNjb3VudC1tYW5hZ2VtZW50LWFwaSIsIm1ldGhvZHMiOlsidHJhZGluZy1hY2NvdW50LW1hbmFnZW1lbnQtYXBpOnJlc3Q6cHVibGljOio6KiJdLCJyb2xlcyI6WyJyZWFkZXIiLCJ3cml0ZXIiXSwicmVzb3VyY2VzIjpbIio6JFVTRVJfSUQkOioiXX0seyJpZCI6Im1ldGFhcGktcmVzdC1hcGkiLCJtZXRob2RzIjpbIm1ldGFhcGktYXBpOnJlc3Q6cHVibGljOio6KiJdLCJyb2xlcyI6WyJyZWFkZXIiLCJ3cml0ZXIiXSwicmVzb3VyY2VzIjpbIio6JFVTRVJfSUQkOioiXX0seyJpZCI6Im1ldGFhcGktcnBjLWFwaSIsIm1ldGhvZHMiOlsibWV0YWFwaS1hcGk6d3M6cHVibGljOio6KiJdLCJyb2xlcyI6WyJyZWFkZXIiLCJ3cml0ZXIiXSwicmVzb3VyY2VzIjpbIio6JFVTRVJfSUQkOioiXX0seyJpZCI6Im1ldGFhcGktcmVhbC10aW1lLXN0cmVhbWluZy1hcGkiLCJtZXRob2RzIjpbIm1ldGFhcGktYXBpOndzOnB1YmxpYzoqOioiXSwicm9sZXMiOlsicmVhZGVyIiwid3JpdGVyIl0sInJlc291cmNlcyI6WyIqOiRVU0VSX0lEJDoqIl19LHsiaWQiOiJtZXRhc3RhdHMtYXBpIiwibWV0aG9kcyI6WyJtZXRhc3RhdHMtYXBpOnJlc3Q6cHVibGljOio6KiJdLCJyb2xlcyI6WyJyZWFkZXIiLCJ3cml0ZXIiXSwicmVzb3VyY2VzIjpbIio6JFVTRVJfSUQkOioiXX0seyJpZCI6InJpc2stbWFuYWdlbWVudC1hcGkiLCJtZXRob2RzIjpbInJpc2stbWFuYWdlbWVudC1hcGk6cmVzdDpwdWJsaWM6KjoqIl0sInJvbGVzIjpbInJlYWRlciIsIndyaXRlciJdLCJyZXNvdXJjZXMiOlsiKjokVVNFUl9JRCQ6KiJdfSx7ImlkIjoiY29weWZhY3RvcnktYXBpIiwibWV0aG9kcyI6WyJjb3B5ZmFjdG9yeS1hcGk6cmVzdDpwdWJsaWM6KjoqIl0sInJvbGVzIjpbInJlYWRlciIsIndyaXRlciJdLCJyZXNvdXJjZXMiOlsiKjokVVNFUl9JRCQ6KiJdfSx7ImlkIjoibXQtbWFuYWdlci1hcGkiLCJtZXRob2RzIjpbIm10LW1hbmFnZXItYXBpOnJlc3Q6ZGVhbGluZzoqOioiLCJtdC1tYW5hZ2VyLWFwaTpyZXN0OnB1YmxpYzoqOioiXSwicm9sZXMiOlsicmVhZGVyIiwid3JpdGVyIl0sInJlc291cmNlcyI6WyIqOiRVU0VSX0lEJDoqIl19LHsiaWQiOiJiaWxsaW5nLWFwaSIsIm1ldGhvZHMiOlsiYmlsbGluZy1hcGk6cmVzdDpwdWJsaWM6KjoqIl0sInJvbGVzIjpbInJlYWRlciJdLCJyZXNvdXJjZXMiOlsiKjokVVNFUl9JRCQ6KiJdfV0sImlnbm9yZVJhdGVMaW1pdHMiOmZhbHNlLCJ0b2tlbklkIjoiMjAyMTAyMTMiLCJpbXBlcnNvbmF0ZWQiOmZhbHNlLCJyZWFsVXNlcklkIjoiMDU1MDhhNjIxZjQ2YzJiNTljMzc1MzdkZjA4NWYxMjAiLCJpYXQiOjE3OTYyMjk1MzN9.KSNlO0wz5tSFhUtRHV51Jh0sDoW6P7e4kfaDqiHxs11_fJgGEmqtbOCXpIbPmlClEh74UQPqXSdtmx0Nn0tVdQ7beVrdjknYy5HuHEuBeg8v1kcledEEKooymmt7tLAwQZJr1Xr1f2pj0Oce88tW94AyCjIpVoTLjMbD1_YpGbSB3zJ1dCSH0m2V_3WjEDi3MCIjTtujUgy_aufG8Ab8x7U73ws_LFSNKPa-F5TvUCD0lG0-jrZfo6HZnAD8C1Ep0cm3KibKgGFnx5rvrcx7ufKcoDTr9dltk-_0a5SfBb1NoMPqR8Y8qOAN_fwrUDevkfZpEW5NqTaqwj4PAQHsECsmp0cTbIT2Dwtznunz-LNGPFtbXJ7neigl9cvf2HbWJTlFhW4v7Ghy4PdioSzw0qr_iZp7dFmagjG5-f3PmWzoPaUgx1yqRPMr4S41-nUry9yQjE2s9XWMdK19td3XVr0cZKbY9zo7Pyw4clIQk2JcXyzSka_Ec5G00I5MiWBwJBUHx_mMek-MgknkJekGpJeFriTO64IzLDtAO9cfDXNgc3S5bEsdBzTAT9TDaES9wUoc5p9bpR9YX6EUh543f8cOKx8JxZhhVr1VepZNTjQLRByldlt-SFsq1mEbIKw21BR6Gl9jLAz9-rv5M_CvZdlsFdru2QHYyPYHOtTYSJ4"
ACCOUNT_ID = "e106e81f-8604-488b-94a4-0b8b68a6e583"

def send_msg(text):
    if CHAT_ID:
        requests.post(URL + "sendMessage", json={"chat_id": CHAT_ID, "text": text})

def get_gold_price():
    try:
        headers = {"auth-token": META_TOKEN}
        url = f"https://mt-client-api-v1.london.agiliumtrade.ai/users/current/accounts/{ACCOUNT_ID}/metatrader-account-api/symbols/XAUUSD/current-price"
        r = requests.get(url, headers=headers, timeout=10)
        data = r.json()
        return float(data['ask'])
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