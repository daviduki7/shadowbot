from flask import Flask, request
import requests
import threading
import time
import os
import json
import hmac
import pandas as pd
from datetime import datetime, timezone

app = Flask(__name__)

TOKEN = os.environ.get("TELEGRAM_TOKEN", "").strip()
URL = f"https://api.telegram.org/bot{TOKEN}/" if TOKEN else ""
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "").strip()

DEFAULT_ALLOWED_ID = 8274694726

CHAT_ID_FILE = "chat_id.json"
TRACKER_FILE = "tracker.json"
AI_FILE = "ai_history.json"
SETTINGS_FILE = "settings.json"
PRICE_CACHE_FILE = "price_cache.json"


def load_chat_id():
    try:
        with open(CHAT_ID_FILE, "r") as f:
            data = json.load(f)
            cid = data.get("chat_id")
            return int(cid) if cid is not None else DEFAULT_ALLOWED_ID
    except Exception:
        return DEFAULT_ALLOWED_ID


def save_chat_id(chat_id):
    try:
        with open(CHAT_ID_FILE, "w") as f:
            json.dump({"chat_id": int(chat_id)}, f)
    except Exception as e:
        print(f"Save chat_id failed: {e}", flush=True)


CHAT_ID = load_chat_id()


def get_allowed_chat_ids():
    raw = os.environ.get("ALLOWED_CHAT_IDS", "").strip()
    ids = set()
    if raw:
        for part in raw.split(","):
            part = part.strip()
            if part.lstrip("-").isdigit():
                ids.add(int(part))
    if not ids:
        ids.add(DEFAULT_ALLOWED_ID)
    return ids


def is_authorized_sender(sender_chat_id, sender_user_id):
    allowed = get_allowed_chat_ids()
    return (sender_chat_id in allowed) or (sender_user_id in allowed)


def load_tracker():
    try:
        with open(TRACKER_FILE, "r") as f:
            return json.load(f)
    except Exception:
        return {"wins": 0, "losses": 0, "total_pnl_r": 0.0, "trades": []}


def save_tracker(data):
    with open(TRACKER_FILE, "w") as f:
        json.dump(data, f)


def load_ai():
    try:
        with open(AI_FILE, "r") as f:
            return json.load(f)
    except Exception:
        return {
            "signals": [],
            "learned": {
                "buy_winrate": 0,
                "sell_winrate": 0,
                "streak_loss": 0,
                "tighten": False,
                "bad_hours": []
            }
        }


def save_ai(data):
    with open(AI_FILE, "w") as f:
        json.dump(data, f)


def load_settings():
    try:
        with open(SETTINGS_FILE, "r") as f:
            return json.load(f)
    except Exception:
        return {"running": True, "signal_only": False}


def save_settings(data):
    with open(SETTINGS_FILE, "w") as f:
        json.dump(data, f)


def load_price_cache():
    try:
        with open(PRICE_CACHE_FILE, "r") as f:
            return json.load(f)
    except Exception:
        return {"price": None, "ts": 0.0}


def save_price_cache(price, ts):
    try:
        with open(PRICE_CACHE_FILE, "w") as f:
            json.dump({"price": float(price), "ts": float(ts)}, f)
    except Exception as e:
        print(f"Save price cache failed: {e}", flush=True)


def send_msg(text, chat_id=None):
    if not TOKEN or not URL:
        print("Send failed: TELEGRAM_TOKEN is not set", flush=True)
        return
    target_id = chat_id if chat_id is not None else CHAT_ID
    if target_id and is_authorized_sender(int(target_id), int(target_id)):
        try:
            requests.post(
                URL + "sendMessage",
                json={"chat_id": int(target_id), "text": text},
                timeout=10
            )
        except Exception as e:
            print(f"Send failed: {e}", flush=True)


def get_twelvedata_key():
    return os.environ.get("TWELVEDATA_KEY", "").strip()


def get_live_price(max_age_sec=900):
    now_ts = time.time()
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    td_key = get_twelvedata_key()

    # 1. Primary: Twelve Data XAU/USD spot price
    if td_key:
        try:
            r = requests.get(
                "https://api.twelvedata.com/price",
                params={"symbol": "XAU/USD", "apikey": td_key},
                timeout=10,
                headers=headers
            )
            r.raise_for_status()
            data = r.json()
            if "price" in data and data["price"] is not None:
                val = float(data["price"])
                save_price_cache(val, now_ts)
                return val
            else:
                print(f"TwelveData price response without price: {data}", flush=True)
        except Exception as e:
            print(f"TwelveData price failed: {e}", flush=True)

    # 2. Secondary: Yahoo Finance chart meta price across query1/query2
    for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
        for sym in ("GC=F", "XAUUSD=X"):
            try:
                url = f"https://{host}/v8/finance/chart/{sym}?interval=1m&range=1d"
                r = requests.get(url, timeout=10, headers=headers)
                r.raise_for_status()
                data = r.json()
                price = data["chart"]["result"][0]["meta"].get("regularMarketPrice")
                if price is not None:
                    val = float(price)
                    save_price_cache(val, now_ts)
                    return val
            except Exception as e:
                print(f"Yahoo price failed ({host}/{sym}): {e}", flush=True)

    # 3. Fallback: Latest candle close from available chart data
    for interval in ("5m", "1h", "15m"):
        try:
            df = get_data(interval, limit=5)
            if df is not None and not df.empty:
                val = float(df.iloc[-1]["close"])
                save_price_cache(val, now_ts)
                return val
        except Exception as e:
            print(f"Candle price fallback failed ({interval}): {e}", flush=True)

    # 4. Last resort: Disk-cached price within max_age_sec
    cache = load_price_cache()
    if cache.get("price") is not None and (now_ts - float(cache.get("ts", 0))) <= max_age_sec:
        return float(cache["price"])

    return None


def _get_twelvedata_candles(interval, limit=100, td_key=""):
    td_interval_map = {
        "1m": "1min",
        "5m": "5min",
        "15m": "15min",
        "1h": "1h",
        "4h": "4h",
        "1d": "1day"
    }
    td_interval = td_interval_map.get(interval)
    if not td_key or not td_interval:
        return None

    try:
        r = requests.get(
            "https://api.twelvedata.com/time_series",
            params={
                "symbol": "XAU/USD",
                "interval": td_interval,
                "outputsize": min(max(int(limit), 20), 500),
                "apikey": td_key
            },
            timeout=12
        )
        r.raise_for_status()
        data = r.json()
        values = data.get("values")
        if not values:
            print(f"TwelveData time_series empty/error ({interval}): {data}", flush=True)
            return None

        rows = []
        for item in reversed(values):
            dt_str = item.get("datetime", "")
            try:
                ts = datetime.strptime(dt_str, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
            except ValueError:
                ts = datetime.strptime(dt_str, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()

            rows.append({
                "timestamp": ts,
                "open": float(item["open"]),
                "high": float(item["high"]),
                "low": float(item["low"]),
                "close": float(item["close"]),
                "volume": float(item.get("volume") or 0.0)
            })

        df = pd.DataFrame(rows).dropna().tail(limit).reset_index(drop=True)
        return df if not df.empty else None
    except Exception as e:
        print(f"TwelveData get_data failed ({interval}): {e}", flush=True)
        return None


def get_data(interval, limit=100):
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

    # 1. Try Yahoo Finance across query1/query2
    for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
        try:
            url = f"https://{host}/v8/finance/chart/GC=F?interval={interval}&range=5d"
            r = requests.get(url, timeout=10, headers=headers)
            r.raise_for_status()
            data = r.json()
            result = data["chart"]["result"][0]
            timestamps = result.get("timestamp", [])
            quotes = result["indicators"]["quote"][0]
            df = pd.DataFrame({
                "timestamp": timestamps,
                "open": quotes["open"],
                "high": quotes["high"],
                "low": quotes["low"],
                "close": quotes["close"],
                "volume": quotes["volume"]
            })
            df = df.dropna().tail(limit).reset_index(drop=True)
            if not df.empty:
                return df
        except Exception as e:
            print(f"get_data failed ({host}/{interval}): {e}", flush=True)

    # 2. Fallback to Twelve Data candles if API key is configured
    td_key = get_twelvedata_key()
    if td_key:
        return _get_twelvedata_candles(interval, limit=limit, td_key=td_key)

    return None


def get_last_closed_bar(df, interval_seconds):
    now_ts = datetime.now(timezone.utc).timestamp()
    last_bar_ts = float(df.iloc[-1]["timestamp"])
    if len(df) >= 2 and now_ts < (last_bar_ts + interval_seconds):
        return df.iloc[-2]
    return df.iloc[-1]


def calculate_ema(series, period):
    return series.ewm(span=period, adjust=False).mean()


def calculate_macd(df):
    ema12 = calculate_ema(df['close'], 12)
    ema26 = calculate_ema(df['close'], 26)
    macd_line = ema12 - ema26
    signal_line = macd_line.ewm(span=9, adjust=False).mean()
    return macd_line, signal_line


def calculate_rsi(series, period=14):
    delta = series.diff()
    gain = (delta.where(delta > 0, 0.0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0.0)).rolling(window=period).mean()
    rs = gain / loss.replace(0, pd.NA)
    rsi = 100 - (100 / (1 + rs))
    return rsi.fillna(50.0)


def calculate_atr(df, period=14):
    high_low = df['high'] - df['low']
    high_close = (df['high'] - df['close'].shift()).abs()
    low_close = (df['low'] - df['close'].shift()).abs()
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    atr = tr.rolling(window=period).mean()
    return atr


def is_trading_session():
    now_utc = datetime.now(timezone.utc)
    hour = now_utc.hour
    return 7 <= hour < 22


def check_candle_confirmation(df, trend, interval_seconds=300):
    now_ts = datetime.now(timezone.utc).timestamp()
    last_bar_ts = float(df.iloc[-1]["timestamp"])
    if len(df) >= 3 and now_ts < (last_bar_ts + interval_seconds):
        curr = df.iloc[-2]
        prev = df.iloc[-3]
        vol_slice = df.iloc[-22:-2]["volume"]
    elif len(df) >= 2:
        curr = df.iloc[-1]
        prev = df.iloc[-2]
        vol_slice = df.iloc[-21:-1]["volume"]
    else:
        return False, "Not enough bars"

    o, h, l, c = float(curr["open"]), float(curr["high"]), float(curr["low"]), float(curr["close"])
    po, pc = float(prev["open"]), float(prev["close"])

    total_range = h - l
    if total_range <= 0:
        return False, "Zero range candle"

    body = abs(c - o)
    prev_body = abs(pc - po)
    upper_wick = h - max(o, c)
    lower_wick = min(o, c) - l

    curr_vol = float(curr.get("volume", 0) or 0)
    avg_vol = float(vol_slice.mean()) if len(vol_slice) > 0 and pd.notna(vol_slice.mean()) else 0.0
    if curr_vol > 0 and avg_vol > 0 and curr_vol < (avg_vol * 1.1):
        return False, "Low candle volume"

    prev_range = float(prev["high"]) - float(prev["low"])
    prev_is_doji = prev_range > 0 and (prev_body <= 0.15 * prev_range)

    if trend == "BUY":
        bull_engulfing = (c > o) and (pc < po) and (c >= po) and (o <= pc) and (body > prev_body)
        bull_pin = (lower_wick >= body * 2.0) and (lower_wick >= total_range * 0.55) and (c >= o)
        doji_confirm = prev_is_doji and (c > o) and (c > float(prev["high"]))

        if bull_engulfing:
            return True, "Bullish Engulfing"
        if bull_pin:
            return True, "Bullish Pin Bar"
        if doji_confirm:
            return True, "Doji + Bullish Breakout"

    elif trend == "SELL":
        bear_engulfing = (c < o) and (pc > po) and (c <= po) and (o >= pc) and (body > prev_body)
        bear_pin = (upper_wick >= body * 2.0) and (upper_wick >= total_range * 0.55) and (c <= o)
        doji_confirm = prev_is_doji and (c < o) and (c < float(prev["low"]))

        if bear_engulfing:
            return True, "Bearish Engulfing"
        if bear_pin:
            return True, "Bearish Pin Bar"
        if doji_confirm:
            return True, "Doji + Bearish Breakdown"

    return False, "No confirmation candle"


def check_1h_trend():
    df_1h = get_data("1h", 100)
    if df_1h is None or len(df_1h) < 20:
        return "WAIT", get_live_price(), None, None, None

    df_1h['ema5'] = calculate_ema(df_1h['close'], 5)
    df_1h['ema8'] = calculate_ema(df_1h['close'], 8)
    df_1h['ema13'] = calculate_ema(df_1h['close'], 13)
    macd, signal = calculate_macd(df_1h)
    df_1h['macd'] = macd
    df_1h['signal'] = signal
    df_1h['rsi'] = calculate_rsi(df_1h['close'], 14)
    df_1h['atr'] = calculate_atr(df_1h, 14)

    closed = get_last_closed_bar(df_1h, 3600)
    price = get_live_price()
    if price is None and pd.notna(closed['close']):
        price = float(closed['close'])

    rsi = float(closed['rsi']) if pd.notna(closed['rsi']) else 50.0
    atr = float(closed['atr']) if pd.notna(closed['atr']) else 2.0
    ema_spread = abs(float(closed['ema5']) - float(closed['ema13']))
    has_trend_room = ema_spread >= (atr * 0.15)

    bullish = (
        has_trend_room
        and closed['ema5'] > closed['ema8'] > closed['ema13']
        and closed['macd'] > closed['signal']
        and 50 < rsi < 70
    )
    bearish = (
        has_trend_room
        and closed['ema5'] < closed['ema8'] < closed['ema13']
        and closed['macd'] < closed['signal']
        and 30 < rsi < 50
    )
    if bullish:
        return "BUY", price, rsi, atr, ema_spread
    elif bearish:
        return "SELL", price, rsi, atr, ema_spread
    else:
        return "WAIT", price, rsi, atr, ema_spread


def check_pullback(trend):
    df_15m = get_data("15m", 100)
    df_5m = get_data("5m", 100)
    if df_15m is None or df_5m is None or len(df_15m) < 20 or len(df_5m) < 20:
        return False, None, None, None, None

    for df in [df_15m, df_5m]:
        df['ema5'] = calculate_ema(df['close'], 5)
        df['ema8'] = calculate_ema(df['close'], 8)
        df['ema13'] = calculate_ema(df['close'], 13)
        df['rsi'] = calculate_rsi(df['close'], 14)
        df['atr'] = calculate_atr(df, 14)

    closed_15m = get_last_closed_bar(df_15m, 900)
    closed_5m = get_last_closed_bar(df_5m, 300)
    price = get_live_price() or float(closed_5m['close'])
    ema8_15m = float(closed_15m['ema8'])
    ema13_15m = float(closed_15m['ema13'])
    ema8_5m = float(closed_5m['ema8'])
    ema13_5m = float(closed_5m['ema13'])
    rsi_15m = float(closed_15m['rsi']) if pd.notna(closed_15m['rsi']) else 50.0
    atr = float(closed_5m['atr']) if pd.notna(closed_5m['atr']) else 2.0

    ai = load_ai()
    tighten = ai.get("learned", {}).get("tighten", False)
    distance = max(1.2, atr * 0.35) if tighten else max(1.5, atr * 0.5)

    near_ema = (
        abs(price - ema8_15m) < distance
        or abs(price - ema13_15m) < distance
        or abs(price - ema8_5m) < distance
        or abs(price - ema13_5m) < distance
    )

    # Confirmation strictly on the 5-minute timeframe
    confirmed_5m, pattern_5m = check_candle_confirmation(df_5m, trend, 300)

    if trend == "BUY" and near_ema and rsi_15m > 50 and confirmed_5m:
        return True, ema13_15m, price, f"Pullback + 5M {pattern_5m} + RSI OK", atr
    elif trend == "SELL" and near_ema and rsi_15m < 50 and confirmed_5m:
        return True, ema13_15m, price, f"Pullback + 5M {pattern_5m} + RSI OK", atr

    return False, ema13_15m, price, "No pullback/5M confirmation yet", atr


def record_signal(trend, price, rsi=None, atr=None, ema_spread=None):
    ai = load_ai()
    now_utc = datetime.now(timezone.utc)
    ai["signals"].append({
        "trend": trend,
        "price": price,
        "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "hour_utc": now_utc.hour,
        "rsi": round(float(rsi), 2) if rsi is not None else None,
        "atr": round(float(atr), 2) if atr is not None else None,
        "ema_spread": round(float(ema_spread), 2) if ema_spread is not None else None,
        "result": "PENDING"
    })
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

    hour_stats = {}
    for s in signals:
        h = s.get("hour_utc")
        res = s.get("result")
        if h is not None and res in ["WIN", "LOSS"]:
            if h not in hour_stats:
                hour_stats[h] = {"wins": 0, "total": 0}
            hour_stats[h]["total"] += 1
            if res == "WIN":
                hour_stats[h]["wins"] += 1

    bad_hours = [
        h for h, stats in hour_stats.items()
        if stats["total"] >= 3 and (stats["wins"] / stats["total"]) < 0.30
    ]

    ai["learned"] = {
        "buy_winrate": buy_wr,
        "sell_winrate": sell_wr,
        "streak_loss": streak,
        "tighten": tighten,
        "bad_hours": bad_hours
    }
    save_ai(ai)
    return ai["learned"]


def check_trading():
    while True:
        try:
            settings = load_settings()
            if not settings.get("running", True):
                print("Bot stopped, skipping", flush=True)
                time.sleep(300)
                continue
            if not is_trading_session():
                print("Outside London/NY session, skipping", flush=True)
                time.sleep(300)
                continue

            ai = load_ai()
            bad_hours = ai.get("learned", {}).get("bad_hours", [])
            current_hour_utc = datetime.now(timezone.utc).hour
            if current_hour_utc in bad_hours:
                print(f"Skipping low-winrate UTC hour {current_hour_utc}", flush=True)
                time.sleep(300)
                continue

            trend, price, rsi, atr, ema_spread = check_1h_trend()
            if price is None:
                print("Price None, skipping", flush=True)
                time.sleep(300)
                continue

            signal_only = settings.get("signal_only", False)
            rsi_str = f"{rsi:.1f}" if rsi is not None else "N/A"
            atr_str = f"{atr:.2f}" if atr is not None else "N/A"

            if trend in ["BUY", "SELL"]:
                entry, sl_price, price2, reason, atr2 = check_pullback(trend)
                if entry and price2 is not None:
                    record_signal(trend, price2, rsi=rsi, atr=atr2 if atr2 else atr, ema_spread=ema_spread)
                    atr_val = atr2 if atr2 else (atr if atr else 2.0)
                    sl_dist = atr_val * 1.5
                                   tp_dist = sl_dist * 2.5
                    tp_dist = sl_dist * 2.5
                    sl_pips = sl_dist * 10
                    tp_pips = tp_dist * 10
                    if trend == "BUY":
                        sl = price2 - sl_dist
                        tp = price2 + tp_dist
                        msg = (
                            f"BUY SIGNAL! XAUUSD CFD\n"
                            f"Price: {price2:.2f}\n"
                            f"SL: {sl:.2f} ({sl_pips:.1f} pips)\n"
                            f"TP: {tp:.2f} ({tp_pips:.1f} pips)\n"
                            f"Lot: 0.01 RR 1:2.5\n"
                            f"ATR: {atr_val:.2f} RSI: {rsi_str}\n"
                            f"1H Trend BUY + {reason}!\n\n"
                            f"After trade, send /win or /loss!"
                        )
                    else:
                        sl = price2 + sl_dist
                        tp = price2 - tp_dist
                        msg = (
                            f"SELL SIGNAL! XAUUSD CFD\n"
                            f"Price: {price2:.2f}\n"
                            f"SL: {sl:.2f} ({sl_pips:.1f} pips)\n"
                            f"TP: {tp:.2f} ({tp_pips:.1f} pips)\n"
                            f"Lot: 0.01 RR 1:2.5\n"
                            f"ATR: {atr_val:.2f} RSI: {rsi_str}\n"
                            f"1H Trend SELL + {reason}!\n\n"
                            f"After trade, send /win or /loss!"
                        )
                    send_msg(msg)
                elif not signal_only:
                    msg = (
                        f"Trend: {trend} - Price: {price:.2f} RSI: {rsi_str} ATR: {atr_str}\n"
                        f"1H Trend is {trend}, waiting for pullback + 5M candle confirmation..."
                    )
                    send_msg(msg)
            elif not signal_only:
                msg = f"Trend: WAIT - Price: {price:.2f} RSI: {rsi_str}\n1H Trend not clear, waiting..."
                send_msg(msg)
        except Exception as e:
            print(f"check_trading error: {e}", flush=True)
        time.sleep(300)


def register_webhook():
    webhook_url = os.environ.get("WEBHOOK_URL", "https://shadowbot-1-s9zo.onrender.com/webhook").strip()
    if not TOKEN or not webhook_url:
        print("Webhook skipped: missing TELEGRAM_TOKEN or WEBHOOK_URL", flush=True)
        return
    payload = {"url": webhook_url, "drop_pending_updates": False}
    if WEBHOOK_SECRET:
        payload["secret_token"] = WEBHOOK_SECRET
    try:
        r = requests.post(URL + "setWebhook", json=payload, timeout=10)
        print("setWebhook response:", r.text, flush=True)
    except Exception as e:
        print("setWebhook error:", e, flush=True)


@app.route('/')
def home():
    return "Bot is alive! Shadowbot XAUUSD CFD trading bot running!"


@app.route('/webhook', methods=['POST'])
def webhook():
    global CHAT_ID

    if WEBHOOK_SECRET:
        header_secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not header_secret or not hmac.compare_digest(header_secret, WEBHOOK_SECRET):
            return "forbidden", 403

    data = request.get_json(silent=True) or {}
    if 'message' in data:
        msg_obj = data['message']
        sender_chat_id = int(msg_obj['chat']['id'])
        sender_user_id = int(msg_obj.get('from', {}).get('id', sender_chat_id))

        if not is_authorized_sender(sender_chat_id, sender_user_id):
            return "ok", 200

        if sender_chat_id != CHAT_ID:
            CHAT_ID = sender_chat_id
            save_chat_id(CHAT_ID)

        text = (msg_obj.get('text') or '').strip()
        tracker = load_tracker()

        if text == '/start':
            reply = (
                "Hello! I am Shadowbot XAUUSD CFD! I check your strategy every 5 minutes: "
                "1H EMA 5/8/13 + MACD + RSI, then 15M/5M pullback + 5M candle confirmation + ATR SL/TP + London/NY session!\n\n"
                "Commands:\n"
                "/status - Price & Trend\n"
                "/debugprice - Check price feed status\n"
                "/winrate - Win rate tracker\n"
                "/win - Record win (+2.5R)\n"
                "/loss - Record loss (-1R)\n"
                "/learn - AI learning\n"
                "/history - Last signals\n"
                "/stop - Stop checking\n"
                "/startcheck - Start checking again\n"
                "/signalonly - Only send BUY/SELL\n"
                "/all - Send everything\n"
                "/reset - Reset tracker"
            )
        elif text == '/status':
            trend, price, rsi, atr, _ = check_1h_trend()
            session = "London/NY Open" if is_trading_session() else "Outside Session"
            if price is not None:
                rsi_str = f"{rsi:.1f}" if rsi is not None else "N/A"
                atr_str = f"{atr:.2f}" if atr is not None else "N/A"
                reply = (
                    f"XAUUSD CFD Price now: {price:.2f} - 1H Trend: {trend} RSI: {rsi_str} ATR: {atr_str}\n"
                    f"Session: {session}\n"
                    f"Waiting for pullback + 5M candle confirmation..."
                )
            else:
                reply = "Price is not available at the moment, but the bot is working! Please try again in 1 minute!"
        elif text == '/debugprice':
            td_set = bool(get_twelvedata_key())
            p = get_live_price()
            reply = f"TWELVEDATA_KEY set: {td_set}\nLive price result: {p}"
        elif text == '/win':
            tracker["wins"] += 1
            tracker["total_pnl_r"] += 2.5
            tracker["trades"].append("WIN")
            save_tracker(tracker)
            learned = update_ai_learning("WIN")
            total = tracker["wins"] + tracker["losses"]
            win_rate = (tracker["wins"] / total * 100) if total > 0 else 0
            reply = (
                f"WIN recorded! Wins: {tracker['wins']} Losses: {tracker['losses']} "
                f"Win Rate: {win_rate:.1f}% Total: {tracker['total_pnl_r']:.1f}R\n"
                f"AI Learn: BUY {learned['buy_winrate']:.1f}% SELL {learned['sell_winrate']:.1f}%"
            )
        elif text == '/loss':
            tracker["losses"] += 1
            tracker["total_pnl_r"] -= 1
            tracker["trades"].append("LOSS")
            save_tracker(tracker)
            learned = update_ai_learning("LOSS")
            total = tracker["wins"] + tracker["losses"]
            win_rate = (tracker["wins"] / total * 100) if total > 0 else 0
            tighten_msg = "\nAI has tightened the filter due to 3 losses in a row!" if learned.get("tighten") else ""
            reply = (
                f"LOSS recorded! Wins: {tracker['wins']} Losses: {tracker['losses']} "
                f"Win Rate: {win_rate:.1f}% Total: {tracker['total_pnl_r']:.1f}R\n"
                f"AI Learn: BUY {learned['buy_winrate']:.1f}% SELL {learned['sell_winrate']:.1f}%{tighten_msg}"
            )
        elif text == '/winrate':
            total = tracker["wins"] + tracker["losses"]
            if total == 0:
                reply = "No trades yet! Wait for a signal, then send /win or /loss after the trade!"
            else:
                win_rate = tracker["wins"] / total * 100
                status = "profitable!" if win_rate > 28.6 else "need more wins!"
                reply = (
                    f"Win Rate Tracker\n"
                    f"Wins: {tracker['wins']}\n"
                    f"Losses: {tracker['losses']}\n"
                    f"Total Trades: {total}\n"
                    f"Win Rate: {win_rate:.1f}%\n"
                    f"Total PnL: {tracker['total_pnl_r']:.1f}R\n\n"
                    f"Breakeven need 28.6% - You are {status}"
                )
        elif text == '/learn':
            ai = load_ai()
            learned = ai.get("learned", {})
            signals = ai.get("signals", [])
            total_signals = len(signals)
            pending = len([s for s in signals if s["result"] == "PENDING"])
            buy_wr = learned.get('buy_winrate', 0)
            sell_wr = learned.get('sell_winrate', 0)
            streak = learned.get('streak_loss', 0)
            tighten = learned.get('tighten', False)
            bad_hours = learned.get('bad_hours', [])
            tighten_text = "YES - Strict mode" if tighten else "NO - Normal mode"
            bad_hours_text = ", ".join([f"{h:02d}:00 UTC" for h in bad_hours]) if bad_hours else "None yet"
            reply = (
                f"AI Learning Report\n\n"
                f"Total Signals: {total_signals}\n"
                f"Pending: {pending}\n"
                f"BUY Win Rate: {buy_wr:.1f}%\n"
                f"SELL Win Rate: {sell_wr:.1f}%\n"
                f"Loss Streak: {streak}\n"
                f"Tighten Filter: {tighten_text}\n"
                f"Avoided Hours: {bad_hours_text}\n\n"
                f"AI is learning from your wins and losses!"
            )
        elif text == '/history':
            ai = load_ai()
            signals = ai.get("signals", [])[-10:]
            if not signals:
                reply = "No signals yet! Wait for the bot to send a signal!"
            else:
                lines = "\n".join([f"{s['time']} - {s['trend']} @ {s['price']:.2f} - {s['result']}" for s in signals])
                reply = f"Last 10 Signals:\n{lines}"
        elif text == '/stop':
            s = load_settings()
            s["running"] = False
            save_settings(s)
            reply = "Bot has STOPPED checking! Send /startcheck to start again!"
        elif text == '/startcheck':
            s = load_settings()
            s["running"] = True
            save_settings(s)
            reply = "Bot has STARTED checking again! It will check every 5 minutes!"
        elif text == '/signalonly':
            s = load_settings()
            s["signal_only"] = True
            save_settings(s)
            reply = "Signal Only Mode ON! Bot will only send BUY/SELL, it will not send WAIT price again!"
        elif text == '/all':
            s = load_settings()
            s["signal_only"] = False
            save_settings(s)
            reply = "All Mode ON! Bot will send everything again - WAIT + BUY/SELL!"
        elif text == '/reset':
            save_tracker({"wins": 0, "losses": 0, "total_pnl_r": 0.0, "trades": []})
            save_ai({
                "signals": [],
                "learned": {
                    "buy_winrate": 0,
                    "sell_winrate": 0,
                    "streak_loss": 0,
                    "tighten": False,
                    "bad_hours": []
                }
            })
            reply = "Tracker + AI have been reset! Start fresh!"
        else:
            reply = f"You said: {text}"

        send_msg(reply, chat_id=sender_chat_id)

    return "ok", 200


if __name__ == '__main__':
    threading.Thread(target=register_webhook, daemon=True).start()
    threading.Thread(target=check_trading, daemon=True).start()
    port = int(os.environ.get("PORT", 10000))
    app.run(host='0.0.0.0', port=port)
