from dotenv import load_dotenv
import requests
import json
import os
import threading
import time
from telegram.ext import Updater, CommandHandler

# ====== CONFIGURATION ======
load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")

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
    """Fetch the latest SGD/USD exchange rate"""
    dataset_id = "d_046ff8d521a218d9178178cfbfc45c2c"
    url = f"https://data.gov.sg/api/action/datastore_search?resource_id={dataset_id}&limit=1&sort=date desc"
    
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        data = response.json()
        
        if data.get('success'):
            latest_record = data['result']['records'][0]
            rate = latest_record['exchange_rate_usd']
            date = latest_record['date']
            print(f"✅ MAS Rate: 1 USD = {rate} SGD (as of {date})")
            return 1 / rate if rate else None
        else:
            print(f"❌ API returned an error: {data}")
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
            return f"""📊 <b>Current SGD/USD</b>: {rate:.4f}
🎯 <b>Your target</b>: {target:.4f}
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
    
    return None

# ====== TELEGRAM COMMAND HANDLERS ======
def help_command(update, context):
    config = load_config()
    response = process_command("/help", config)
    update.message.reply_text(response, parse_mode='HTML')

def set_command(update, context):
    if context.args:
        command = f"/set {context.args[0]}"
    else:
        command = "/set"
    config = load_config()
    response = process_command(command, config)
    update.message.reply_text(response, parse_mode='HTML')

def rate_command(update, context):
    config = load_config()
    response = process_command("/rate", config)
    update.message.reply_text(response, parse_mode='HTML')

def status_command(update, context):
    config = load_config()
    response = process_command("/status", config)
    update.message.reply_text(response, parse_mode='HTML')

def pause_command(update, context):
    config = load_config()
    response = process_command("/pause", config)
    update.message.reply_text(response, parse_mode='HTML')

def resume_command(update, context):
    config = load_config()
    response = process_command("/resume", config)
    update.message.reply_text(response, parse_mode='HTML')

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
                    print(f"Current rate: {rate:.4f} (target: {config['target_rate']:.4f})")
                    
                    if rate < config["target_rate"]:
                        current_time = time.time()
                        if current_time - config["last_alert_time"] > alert_cooldown:
                            message = f"""🚨 <b>OPTIMAL RATE ALERT!</b> 🚨

🇸🇬 1 SGD = 🇺🇸 {rate:.4f} USD
🎯 Your target: {config['target_rate']:.4f} USD
📉 <b>This is a good time to convert!</b>

Send /rate to check again"""
                            send_telegram_message(message)
                            config["last_alert_time"] = current_time
                            save_config(config)
                            print("🔔 ALERT SENT!")
        
        except Exception as e:
            print(f"Error in rate checker: {e}")
        
        time.sleep(CHECK_INTERVAL)

# ====== MAIN ======
if __name__ == "__main__":
    print("🚀 Bot Starting...")
    
    # Start rate checker in background
    thread = threading.Thread(target=check_rate_continuously, daemon=True)
    thread.start()
    
    # Send startup message
    send_telegram_message("✅ Bot is starting up! Send /help for commands.")
    
    # Set up the bot with command handlers
    updater = Updater(token=TELEGRAM_TOKEN, use_context=True)
    dispatcher = updater.dispatcher
    
    dispatcher.add_handler(CommandHandler("help", help_command))
    dispatcher.add_handler(CommandHandler("start", help_command))
    dispatcher.add_handler(CommandHandler("set", set_command))
    dispatcher.add_handler(CommandHandler("rate", rate_command))
    dispatcher.add_handler(CommandHandler("status", status_command))
    dispatcher.add_handler(CommandHandler("pause", pause_command))
    dispatcher.add_handler(CommandHandler("resume", resume_command))
    
    # Start polling (this blocks - it keeps the bot running)
    print("🤖 Starting polling...")
    updater.start_polling()
    updater.idle()  # This blocks until you stop the bot