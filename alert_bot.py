from flask import Flask, request, jsonify
from dotenv import load_dotenv
import requests
import json
import os
import threading
import time
from datetime import datetime

app = Flask(__name__)

# ====== CONFIGURATION ======
load_dotenv()  # Reads from .env file

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")

# Validate they're set
if not TELEGRAM_TOKEN or not CHAT_ID:
    raise ValueError("Missing TELEGRAM_TOKEN or CHAT_ID in .env file!")

CHECK_INTERVAL = 300  # 5 minutes
CONFIG_FILE = "bot_config.json"
# ===========================

# Default config
DEFAULT_CONFIG = {
    "target_rate": 1.35,
    "alert_enabled": True,
    "last_alert_time": 0
}

def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'r') as f:
            return json.load(f)
    else:
        save_config(DEFAULT_CONFIG)
        return DEFAULT_CONFIG.copy()

def save_config(config):
    with open(CONFIG_FILE, 'w') as f:
        json.dump(config, f, indent=2)

def send_telegram_message(message):
    """Send message via Telegram"""
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": message,
        "parse_mode": "HTML"
    }
    try:
        response = requests.post(url, json=payload, timeout=10)
        return response.status_code == 200
    except Exception as e:
        print(f"Error sending message: {e}")
        return False

def get_sgd_usd_rate():
    """Fetch the latest SGD/USD exchange rate from the official MAS data API."""
    dataset_id = "d_046ff8d521a218d9178178cfbfc45c2c"
    url = f"https://data.gov.sg/api/action/datastore_search?resource_id={dataset_id}&limit=1&sort=date desc"
    
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()  # Raise an error for bad status codes
        data = response.json()
        
        if data.get('success'):
            # The latest record is the first item in the 'records' list
            latest_record = data['result']['records'][0]
            rate = latest_record['exchange_rate_usd']
            date = latest_record['date']
            print(f"✅ MAS Rate: 1 USD = {rate} SGD (as of {date})")
            # Note: The API returns rate as SGD per 1 USD.
            # For your bot, you might want USD per 1 SGD.
            return 1 / rate if rate else None
        else:
            print(f"❌ API returned an error: {data}")
            return None
            
    except requests.exceptions.Timeout:
        print("❌ Request timed out")
        return None
    except requests.exceptions.ConnectionError:
        print("❌ Connection error")
        return None
    except Exception as e:
        print(f"❌ An error occurred: {e}")
        return None

def process_command(text, config):
    """Process Telegram commands"""
    text = text.strip().lower()
    
    if text.startswith("/set"):
        parts = text.split()
        if len(parts) == 2:
            try:
                new_rate = float(parts[1])
                if 0.5 < new_rate < 2.0:
                    config["target_rate"] = new_rate
                    save_config(config)
                    return f"✅ Target rate updated to <b>{new_rate}</b> SGD/USD"
                else:
                    return "❌ Please enter a rate between 0.5 and 2.0"
            except ValueError:
                return "❌ Invalid format. Use: <code>/set 1.33</code>"
        return "❌ Use: <code>/set 1.33</code>"
    
    elif text == "/rate":
        rate = get_sgd_usd_rate()
        if rate:
            target = config["target_rate"]
            diff = rate - target
            status = "🔴 <b>OPTIMAL!</b>" if rate < target else "🟢 Normal"
            return f"""📊 <b>Current SGD/USD</b>: {rate}
🎯 <b>Your target</b>: {target}
📉 <b>Difference</b>: {diff:+.4f}
Status: {status}"""
        return "❌ Could not fetch rate"
    
    elif text == "/status":
        status = "🟢 ACTIVE" if config["alert_enabled"] else "🔴 PAUSED"
        return f"""🤖 <b>Bot Status</b>
{status}
🎯 Target: {config['target_rate']}
⏰ Checking every {CHECK_INTERVAL}s"""
    
    elif text == "/pause":
        if config["alert_enabled"]:
            config["alert_enabled"] = False
            save_config(config)
            return "⏸️ Alerts <b>paused</b>. Send /resume to start again."
        return "⏸️ Already paused"
    
    elif text == "/resume":
        if not config["alert_enabled"]:
            config["alert_enabled"] = True
            config["last_alert_time"] = 0
            save_config(config)
            return "▶️ Alerts <b>resumed</b>!"
        return "▶️ Already active"
    
    elif text in ["/help", "/start"]:
        return """🤖 <b>Available Commands:</b>

<code>/set 1.33</code> - Set target rate
<code>/rate</code> - Check current rate
<code>/status</code> - Check bot status
<code>/pause</code> - Pause alerts
<code>/resume</code> - Resume alerts
<code>/help</code> - Show this menu

<b>Example:</b> /set 1.35"""
    
    return None  # Not a command

@app.route('/webhook', methods=['POST', 'GET'])
def webhook():
    """Receive updates from Telegram"""
    
    # Handle GET request (for testing)
    if request.method == 'GET':
        return "Webhook is running! ✅", 200
    
    # Handle POST request (from Telegram)
    try:
        # Get the JSON data
        update = request.get_json()
        
        # Log the update (helps debugging)
        print(f"Received update: {update}")
        
        if not update:
            print("No JSON data received")
            return "No data", 400
        
        # Process the message
        if "message" in update and "text" in update["message"]:
            chat_id = str(update["message"]["chat"]["id"])
            
            # Only respond to your chat ID
            if chat_id != CHAT_ID:
                print(f"Ignoring message from {chat_id}")
                return "Unauthorized", 403
            
            # Process command
            text = update["message"]["text"]
            config = load_config()
            response = process_command(text, config)
            
            if response:
                send_telegram_message(response)
                print(f"✅ Command processed: {text}")
        
        # Always return 200 OK to Telegram
        return "OK", 200
        
    except Exception as e:
        print(f"❌ Webhook error: {e}")
        # Always return 200 to Telegram, even on error
        return "OK", 200

def check_rate_continuously():
    """Background thread to check exchange rate"""
    print("🔄 Rate checker thread started")
    alert_cooldown = 3600  # 1 hour between alerts
    
    while True:
        try:
            config = load_config()
            
            if config["alert_enabled"]:
                rate = get_sgd_usd_rate()
                
                if rate is not None:
                    print(f"Current rate: {rate} (target: {config['target_rate']})")
                    
                    if rate < config["target_rate"]:
                        current_time = time.time()
                        if current_time - config["last_alert_time"] > alert_cooldown:
                            message = f"""🚨 <b>OPTIMAL RATE ALERT!</b> 🚨

🇸🇬 1 SGD = 🇺🇸 {rate} USD
🎯 Your target: {config['target_rate']} USD
📉 <b>This is a good time to convert!</b>

Send /rate to check again"""
                            send_telegram_message(message)
                            config["last_alert_time"] = current_time
                            save_config(config)
                            print("🔔 ALERT SENT!")
        
        except Exception as e:
            print(f"Error in rate checker: {e}")
        
        time.sleep(CHECK_INTERVAL)

if __name__ == "__main__":
    print("🚀 Webhook Bot Starting...")
    
    # Start rate checker in background
    thread = threading.Thread(target=check_rate_continuously, daemon=True)
    thread.start()
    
    # Send startup message
    send_telegram_message("✅ Bot is running with webhooks! Send /help for commands.")
    
    # Start Flask server
    app.run(host="0.0.0.0", port=5001, debug=False)