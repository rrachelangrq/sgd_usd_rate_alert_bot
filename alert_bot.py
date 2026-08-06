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
    "target_rate": 0.78,
    "alert_enabled": True,
    "last_alert_time": 0,
    "alert_condition": "below"  # "below" or "above"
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
    try:
        url = "https://api.frankfurter.app/latest?from=SGD&to=USD"
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        data = response.json()
        
        if 'rates' in data and 'USD' in data['rates']:
            rate = data['rates']['USD']
            print(f"✅ 1 SGD = {rate} USD")
            return rate
    except Exception as e:
        print(f"Frankfurter API error: {e}")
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
                return "❌ Invalid format. Use: <code>/set 0.78</code>"
        return "❌ Use: <code>/set 0.78</code>"
    
    elif text == "/alertabove":
        config["alert_condition"] = "above"
        save_config(config)
        return f"✅ Alerts will trigger when rate is <b>ABOVE</b> {config['target_rate']} (for USD→SGD conversions)"
    
    elif text == "/alertbelow":
        config["alert_condition"] = "below"
        save_config(config)
        return f"✅ Alerts will trigger when rate is <b>BELOW</b> {config['target_rate']} (for SGD→USD conversions)"
    
    elif text == "/alertstatus":
        condition = config["alert_condition"]
        condition_emoji = "📈" if condition == "above" else "📉"
        condition_text = "ABOVE" if condition == "above" else "BELOW"
        return f"""{condition_emoji} <b>Alert Mode</b>: {condition_text} {config['target_rate']}

<b>Use Cases:</b>
• <b>ABOVE</b> → Alert when rate is HIGH (for USD→SGD conversions)
• <b>BELOW</b> → Alert when rate is LOW (for SGD→USD conversions)"""
    
    elif text == "/rate":
        rate = get_sgd_usd_rate()
        if rate:
            target = config["target_rate"]
            diff = rate - target
            condition = config["alert_condition"]
            
            # Determine status based on alert condition
            if condition == "below":
                status = "🔴 <b>OPTIMAL!</b>" if rate < target else "🟢 Normal"
            else:  # above
                status = "🔴 <b>OPTIMAL!</b>" if rate > target else "🟢 Normal"
            
            # Show which condition is active
            condition_text = "BELOW" if condition == "below" else "ABOVE"
            
            return f"""📊 <b>Current SGD/USD</b>: {rate:.4f}
🎯 <b>Your target</b>: {target:.4f}
📉 <b>Difference</b>: {diff:+.4f}
🔔 <b>Alert when</b>: {condition_text} target
Status: {status}"""
        return "❌ Could not fetch rate"
    
    elif text == "/status":
        status = "🟢 ACTIVE" if config["alert_enabled"] else "🔴 PAUSED"
        condition = config["alert_condition"]
        condition_text = "ABOVE" if condition == "above" else "BELOW"
        return f"""🤖 <b>Bot Status</b>
{status}
🎯 Target: {config['target_rate']}
🔔 Alert when: {condition_text} target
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

<code>/set 0.78</code> - Set target rate
<code>/rate</code> - Check current rate
<code>/status</code> - Check bot status

<u><b>Alert Mode Commands:</b></u>
<code>/alertabove</code> - Alert when rate is ABOVE target (for USD→SGD)
<code>/alertbelow</code> - Alert when rate is BELOW target (for SGD→USD)
<code>/alertstatus</code> - Check current alert mode

<u><b>Control Commands:</b></u>
<code>/pause</code> - Pause alerts
<code>/resume</code> - Resume alerts
<code>/help</code> - Show this menu

<b>Examples:</b>
• /set 0.78 then /alertbelow → Alert when SGD/USD drops below 0.78 (convert SGD→USD)
• /set 0.78 then /alertabove → Alert when SGD/USD rises above 0.78 (convert USD→SGD)"""
    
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

def alertabove_command(update, context):
    config = load_config()
    response = process_command("/alertabove", config)
    update.message.reply_text(response, parse_mode='HTML')

def alertbelow_command(update, context):
    config = load_config()
    response = process_command("/alertbelow", config)
    update.message.reply_text(response, parse_mode='HTML')

def alertstatus_command(update, context):
    config = load_config()
    response = process_command("/alertstatus", config)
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
                    target = config["target_rate"]
                    condition = config["alert_condition"]
                    
                    print(f"Current rate: {rate:.4f} (target: {target:.4f}, condition: {condition})")
                    
                    # Check if alert should trigger based on condition
                    should_alert = False
                    if condition == "below" and rate < target:
                        should_alert = True
                        alert_reason = f"Rate is BELOW target ({rate:.4f} < {target:.4f})"
                    elif condition == "above" and rate > target:
                        should_alert = True
                        alert_reason = f"Rate is ABOVE target ({rate:.4f} > {target:.4f})"
                    
                    if should_alert:
                        current_time = time.time()
                        if current_time - config["last_alert_time"] > alert_cooldown:
                            # Determine which conversion is optimal
                            if condition == "below":
                                conversion_advice = "🇸🇬 SGD → 🇺🇸 USD (convert now!)"
                            else:
                                conversion_advice = "🇺🇸 USD → 🇸🇬 SGD (convert now!)"
                            
                            message = f"""🚨 <b>RATE ALERT!</b> 🚨

🇸🇬 1 SGD = 🇺🇸 {rate:.4f} USD
🎯 Target: {target:.4f} USD
📊 Condition: {condition.upper()}

💡 <b>{conversion_advice}</b>

Send /rate to check again"""
                            send_telegram_message(message)
                            config["last_alert_time"] = current_time
                            save_config(config)
                            print(f"🔔 ALERT SENT! {alert_reason}")
        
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
    dispatcher.add_handler(CommandHandler("alertabove", alertabove_command))
    dispatcher.add_handler(CommandHandler("alertbelow", alertbelow_command))
    dispatcher.add_handler(CommandHandler("alertstatus", alertstatus_command))
    
    # Start polling (this blocks - it keeps the bot running)
    print("🤖 Starting polling...")
    updater.start_polling()
    updater.idle()  # This blocks until you stop the bot