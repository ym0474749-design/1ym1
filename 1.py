import telebot
from telebot import types
import json
import os
import uuid
import re
import time
from datetime import datetime, timedelta

# --- الإعدادات الديناميكية ---
CONFIG_FILE = 'config.json'

def load_config():
    with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
        return json.load(f)

CONFIG = load_config()
API_TOKEN = CONFIG['API_TOKEN']
ADMIN_ID = CONFIG['ADMIN_ID']
CHANNEL_USERNAME = CONFIG['CHANNEL_USERNAME']
BOT_USERNAME = CONFIG['BOT_USERNAME']
DEV_NAME = CONFIG['DEV_NAME']
DEV_USERNAME = CONFIG['DEV_USERNAME']

bot = telebot.TeleBot(API_TOKEN)

# ملفات البيانات
DB_FILE = 'users_db.json'

def load_db():
    if os.path.exists(DB_FILE):
        with open(DB_FILE, 'r') as f:
            db = json.load(f)
            if "order_count" not in db or db["order_count"] < 10: db["order_count"] = 10
            if "gift_links" not in db: db["gift_links"] = {}
            if "pending_orders" not in db: db["pending_orders"] = {}
            if "bot_status" not in db: db["bot_status"] = "on"
            if "custom_services" not in db: db["custom_services"] = []
            return db
    return {
        "users": {}, 
        "prices": CONFIG['DEFAULT_PRICES'],
        "gift_links": {},
        "order_count": 10,
        "pending_orders": {},
        "bot_status": "on",
        "custom_services": [],
        "channels": [CONFIG.get('CHANNEL_USERNAME', 'ym_ym_1_1')]
    }

def save_db(db):
    with open(DB_FILE, 'w') as f:
        json.dump(db, f, indent=4)

def get_user(user_id, db):
    uid = str(user_id)
    if uid not in db["users"]:
        db["users"][uid] = {
            "points": 0, "status": "normal", "username": "unknown",
            "last_daily": 0, "referred_by": None
        }
    return db["users"][uid]

def check_subscription(user_id, db):
    channels = db.get("channels", [CHANNEL_USERNAME])
    for channel in channels:
        try:
            status = bot.get_chat_member(f"@{channel}", user_id).status
            if status not in ['member', 'administrator', 'creator']:
                return False
        except:
            # إذا فشل البوت في الوصول للقناة (مثلاً ليس أدمن)، نتخطاها مؤقتاً أو نعتبرها غير مشتركة
            return False
    return True

# --- لوحات المفاتيح ---
def main_markup(user_id, db):
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    points = get_user(user_id, db)["points"]
    markup.add(f"💰 نقاطك: {points}")
    markup.add("🚀 طلب رشق", "📊 الأسعار")
    markup.add("🎁 هدية يومية", "👥 رابط الإحالة")
    markup.add("💸 تحويل نقاط", "🎁 كود هدية")
    markup.add("👨‍💻 المطور")
    if user_id == ADMIN_ID:
        markup.add("⚙️ لوحة التحكم")
    return markup

def admin_markup(db):
    markup = types.InlineKeyboardMarkup(row_width=2)
    status_text = "🔴 إيقاف البوت" if db.get("bot_status") == "on" else "🟢 تشغيل البوت"
    markup.add(
        types.InlineKeyboardButton("➕ إضافة نقاط", callback_data="add_points"),
        types.InlineKeyboardButton("➖ خصم نقاط", callback_data="rem_points"),
        types.InlineKeyboardButton("🎁 إنشاء كود هدية", callback_data="create_gift"),
        types.InlineKeyboardButton("📢 إذاعة", callback_data="broadcast"),
        types.InlineKeyboardButton("👥 عدد المستخدمين", callback_data="stats"),
        types.InlineKeyboardButton("💰 نقاط للجميع", callback_data="add_all"),
        types.InlineKeyboardButton("🛠 إضافة خدمة", callback_data="add_service"),
        types.InlineKeyboardButton("💵 تعديل الأسعار", callback_data="edit_prices"),
        types.InlineKeyboardButton("📋 سجل الأكواد", callback_data="gift_logs"),
        types.InlineKeyboardButton("📢 القنوات", callback_data="manage_channels"),
        types.InlineKeyboardButton(status_text, callback_data="toggle_bot")
    )
    return markup

def amount_markup(service_key):
    markup = types.InlineKeyboardMarkup(row_width=3)
    amounts = [100, 200, 300, 400, 500, 1000, 2000, 5000]
    btns = [types.InlineKeyboardButton(str(a), callback_data=f"amt_{service_key}_{a}") for a in amounts]
    markup.add(*btns)
    markup.add(types.InlineKeyboardButton("🔢 كمية مخصصة", callback_data=f"amt_{service_key}_custom"))
    markup.add(types.InlineKeyboardButton("↩️ رجوع", callback_data="order_service_back"))
    return markup

def services_markup(db):
    markup = types.InlineKeyboardMarkup(row_width=1)
    markup.add(
        types.InlineKeyboardButton("👤 متابعين انستجرام", callback_data="order_f"),
        types.InlineKeyboardButton("❤️ لايكات انستجرام", callback_data="order_l")
    )
    for idx, srv in enumerate(db.get("custom_services", [])):
        markup.add(types.InlineKeyboardButton(f"✨ {srv['name']} ({srv['price']} نقطة)", callback_data=f"order_custom_{idx}"))
    markup.add(types.InlineKeyboardButton("↩️ رجوع", callback_data="back_to_main"))
    return markup

def order_control_markup(order_id):
    markup = types.InlineKeyboardMarkup()
    markup.add(
        types.InlineKeyboardButton("✅ موافقة", callback_data=f"approve_{order_id}"),
        types.InlineKeyboardButton("❌ رفض (برايفت)", callback_data=f"reject_{order_id}")
    )
    return markup

# --- المعالجات ---
@bot.message_handler(commands=['start'])
def start(message):
    user_id = message.from_user.id
    db = load_db()
    if db.get("bot_status") == "off" and user_id != ADMIN_ID:
        bot.send_message(user_id, "⚠️ البوت متوقف حالياً للصيانة.")
        return
    if not check_subscription(user_id, db):
        channels = db.get("channels", [CHANNEL_USERNAME])
        markup = types.InlineKeyboardMarkup()
        msg = "⚠️ يجب الاشتراك في القنوات التالية أولاً:\n\n"
        for ch in channels:
            markup.add(types.InlineKeyboardButton(f"اشترك في @{ch}", url=f"https://t.me/{ch}"))
            msg += f"- @{ch}\n"
        bot.send_message(user_id, msg, reply_markup=markup)
        return
    is_new = str(user_id) not in db["users"]
    user = get_user(user_id, db)
    user["username"] = message.from_user.username or "NoUsername"
    if is_new and " " in message.text:
        referrer_id = message.text.split(" ")[1]
        if referrer_id.isdigit() and referrer_id != str(user_id):
            if str(referrer_id) in db["users"]:
                db["users"][str(referrer_id)]["points"] += 50
                user["referred_by"] = referrer_id
                bot.send_message(referrer_id, f"🎉 دخل مستخدم جديد عبر رابطك! حصلت على 50 نقطة.")
    save_db(db)
    bot.send_message(user_id, f"👋 أهلاً بك في بوت الرشق المتطور\nبواسطة: {DEV_NAME}", reply_markup=main_markup(user_id, db))

@bot.message_handler(func=lambda m: m.text == "⚙️ لوحة التحكم" and m.from_user.id == ADMIN_ID)
def admin_panel(message):
    db = load_db()
    bot.send_message(message.chat.id, "🛠 لوحة تحكم الآدمن:", reply_markup=admin_markup(db))

@bot.message_handler(func=lambda m: m.text == "🚀 طلب رشق")
def order_service(message):
    db = load_db()
    if db.get("bot_status") == "off" and message.from_user.id != ADMIN_ID:
        bot.send_message(message.chat.id, "⚠️ البوت متوقف حالياً.")
        return
    bot.send_message(message.chat.id, "اختر الخدمة المطلوبة (أقل طلب 100):", reply_markup=services_markup(db))

@bot.message_handler(func=lambda m: m.text == "📊 الأسعار")
def show_prices(message):
    db = load_db()
    prices = db.get("prices", CONFIG['DEFAULT_PRICES'])
    text = f"📊 قائمة الأسعار الحالية:\n- المتابع الواحد: {prices.get('follower', 1)} نقطة\n- اللايك الواحد: {prices.get('like', 0.5)} نقطة\n"
    for srv in db.get("custom_services", []):
        text += f"- {srv['name']}: {srv['price']} نقطة للوحدة\n"
    text += "⚠️ أقل كمية للطلب: 100"
    bot.send_message(message.chat.id, text)

@bot.message_handler(func=lambda m: m.text == "🎁 هدية يومية")
def daily_gift(message):
    user_id = message.from_user.id
    db = load_db()
    user = get_user(user_id, db)
    now = time.time()
    last_daily = user.get("last_daily", 0)
    if now - last_daily >= 86400:
        user["points"] += 50
        user["last_daily"] = now
        save_db(db)
        bot.send_message(user_id, "🎁 حصلت على 50 نقطة هدية اليوم!")
    else:
        remaining = 86400 - (now - last_daily)
        hours = int(remaining // 3600)
        bot.send_message(user_id, f"❌ يمكنك الحصول عليها مجدداً بعد {hours} ساعة.")

@bot.message_handler(func=lambda m: m.text == "👥 رابط الإحالة")
def referral_link(message):
    user_id = message.from_user.id
    link = f"https://t.me/{BOT_USERNAME}?start={user_id}"
    bot.send_message(user_id, f"🔗 رابط الإحالة الخاص بك:\n`{link}`\n\nشارك الرابط واحصل على 50 نقطة عن كل شخص جديد!", parse_mode="Markdown")

@bot.message_handler(func=lambda m: m.text == "💸 تحويل نقاط")
def transfer_points_prompt(message):
    user_id = message.from_user.id
    db = load_db()
    db["users"][str(user_id)]["status"] = "waiting_transfer"
    save_db(db)
    bot.send_message(user_id, "💸 أرسل (ID المستخدم : عدد النقاط) للتحويل")

@bot.message_handler(func=lambda m: m.text == "🎁 كود هدية")
def use_gift_prompt(message):
    user_id = message.from_user.id
    db = load_db()
    db["users"][str(user_id)]["status"] = "waiting_gift_code"
    save_db(db)
    bot.send_message(user_id, "📩 أرسل كود الهدية الآن:")

@bot.message_handler(func=lambda m: m.text == "👨‍💻 المطور")
def show_dev(message):
    bot.send_message(message.chat.id, f"المطور: {DEV_NAME}\nالمعرف: {DEV_USERNAME}\nالقناة: @{CHANNEL_USERNAME}")

@bot.callback_query_handler(func=lambda call: True)
def handle_query(call):
    user_id = call.from_user.id
    db = load_db()

    if call.data.startswith("order_"):
        if call.data == "order_service_back":
            bot.edit_message_text("اختر الخدمة المطلوبة (أقل طلب 100):", call.message.chat.id, call.message.message_id, reply_markup=services_markup(db))
            return
        service = call.data.replace("order_", "")
        service_name = ""
        if service.startswith("custom_"):
            idx = int(service.replace("custom_", ""))
            service_name = db["custom_services"][idx]["name"]
        else:
            service_name = "متابعين" if service == "f" else "لايكات"
        
        bot.edit_message_text(f"🔢 اختر الكمية المطلوبة لـ {service_name}:", call.message.chat.id, call.message.message_id, reply_markup=amount_markup(service))

    elif call.data.startswith("amt_"):
        parts = call.data.split("_")
        service_key = parts[1]
        if parts[1] == "custom": # handle custom_idx
             service_key = f"custom_{parts[2]}"
             amount_val = parts[3]
        else:
             amount_val = parts[2]

        if amount_val == "custom":
            db["users"][str(user_id)]["status"] = f"waiting_amount_{service_key}"
            bot.edit_message_text("🔢 أرسل الكمية المخصصة التي تريدها (أقل شيء 100):", call.message.chat.id, call.message.message_id)
            save_db(db)
        else:
            # محاكاة إرسال رسالة بالكمية المختارة
            class FakeMsg:
                def __init__(self, text, chat_id, from_user):
                    self.text = text
                    self.chat = type('obj', (object,), {'id': chat_id})
                    self.from_user = from_user
            
            db["users"][str(user_id)]["status"] = f"waiting_amount_{service_key}"
            save_db(db)
            handle_all_messages(FakeMsg(amount_val, call.message.chat.id, call.from_user))

    elif call.data == "toggle_bot" and user_id == ADMIN_ID:
        new_status = "off" if db.get("bot_status") == "on" else "on"
        db["bot_status"] = new_status
        save_db(db)
        status_msg = "البـــوت متـوقـف الان ⛔" if new_status == "off" else "الـبـوت يـعـمـل الان ✅"
        bot.edit_message_text(status_msg, call.message.chat.id, call.message.message_id, reply_markup=admin_markup(db))
        try: bot.send_message(f"@{CHANNEL_USERNAME}", status_msg)
        except: pass

    elif call.data == "edit_prices" and user_id == ADMIN_ID:
        prices = db.get("prices", CONFIG['DEFAULT_PRICES'])
        msg = (
            f"💵 تعديل الأسعار:\n"
            f"السعر الحالي للمتابعين: {prices.get('follower', 1)}\n"
            f"السعر الحالي للايكات: {prices.get('like', 0.5)}\n\n"
            f"أرسل (الخدمة : السعر الجديد)\n"
            f"مثال: follower : 1.5\n"
            f"مثال: like : 0.75"
        )
        bot.send_message(user_id, msg)
        db["users"][str(user_id)]["status"] = "admin_editing_prices"
        save_db(db)

    elif call.data == "manage_channels" and user_id == ADMIN_ID:
        channels = db.get("channels", [CHANNEL_USERNAME])
        msg = "📢 إدارة قنوات الاشتراك الإجباري:\n\n"
        for i, ch in enumerate(channels):
            msg += f"{i+1}- @{ch}\n"
        msg += "\nأرسل المعرفات الجديدة مفصولة بفاصلة (بدون @)\nمثال: channel1, channel2, channel3"
        bot.send_message(user_id, msg)
        db["users"][str(user_id)]["status"] = "admin_managing_channels"
        save_db(db)

    elif call.data == "add_service" and user_id == ADMIN_ID:
        bot.send_message(user_id, "🛠 أرسل (اسم الخدمة : السعر لكل وحدة)\nمثال: متابعين تيك توك : 2")
        db["users"][str(user_id)]["status"] = "admin_adding_service"
        save_db(db)

    elif call.data == "add_all" and user_id == ADMIN_ID:
        bot.send_message(user_id, "💰 أرسل عدد النقاط للجميع:")
        db["users"][str(user_id)]["status"] = "admin_adding_all"
        save_db(db)

    elif call.data.startswith("approve_"):
        order_id = call.data.replace("approve_", "")
        if order_id in db.get("pending_orders", {}):
            order = db["pending_orders"][order_id]
            bot.edit_message_text(f"✅ تم الموافقة على الطلب رقم {order['num']}", call.message.chat.id, call.message.message_id)
            bot.send_message(order["user_id"], f"✅ تمت الموافقة على طلبك رقم ({order['num']}) وجاري التنفيذ.")
            del db["pending_orders"][order_id]
            save_db(db)
        else: bot.answer_callback_query(call.id, "❌ الطلب غير موجود.")

    elif call.data.startswith("reject_"):
        order_id = call.data.replace("reject_", "")
        if order_id in db.get("pending_orders", {}):
            order = db["pending_orders"][order_id]
            db["users"][str(order["user_id"])]["points"] += order["price"]
            bot.edit_message_text(f"❌ تم رفض الطلب رقم {order['num']} واسترجاع النقاط.", call.message.chat.id, call.message.message_id)
            bot.send_message(order["user_id"], "❌ هذا الحساب برايفت وتم استرجاع نقاطك.")
            del db["pending_orders"][order_id]
            save_db(db)
        else: bot.answer_callback_query(call.id, "❌ الطلب غير موجود.")

    elif call.data == "stats" and user_id == ADMIN_ID:
        count = len(db["users"])
        bot.answer_callback_query(call.id, f"👥 عدد المستخدمين: {count}", show_alert=True)

    elif call.data == "gift_logs" and user_id == ADMIN_ID:
        gifts = db.get("gift_links", {})
        if not gifts:
            bot.send_message(user_id, "❌ لا توجد أكواد هدايا نشطة حالياً.")
            return
        
        msg = "📋 سجل استخدام الأكواد النشطة:\n\n"
        for code, data in gifts.items():
            users_list = data.get("users_used_info", [])
            users_text = "\n".join(users_list) if users_list else "لا يوجد مستخدمين بعد"
            msg += f"🎫 الكود: `{code}`\n💰 النقاط: {data['points']}\n👥 المتبقي: {data['uses']}\n👤 المستخدمين:\n{users_text}\n"
            msg += "-------------------\n"
        
        bot.send_message(user_id, msg, parse_mode="Markdown")

    elif call.data == "add_points" and user_id == ADMIN_ID:
        bot.send_message(user_id, "أرسل (ID المستخدم : عدد النقاط)")
        db["users"][str(user_id)]["status"] = "admin_adding"
        save_db(db)

    elif call.data == "rem_points" and user_id == ADMIN_ID:
        bot.send_message(user_id, "أرسل (ID المستخدم : عدد النقاط للخصم)")
        db["users"][str(user_id)]["status"] = "admin_removing"
        save_db(db)

    elif call.data == "create_gift" and user_id == ADMIN_ID:
        bot.send_message(user_id, "أرسل (عدد النقاط : عدد الأشخاص)")
        db["users"][str(user_id)]["status"] = "admin_creating_gift"
        save_db(db)

    elif call.data == "broadcast" and user_id == ADMIN_ID:
        bot.send_message(user_id, "أرسل الرسالة التي تريد إذاعتها للكل وللقناة:")
        db["users"][str(user_id)]["status"] = "admin_broadcast"
        save_db(db)
    
    elif call.data == "back_to_main":
        bot.edit_message_text("تم الرجوع للقائمة الرئيسية", call.message.chat.id, call.message.message_id)
        bot.send_message(user_id, "القائمة الرئيسية:", reply_markup=main_markup(user_id, db))

@bot.message_handler(func=lambda m: True)
def handle_all_messages(message):
    user_id = message.from_user.id
    db = load_db()
    user = get_user(user_id, db)
    status = user.get("status", "normal")

    if message.reply_to_message and user_id == ADMIN_ID:
        try:
            original_text = message.reply_to_message.text
            match = re.search(r"ID: (\d+)", original_text)
            if match:
                target_user_id = match.group(1)
                bot.send_message(target_user_id, f"📩 رسالة من الإدارة:\n\n{message.text}")
                bot.reply_to(message, "✅ تم إرسال ردك للمستخدم.")
                return
        except: pass

    if status.startswith("waiting_amount_"):
        service_info = status.replace("waiting_amount_", "")
        try:
            amount = int(message.text)
            if amount < 100:
                bot.send_message(user_id, "❌ أقل كمية للطلب هي 100.")
                return
            if service_info.startswith("custom_"):
                idx = int(service_info.replace("custom_", ""))
                srv = db["custom_services"][idx]
                price_per_unit = srv["price"]
                service_name = srv["name"]
                service_key = f"custom_{idx}"
	            else:
	                prices = db.get("prices", CONFIG['DEFAULT_PRICES'])
	                price_per_unit = prices.get("follower", 1) if service_info == "f" else prices.get("like", 0.5)
	                service_name = "متابعين انستجرام" if service_info == "f" else "لايكات انستجرام"
	                service_key = service_info
            total_price = amount * price_per_unit
            if user["points"] >= total_price:
                prompt = "👤 أرسل الآن (يوزر الحساب):" if "f" in service_key else "🔗 أرسل الآن (رابط الهدف ويوزر الحساب):"
                bot.send_message(user_id, f"💰 التكلفة: {total_price} نقطة.\n{prompt}")
                db["users"][str(user_id)]["status"] = f"waiting_target_{service_key}_{amount}_{total_price}"
                save_db(db)
            else:
                bot.send_message(user_id, f"❌ نقاطك غير كافية!")
                db["users"][str(user_id)]["status"] = "normal"
                save_db(db)
        except: bot.send_message(user_id, "❌ يرجى إدخال عدد صحيح.")

    elif status.startswith("waiting_target_"):
        parts = status.split("_")
        service, amount, price = parts[2], int(parts[3]), float(parts[4])
        target = message.text
        db["order_count"] += 1
        order_num = db["order_count"]
        order_id = str(uuid.uuid4())[:8]
        db["pending_orders"][order_id] = {"num": order_num, "user_id": user_id, "service": service, "amount": amount, "price": price, "target": target}
        db["users"][str(user_id)]["points"] -= price
        db["users"][str(user_id)]["status"] = "normal"
        save_db(db)
        service_display = "متابعين انستجرام" if service == "f" else "لايكات انستجرام"
        if service.startswith("custom"):
            idx = int(service.replace("custom", ""))
            service_display = db["custom_services"][idx]["name"]
        channels = db.get("channels", [CHANNEL_USERNAME])
        channel_msg = f"يـــتـــ𓆩𝒀𝑴𓆪ــم الان العـمـل عــلـي طـلـب رقــم ({order_num})✨🚀\nالخـدمـه✨ »» {service_display}\nالــبــوت ✨»» @{BOT_USERNAME}\n𓆩𝒀𝑴𓆪"
        for ch in channels:
            try: bot.send_message(f"@{ch}", channel_msg)
            except: pass
        # جعل اليوزر والهدف قابلين للنسخ
        admin_msg = (
            f"🚀 طلب رشق جديد!\n"
            f"رقم الطلب: {order_num}\n"
            f"👤 المستخدم: @{message.from_user.username} (ID: `{user_id}`)\n"
            f"🛠 الخدمة: {service_display}\n"
            f"🔢 الكمية: {amount}\n"
            f"🎯 الهدف: `{target}`\n"
            f"💰 السعر: {price}"
        )
        bot.send_message(ADMIN_ID, admin_msg, reply_markup=order_control_markup(order_id), parse_mode="Markdown")
        bot.send_message(user_id, f"✅ تم استلام طلبك رقم ({order_num}) وخصم {price} نقطة. بانتظار مراجعة الآدمن.", reply_markup=main_markup(user_id, db))

    elif status == "admin_editing_prices" and user_id == ADMIN_ID:
        try:
            service_key, new_price = message.text.split(":")
            service_key = service_key.strip().lower()
            new_price = float(new_price.strip())
            
            if service_key in ["follower", "like"]:
                db["prices"][service_key] = new_price
                save_db(db)
                bot.send_message(user_id, f"✅ تم تعديل سعر {service_key} إلى {new_price} نقطة.")
            else:
                bot.send_message(user_id, "❌ الخدمة غير معروفة. يجب أن تكون 'follower' أو 'like'.")
        except:
            bot.send_message(user_id, "❌ خطأ في الصيغة. يجب أن تكون (الخدمة : السعر الجديد).")
        db["users"][str(user_id)]["status"] = "normal"
        save_db(db)

    elif status == "admin_managing_channels" and user_id == ADMIN_ID:
        new_channels = [c.strip().replace("@", "") for c in message.text.split(",")]
        db["channels"] = new_channels
        save_db(db)
        bot.send_message(user_id, f"✅ تم تحديث القنوات بنجاح!\nالقنوات الحالية: " + ", ".join([f"@{c}" for c in new_channels]))
        db["users"][str(user_id)]["status"] = "normal"
        save_db(db)

    elif status == "admin_adding_service" and user_id == ADMIN_ID:
        try:
            name, price = message.text.split(":")
            db["custom_services"].append({"name": name.strip(), "price": float(price.strip())})
            save_db(db)
            bot.send_message(user_id, f"✅ تم إضافة الخدمة: {name}")
        except: bot.send_message(user_id, "❌ خطأ.")
        db["users"][str(user_id)]["status"] = "normal"
        save_db(db)

    elif status == "admin_broadcast" and user_id == ADMIN_ID:
        count = 0
        channels = db.get("channels", [CHANNEL_USERNAME])
        for uid in db["users"]:
            try:
                bot.send_message(int(uid), message.text)
                count += 1
            except: pass
        for ch in channels:
            try: bot.send_message(f"@{ch}", message.text)
            except: pass
        bot.send_message(user_id, f"✅ تم الإرسال إلى {count} مستخدم وإلى القنوات.")
        db["users"][str(user_id)]["status"] = "normal"
        save_db(db)

    elif status == "admin_adding_all" and user_id == ADMIN_ID:
        try:
            pts = int(message.text)
            for uid in db["users"]: db["users"][uid]["points"] += pts
            save_db(db)
            bot.send_message(user_id, f"✅ تم إضافة {pts} نقطة للجميع.")
        except: bot.send_message(user_id, "❌ خطأ.")
        db["users"][str(user_id)]["status"] = "normal"
        save_db(db)

    elif status == "admin_creating_gift" and user_id == ADMIN_ID:
        try:
            pts, uses = message.text.split(":")
            code = str(uuid.uuid4())[:8].upper()
            if "gift_links" not in db: db["gift_links"] = {}
            db["gift_links"][code] = {"points": int(pts), "uses": int(uses), "users_used": []}
            save_db(db)
            # جعل كود الهدية قابلاً للنسخ
            bot.send_message(user_id, f"✅ تم إنشاء كود الهدية:\n\n`{code}`", parse_mode="Markdown")
        except: bot.send_message(user_id, "❌ خطأ.")
        db["users"][str(user_id)]["status"] = "normal"
        save_db(db)

	    elif status == "waiting_gift_code":
	        code = message.text.strip()
	        if code in db.get("gift_links", {}):
	            gift = db["gift_links"][code]
	            if user_id in gift.get("users_used", []): bot.send_message(user_id, "❌ استخدمت الكود مسبقاً!")
	            elif gift["uses"] > 0:
	                points = gift["points"]
	                db["users"][str(user_id)]["points"] += points
	                gift["uses"] -= 1
	                if "users_used" not in gift: gift["users_used"] = []
	                if "users_used_info" not in gift: gift["users_used_info"] = []
	                
	                user_info = f"- @{message.from_user.username or 'NoUser'} (`{user_id}`)"
	                gift["users_used"].append(user_id)
	                gift["users_used_info"].append(user_info)
	                
	                bot.send_message(user_id, f"✅ حصلت على {points} نقطة.")
	                if gift["uses"] == 0:
	                    # إرسال تقرير نهائي للأدمن عند انتهاء الكود
	                    report = f"🏁 انتهى كود الهدية: `{code}`\n\nالمستخدمين الذين استفادوا:\n" + "\n".join(gift["users_used_info"])
	                    bot.send_message(ADMIN_ID, report, parse_mode="Markdown")
	                    del db["gift_links"][code]
	                save_db(db)
	            else: bot.send_message(user_id, "❌ كود منتهي.")
	        else: bot.send_message(user_id, "❌ كود غير صحيح.")
	        db["users"][str(user_id)]["status"] = "normal"
	        save_db(db)

    elif status == "admin_adding" and user_id == ADMIN_ID:
        try:
            target_id, pts = message.text.split(":")
            if str(target_id) in db["users"]:
                db["users"][str(target_id)]["points"] += int(pts)
                save_db(db)
                bot.send_message(user_id, f"✅ تم إضافة {pts} نقطة.")
            else: bot.send_message(user_id, "❌ غير موجود.")
        except: bot.send_message(user_id, "❌ خطأ.")
        db["users"][str(user_id)]["status"] = "normal"
        save_db(db)

    elif status == "admin_removing" and user_id == ADMIN_ID:
        try:
            target_id, pts = message.text.split(":")
            if str(target_id) in db["users"]:
                db["users"][str(target_id)]["points"] -= int(pts)
                save_db(db)
                bot.send_message(user_id, f"✅ تم خصم {pts} نقطة.")
            else: bot.send_message(user_id, "❌ غير موجود.")
        except: bot.send_message(user_id, "❌ خطأ.")
        db["users"][str(user_id)]["status"] = "normal"
        save_db(db)

if __name__ == "__main__":
    print("Bot Final Version V5.1 is running...")
    bot.infinity_polling()
