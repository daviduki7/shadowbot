from flask import Flask, request
import requests

app = Flask(__name__)
TOKEN = "9122406848:AAFxS05Ve3zkXbQy3-5JIzHfBC8orJpzMQg"
URL = f"https://api.telegram.org/bot{TOKEN}/"

@app.route('/')
def home():
    return "Bot is alive! Shadowbot is running!"

@app.route('/webhook', methods=['POST'])
def webhook():
    data = request.get_json()
    if data and 'message' in data:
        chat_id = data['message']['chat']['id']
        text = data['message'].get('text', '')
        if text == '/start':
            reply = "Hello! I am Shadowbot! How can I help you?"
        else:
            reply = f"You said: {text}"
        requests.post(URL + "sendMessage", json={"chat_id": chat_id, "text": reply})
    return "ok", 200

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=10000)
