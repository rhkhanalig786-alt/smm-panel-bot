"""
=========================================================================================
🔥 SMM PANEL BOT - ENTERPRISE V19 ULTIMATE 🔥
(Smart Sync v2, Cheap Services Hub, Auto-Refunds, @csplogs Feed, Guided Ordering,
 Gmail IMAP FamPay Auto-Deposit, Admin Pending Orders Queue with Resetting TEMP-N IDs,
 Multi-Tenant White-Label Child Panels, Child Payouts [₹25 Min + 24h Cooldown + Proof])
=========================================================================================
"""

import telebot
import requests
import sqlite3
import logging
import time
import os
import urllib.parse
import threading
import html
import re
import imaplib
import email
from datetime import datetime, timezone
from email.header import decode_header
from io import BytesIO
from flask import Flask
from telebot.types import ReplyKeyboardMarkup, InlineKeyboardMarkup, InlineKeyboardButton

# =======================================================================================
# 1. CONFIGURATION
# =======================================================================================
logging.basicConfig(format='%(asctime)s - %(levelname)s - %(message)s', level=logging.INFO)

BOT_TOKEN = os.environ.get('BOT_TOKEN', '8228287584:AAFSlAYXkYeF3YslrLUh1m4Rlof_187sQ-4')

PROVIDERS = {
    "provider_primary": {
        "url": os.environ.get("API_URL_1", "https://iggrowbot.com/api/v2"),
        "key": os.environ.get("API_KEY_1", "8372d39d2613442c920270b8ce2e1a27")
    }
}

FREE_VIEWS_SERVICE_ID = int(os.environ.get('FREE_VIEWS_SERVICE_ID', 1753))
FREE_VIEWS_PROVIDER = "provider_primary"

ADMIN_ID = int(os.environ.get('ADMIN_ID', 6034840006))
UPI_ID = os.environ.get('UPI_ID', "rahikhann@fam")
SUPPORT_USERNAME = os.environ.get('SUPPORT_USERNAME', "@itzdevrahi")
PROOF_CHANNEL = os.environ.get('PROOF_CHANNEL', "@csplogs")
MIN_DEPOSIT = float(os.environ.get('MIN_DEPOSIT', "15.0"))
MIN_PAYOUT = float(os.environ.get('MIN_PAYOUT', "25.0"))
PAYOUT_COOLDOWN_SEC = int(os.environ.get('PAYOUT_COOLDOWN_SEC', str(24 * 3600)))

# Gmail IMAP config for FamPay auto-deposit
GMAIL_USER = os.environ.get("GMAIL_USER", "rhkhan.alig786@gmail.com")
GMAIL_APP_PASSWORD = os.environ.get("GMAIL_APP_PASSWORD", "ftxy muer mkda fxye")
IMAP_SERVER = os.environ.get("IMAP_SERVER", "imap.gmail.com")
AUTO_DEPOSIT_POLL_SEC = int(os.environ.get("AUTO_DEPOSIT_POLL_SEC", "45"))

DB_PATH = os.environ.get("DB_PATH", "panel_v17.db")

# Tenant-scoped state dict: key = (child_id, user_id)
user_states = {}
states_lock = threading.Lock()
db_lock = threading.Lock()

# Running bot instances: child_id -> TeleBot
active_bots = {}
bots_lock = threading.Lock()

def set_state(child_id, uid, data):
    with states_lock:
        user_states[(child_id, uid)] = data

def get_state(child_id, uid):
    with states_lock:
        return user_states.get((child_id, uid), {})

def pop_state(child_id, uid):
    with states_lock:
        return user_states.pop((child_id, uid), None)

app = Flask(__name__)

@app.route('/')
def home():
    with bots_lock:
        n_bots = len(active_bots)
    return f"🔥 SMM V19 ENTERPRISE ONLINE ({n_bots} bot(s) active) 🔥"

# =======================================================================================
# 2. DATABASE ENGINE
# =======================================================================================
def execute_db(query, params=(), fetch=False, fetch_all=False, return_id=False, many=False):
    with db_lock:
        try:
            with sqlite3.connect(DB_PATH, check_same_thread=False, timeout=25) as conn:
                c = conn.cursor()
                if many:
                    c.executemany(query, params)
                else:
                    c.execute(query, params)
                if fetch:
                    return c.fetchone()
                if fetch_all:
                    return c.fetchall()
                if return_id:
                    conn.commit()
                    return c.lastrowid
                conn.commit()
                return True
        except Exception as e:
            logging.error(f"DB Error [{query}]: {e}")
            return False

def init_database():
    tables = [
        """CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER,
            child_id INTEGER DEFAULT 0,
            username TEXT,
            first_name TEXT,
            balance REAL DEFAULT 0.0,
            total_spent REAL DEFAULT 0.0,
            free_views_credits INTEGER DEFAULT 0,
            referrer_id INTEGER,
            is_banned INTEGER DEFAULT 0,
            referral_code TEXT,
            joined_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (child_id, user_id)
        )""",
        """CREATE TABLE IF NOT EXISTS orders (
            db_id INTEGER PRIMARY KEY AUTOINCREMENT,
            child_id INTEGER DEFAULT 0,
            user_id INTEGER,
            provider TEXT,
            api_order_id TEXT,
            service_id INTEGER,
            quantity INTEGER,
            cost REAL,
            floor_cost REAL DEFAULT 0.0,
            child_earning REAL DEFAULT 0.0,
            profit REAL DEFAULT 0.0,
            status TEXT DEFAULT 'pending',
            auto_refill INTEGER DEFAULT 1,
            last_refill_check TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            placed_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""",
        """CREATE TABLE IF NOT EXISTS pending_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            temp_id INTEGER NOT NULL,
            child_id INTEGER DEFAULT 0,
            user_id INTEGER NOT NULL,
            first_name TEXT,
            service_id INTEGER NOT NULL,
            provider TEXT NOT NULL,
            provider_service_id INTEGER NOT NULL,
            platform TEXT NOT NULL,
            service_name TEXT NOT NULL,
            link TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            cost REAL NOT NULL,
            floor_cost REAL NOT NULL,
            child_earning REAL DEFAULT 0.0,
            profit REAL NOT NULL,
            status TEXT DEFAULT 'PENDING',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""",
        """CREATE TABLE IF NOT EXISTS managed_services (
            service_id INTEGER PRIMARY KEY,
            platform TEXT,
            category TEXT,
            name TEXT,
            provider TEXT DEFAULT 'provider_primary',
            provider_service_id INTEGER,
            rate REAL,
            min_qty INTEGER DEFAULT 10,
            max_qty INTEGER DEFAULT 100000,
            avg_time TEXT DEFAULT 'Instant - 1 Hour',
            margin REAL DEFAULT 1.50,
            disabled INTEGER DEFAULT 0,
            is_cheap INTEGER DEFAULT 0
        )""",
        """CREATE TABLE IF NOT EXISTS transactions (
            tx_id INTEGER PRIMARY KEY AUTOINCREMENT,
            child_id INTEGER DEFAULT 0,
            user_id INTEGER,
            amount REAL,
            status TEXT,
            utr TEXT,
            date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""",
        """CREATE TABLE IF NOT EXISTS tickets (
            ticket_id INTEGER PRIMARY KEY AUTOINCREMENT,
            child_id INTEGER DEFAULT 0,
            user_id INTEGER,
            message TEXT,
            status TEXT DEFAULT 'OPEN',
            reply TEXT
        )""",
        """CREATE TABLE IF NOT EXISTS referrals (
            child_id INTEGER DEFAULT 0,
            referrer_id INTEGER,
            referred_id INTEGER,
            reward_claimed INTEGER DEFAULT 1,
            PRIMARY KEY(child_id, referrer_id, referred_id)
        )""",
        """CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )""",
        """CREATE TABLE IF NOT EXISTS child_panels (
            child_id INTEGER PRIMARY KEY AUTOINCREMENT,
            panel_name TEXT DEFAULT 'Child Panel',
            bot_token TEXT UNIQUE NOT NULL,
            admin_id INTEGER NOT NULL,
            support_username TEXT DEFAULT '',
            proof_channel TEXT DEFAULT '',
            margin_pct REAL DEFAULT 0.0,
            payout_upi TEXT DEFAULT '',
            payout_qr_file_id TEXT DEFAULT '',
            last_payout_ping REAL DEFAULT 0.0,
            is_active INTEGER DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""",
        """CREATE TABLE IF NOT EXISTS payout_requests (
            payout_id INTEGER PRIMARY KEY AUTOINCREMENT,
            child_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            upi_id TEXT DEFAULT '',
            qr_file_id TEXT DEFAULT '',
            status TEXT DEFAULT 'PENDING',
            utr TEXT DEFAULT '',
            proof_file_id TEXT DEFAULT '',
            requested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            paid_at TIMESTAMP
        )"""
    ]
    for table in tables:
        execute_db(table)

    # Safe column retrofits for older DBs
    alter_stmts = [
        "ALTER TABLE users ADD COLUMN child_id INTEGER DEFAULT 0",
        "ALTER TABLE orders ADD COLUMN child_id INTEGER DEFAULT 0",
        "ALTER TABLE orders ADD COLUMN floor_cost REAL DEFAULT 0.0",
        "ALTER TABLE orders ADD COLUMN child_earning REAL DEFAULT 0.0",
        "ALTER TABLE orders ADD COLUMN profit REAL DEFAULT 0.0",
        "ALTER TABLE managed_services ADD COLUMN is_cheap INTEGER DEFAULT 0",
        "ALTER TABLE transactions ADD COLUMN child_id INTEGER DEFAULT 0",
        "ALTER TABLE transactions ADD COLUMN utr TEXT",
        "ALTER TABLE tickets ADD COLUMN child_id INTEGER DEFAULT 0",
    ]
    for stmt in alter_stmts:
        try:
            execute_db(stmt)
        except Exception:
            pass

    if not execute_db("SELECT value FROM settings WHERE key='global_margin'", fetch=True):
        execute_db("INSERT INTO settings (key, value) VALUES ('global_margin', '1.50')")
    if not execute_db("SELECT value FROM settings WHERE key='next_temp_order_id'", fetch=True):
        execute_db("INSERT INTO settings (key, value) VALUES ('next_temp_order_id', '1')")

def allocate_temp_order_id():
    """Atomically allocates the next sequential TEMP-N id without deleting history."""
    with db_lock:
        try:
            with sqlite3.connect(DB_PATH, check_same_thread=False, timeout=25) as conn:
                c = conn.cursor()
                c.execute("BEGIN IMMEDIATE")
                c.execute("SELECT value FROM settings WHERE key='next_temp_order_id'")
                row = c.fetchone()
                cur = int(row[0]) if row else 1
                c.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('next_temp_order_id', ?)", (str(cur + 1),))
                conn.commit()
                return cur
        except Exception as e:
            logging.error(f"allocate_temp_order_id error: {e}")
            return int(time.time()) % 10000

def reset_temp_order_sequence_if_empty():
    """Resets next_temp_order_id back to 1 when no PENDING orders remain."""
    remaining = execute_db("SELECT COUNT(*) FROM pending_orders WHERE status='PENDING'", fetch=True)
    if remaining and remaining[0] == 0:
        execute_db("INSERT OR REPLACE INTO settings (key, value) VALUES ('next_temp_order_id', '1')")

def get_child_config(child_id):
    if child_id == 0:
        return {
            "child_id": 0,
            "panel_name": "Cheap SMM Panel",
            "bot_token": BOT_TOKEN,
            "admin_id": ADMIN_ID,
            "support_username": SUPPORT_USERNAME,
            "proof_channel": PROOF_CHANNEL,
            "margin_pct": 0.0,
            "payout_upi": "",
            "payout_qr_file_id": "",
            "last_payout_ping": 0.0,
            "is_active": 1
        }
    row = execute_db(
        "SELECT child_id, panel_name, bot_token, admin_id, support_username, proof_channel, "
        "margin_pct, payout_upi, payout_qr_file_id, last_payout_ping, is_active "
        "FROM child_panels WHERE child_id=?",
        (child_id,), fetch=True
    )
    if not row:
        return None
    return {
        "child_id": row[0],
        "panel_name": row[1] or f"Child #{row[0]}",
        "bot_token": row[2],
        "admin_id": row[3],
        "support_username": row[4] or SUPPORT_USERNAME,
        "proof_channel": row[5] or "",
        "margin_pct": float(row[6] or 0.0),
        "payout_upi": row[7] or "",
        "payout_qr_file_id": row[8] or "",
        "last_payout_ping": float(row[9] or 0.0),
        "is_active": int(row[10] or 0)
    }

def is_banned(child_id, uid):
    u = execute_db("SELECT is_banned FROM users WHERE child_id=? AND user_id=?", (child_id, uid), fetch=True)
    return bool(u and u[0] == 1)

def get_child_payout_summary(child_id):
    """Returns (total_earned, total_paid, total_pending, available)."""
    earned_row = execute_db(
        "SELECT COALESCE(SUM(child_earning), 0.0) FROM orders "
        "WHERE child_id=? AND status NOT IN ('Canceled', 'Cancelled', 'Partial', 'Refunded', 'Rejected')",
        (child_id,), fetch=True
    )
    total_earned = float(earned_row[0]) if earned_row else 0.0

    paid_row = execute_db(
        "SELECT COALESCE(SUM(amount), 0.0) FROM payout_requests WHERE child_id=? AND status='PAID'",
        (child_id,), fetch=True
    )
    total_paid = float(paid_row[0]) if paid_row else 0.0

    pend_row = execute_db(
        "SELECT COALESCE(SUM(amount), 0.0) FROM payout_requests WHERE child_id=? AND status='PENDING'",
        (child_id,), fetch=True
    )
    total_pending = float(pend_row[0]) if pend_row else 0.0

    available = max(0.0, total_earned - total_paid - total_pending)
    return total_earned, total_paid, total_pending, available

# =======================================================================================
# 3. UTILITIES, SMART DETECTOR, HEALTH, IMAP & PROOF CHANNEL ENGINE
# =======================================================================================
def call_provider_api(provider_name, action, extra=None):
    prov = PROVIDERS.get(provider_name, PROVIDERS["provider_primary"])
    payload = {'key': prov['key'], 'action': action}
    if extra:
        payload.update(extra)
    try:
        res = requests.post(prov['url'], data=payload, timeout=20)
        return res.json(), provider_name
    except Exception as e:
        logging.error(f"Provider API Error: {e}")
        return None, provider_name

def detect_platform(category_str, name_str):
    cat = (category_str or "").lower()
    name = (name_str or "").lower()

    patterns = [
        ("📸 Instagram", r'\b(instagram|insta|ig|reels|igtv)\b'),
        ("✈️ Telegram", r'\b(telegram|tg|tele)\b'),
        ("🔴 YouTube", r'\b(youtube|yt|shorts)\b'),
        ("📘 Facebook", r'\b(facebook|fb)\b'),
        ("🎵 TikTok", r'\b(tiktok|tik tok|tt)\b'),
        ("🐦 Twitter / X", r'\b(twitter|tweet|x\.com)\b'),
        ("🟢 Spotify", r'\b(spotify)\b'),
        ("💬 WhatsApp", r'\b(whatsapp|wa)\b'),
    ]

    for platform, pat in patterns:
        if re.search(pat, cat):
            return platform
    for platform, pat in patterns:
        if re.search(pat, name):
            return platform
    return "⚡ General Boost"

def clean_service_name(name, max_len=24):
    if not name:
        return "Service"
    cleaned = re.sub(r'\[.*?\]|\(.*?\)', '', name)
    for word in ['instagram', 'telegram', 'youtube', 'facebook', 'tiktok', 'twitter', 'services', 'service', '-']:
        cleaned = re.sub(rf'\b{word}\b', '', cleaned, flags=re.IGNORECASE)
    cleaned = " ".join(cleaned.split())
    if not cleaned:
        cleaned = name.strip()
    if len(cleaned) > max_len:
        return cleaned[:max_len - 2].strip() + ".."
    return cleaned

def get_service_health_and_speed(name_str, avg_time_str):
    try:
        n = f"{name_str} {avg_time_str}".lower()
        if any(k in n for k in ['instant', 'fast', '10-60', 'min', 'superfast']):
            return "🟢", "⚡ [█████████░] 92% (Instant/Fast)", "🟢 Healthy (Optimal)"
        elif any(k in n for k in ['refill', 'hq', 'real', 'non drop', 'guarantee']):
            return "🟢", "🚀 [████████░░] 80% (High Stability)", "🟢 Healthy (Stable)"
        else:
            return "🟡", "⏳ [██████░░░░] 65% (Normal Speed)", "🟡 Moderate Load"
    except Exception:
        return "🟢", "⚡ [████████░░] 80% (Active)", "🟢 Healthy"

def validate_order_link(platform, link):
    link = (link or "").strip()
    l_low = link.lower()

    if not (l_low.startswith("http://") or l_low.startswith("https://") or "." in l_low or l_low.startswith("@")):
        return False, (
            "❌ <b>Invalid Link Format!</b>\n\n"
            "🧭 <b>How to fix:</b> Please copy the full public link starting with <code>https://</code> "
            "(for example: <code>https://www.instagram.com/p/xxxx/</code>) and send it again."
        )

    mismatch = None
    if "Instagram" in platform and any(x in l_low for x in ["t.me/", "youtube.com", "youtu.be", "facebook.com", "tiktok.com"]):
        mismatch = "Instagram (instagram.com)"
    elif "Telegram" in platform and any(x in l_low for x in ["instagram.com", "youtube.com", "youtu.be", "facebook.com", "tiktok.com"]):
        mismatch = "Telegram (t.me)"
    elif "YouTube" in platform and any(x in l_low for x in ["instagram.com", "t.me/", "facebook.com", "tiktok.com"]):
        mismatch = "YouTube (youtube.com / youtu.be)"
    elif "Facebook" in platform and any(x in l_low for x in ["instagram.com", "t.me/", "youtube.com", "tiktok.com"]):
        mismatch = "Facebook (facebook.com)"
    elif "TikTok" in platform and any(x in l_low for x in ["instagram.com", "t.me/", "youtube.com", "facebook.com"]):
        mismatch = "TikTok (tiktok.com)"

    if mismatch:
        return False, (
            f"⚠️ <b>WRONG PLATFORM LINK DETECTED!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"You selected a <b>{html.escape(platform)}</b> service, but the link you pasted belongs to another app!\n\n"
            f"✅ <b>Required Link Type:</b> <code>{mismatch}</code>\n"
            f"🔗 <b>Please send the correct {html.escape(platform)} link below (or tap 🔙 Step Back):</b>"
        )
    return True, link

def mask_user(uid, first_name):
    s_uid = str(uid)
    masked_id = s_uid[:4] + "****" if len(s_uid) > 4 else s_uid + "**"
    clean_fn = html.escape((first_name or "User")[:3]) + "***"
    return f"{clean_fn} (<code>{masked_id}</code>)"

def get_bot_instance(child_id):
    with bots_lock:
        return active_bots.get(child_id) or active_bots.get(0)

def safe_edit(bot_obj, text, chat_id, message_id, parse_mode="HTML", reply_markup=None):
    try:
        return bot_obj.edit_message_text(
            text, chat_id, message_id,
            parse_mode=parse_mode, reply_markup=reply_markup,
            disable_web_page_preview=True
        )
    except Exception as e:
        err = str(e).lower()
        if "message is not modified" in err:
            return None
        try:
            return bot_obj.send_message(
                chat_id, text, parse_mode=parse_mode,
                reply_markup=reply_markup, disable_web_page_preview=True
            )
        except Exception:
            logging.error(f"safe_edit failed: {e}")
            return None

def send_proof_log(child_id, text):
    cfg = get_child_config(child_id)
    channel = cfg.get("proof_channel") if cfg else PROOF_CHANNEL
    if not channel:
        channel = PROOF_CHANNEL
    if not channel:
        return
    bot_obj = get_bot_instance(child_id) if (cfg and cfg.get("proof_channel")) else get_bot_instance(0)
    if not bot_obj:
        return
    try:
        bot_obj.send_message(channel, text, parse_mode="HTML", disable_web_page_preview=True)
    except Exception as e:
        logging.warning(f"Could not post to proof channel {channel}: {e}")

def calc_service_prices(rate, global_margin, child_id):
    """Returns (floor_price_per_1k, display_price_per_1k)."""
    floor_price = float(rate) * float(global_margin)
    if child_id == 0:
        return floor_price, floor_price
    cfg = get_child_config(child_id)
    child_pct = float(cfg["margin_pct"]) if cfg else 0.0
    mult = max(0.0, 1.0 + (child_pct / 100.0))
    display_price = floor_price * mult
    # Keep display >= floor so child can't accidentally sell below your floor
    if display_price < floor_price:
        display_price = floor_price
    return floor_price, display_price

# =======================================================================================
# 4. GMAIL IMAP AUTO-DEPOSIT ENGINE
# =======================================================================================
def _extract_email_text(msg):
    parts = []
    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            if ctype in ("text/plain", "text/html"):
                try:
                    payload = part.get_payload(decode=True)
                    if payload:
                        parts.append(payload.decode(errors="ignore"))
                except Exception:
                    pass
    else:
        try:
            payload = msg.get_payload(decode=True)
            if payload:
                parts.append(payload.decode(errors="ignore"))
        except Exception:
            pass
    return "\n".join(parts)

def scan_gmail_for_utr(utr, expected_amt):
    if not GMAIL_USER or not GMAIL_APP_PASSWORD:
        return None
    utr_clean = re.sub(r"[^A-Za-z0-9]", "", utr).upper()
    if len(utr_clean) < 6:
        return None
    app_pass = GMAIL_APP_PASSWORD.replace(" ", "")
    try:
        mail = imaplib.IMAP4_SSL(IMAP_SERVER, 993)
        mail.login(GMAIL_USER, app_pass)
        mail.select("INBOX")

        status, data = mail.search(None, "TEXT", utr_clean)
        msg_ids = data[0].split()[-20:] if (status == "OK" and data and data[0]) else []
        if not msg_ids:
            status, data = mail.search(None, "ALL")
            msg_ids = data[0].split()[-50:] if (status == "OK" and data and data[0]) else []

        for mid in reversed(msg_ids):
            st, mdata = mail.fetch(mid, "(RFC822)")
            if st != "OK":
                continue
            msg = email.message_from_bytes(mdata[0][1])
            subj_parts = decode_header(msg.get("Subject", ""))
            subj = "".join(
                p.decode(errors="ignore") if isinstance(p, bytes) else str(p)
                for p, _ in subj_parts
            )
            body = _extract_email_text(msg)
            blob = f"{subj}\n{body}"
            blob_alnum = re.sub(r"[^A-Za-z0-9]", "", blob).upper()

            if utr_clean in blob_alnum:
                amounts = [
                    float(x) for x in re.findall(
                        r"(?:₹|INR|Rs\.?)\s*([0-9]+(?:\.[0-9]{1,2})?)",
                        blob, flags=re.IGNORECASE
                    )
                ]
                matched = next((a for a in amounts if abs(a - expected_amt) <= 1.0), None)
                mail.logout()
                return matched if matched is not None else (amounts[0] if amounts else expected_amt)

        mail.logout()
    except Exception as e:
        logging.error(f"IMAP Error: {e}")
    return None

def credit_deposit(tx_id, child_id, uid, amt, method="UPI QR Auto", utr=None):
    with db_lock:
        try:
            with sqlite3.connect(DB_PATH, check_same_thread=False, timeout=25) as conn:
                c = conn.cursor()
                c.execute("BEGIN IMMEDIATE")
                c.execute("SELECT status FROM transactions WHERE tx_id=?", (tx_id,))
                tx_row = c.fetchone()
                if not tx_row or tx_row[0] != 'PENDING':
                    return False
                if utr:
                    c.execute("SELECT tx_id FROM transactions WHERE utr=? AND status='APPROVED'", (utr,))
                    if c.fetchone():
                        return False
                c.execute("UPDATE users SET balance=balance+? WHERE child_id=? AND user_id=?", (amt, child_id, uid))
                c.execute("UPDATE transactions SET status='APPROVED', utr=? WHERE tx_id=?", (utr, tx_id))
                conn.commit()
        except Exception as e:
            logging.error(f"Credit DB Error: {e}")
            return False

    bot_obj = get_bot_instance(child_id)
    if bot_obj:
        try:
            bot_obj.send_message(
                uid,
                f"🎉 <b>DEPOSIT APPROVED!</b>\n💰 <code>₹{amt:.2f}</code> has been added to your wallet!",
                parse_mode="HTML"
            )
        except Exception:
            pass

    u_row = execute_db("SELECT first_name FROM users WHERE child_id=? AND user_id=?", (child_id, uid), fetch=True)
    fname = u_row[0] if u_row else "User"
    tag = "Main" if child_id == 0 else f"Child #{child_id}"
    send_proof_log(
        child_id,
        f"💳 <b>WALLET DEPOSIT VERIFIED</b> ⚡\n"
        f"━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>User:</b> {mask_user(uid, fname)}\n"
        f"🏷️ <b>Panel:</b> {tag}\n"
        f"💰 <b>Added Funds:</b> <code>₹{amt:.2f}</code>\n"
        f"🏦 <b>Method:</b> <code>{html.escape(method)}</code>\n"
        f"✅ <b>Status:</b> <code>Credited to Wallet</code>"
    )
    return True

# =======================================================================================
# 5. ORDER DISPATCH & REJECT HELPERS (USED BY MAIN ADMIN)
# =======================================================================================
def _dispatch_pending_order(temp_id):
    row = execute_db(
        "SELECT id, temp_id, child_id, user_id, first_name, service_id, provider, provider_service_id, "
        "platform, service_name, link, quantity, cost, floor_cost, child_earning, profit, status "
        "FROM pending_orders WHERE temp_id=? AND status='PENDING' ORDER BY id DESC LIMIT 1",
        (temp_id,), fetch=True
    )
    if not row:
        return False, "Already processed or not found"

    (pk_id, t_id, child_id, uid, fname, sid, prov, prov_sid,
     plat, svc_name, link, qty, cost, floor_cost, child_earning, profit, _) = row

    api_res, prov_used = call_provider_api(prov, 'add', {'service': prov_sid, 'link': link, 'quantity': qty})

    if api_res and 'order' in api_res:
        real_oid = str(api_res['order'])
        execute_db("UPDATE pending_orders SET status='APPROVED' WHERE id=?", (pk_id,))
        execute_db(
            "INSERT INTO orders (child_id, user_id, provider, api_order_id, service_id, quantity, "
            "cost, floor_cost, child_earning, profit, auto_refill) VALUES (?,?,?,?,?,?,?,?,?,?,1)",
            (child_id, uid, prov_used, real_oid, sid, qty, cost, floor_cost, child_earning, profit)
        )

        target_bot = get_bot_instance(child_id)
        if target_bot:
            try:
                target_bot.send_message(
                    uid,
                    f"✅ <b>ORDER CONFIRMED & DISPATCHED!</b> 🎉\n"
                    f"━━━━━━━━━━━━━━━━━━━\n"
                    f"🔖 <b>Temp ID:</b> <code>TEMP-{t_id}</code>\n"
                    f"🧾 <b>Order ID:</b> <code>{html.escape(real_oid)}</code>\n"
                    f"🌐 <b>Platform:</b> {html.escape(plat)}\n"
                    f"📌 <b>Service:</b> {html.escape(clean_service_name(svc_name, 40))}\n"
                    f"🔗 <b>Link:</b> <code>{html.escape(link)}</code>\n"
                    f"🔢 <b>Quantity:</b> <code>{qty:,}</code>\n"
                    f"💰 <b>Amount Paid:</b> <code>₹{cost:.2f}</code>",
                    parse_mode="HTML", disable_web_page_preview=True
                )
            except Exception:
                pass

        send_proof_log(
            child_id,
            f"🚀 <b>ORDER CONFIRMED & DISPATCHED</b> ⚡\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>Buyer:</b> {mask_user(uid, fname)}\n"
            f"🌐 <b>Platform:</b> {html.escape(plat)}\n"
            f"📦 <b>Service:</b> {html.escape(clean_service_name(svc_name, 32))}\n"
            f"🔢 <b>Quantity:</b> <code>{qty:,}</code>\n"
            f"💰 <b>Amount Paid:</b> <code>₹{cost:.2f}</code>\n"
            f"🧾 <b>Order ID:</b> <code>#{html.escape(real_oid)}</code>"
        )
        reset_temp_order_sequence_if_empty()
        return True, real_oid
    else:
        err = api_res.get('error', 'API error') if isinstance(api_res, dict) else 'API error'
        return False, str(err)

def _reject_pending_order(temp_id):
    row = execute_db(
        "SELECT id, child_id, user_id, service_name, quantity, cost, status "
        "FROM pending_orders WHERE temp_id=? AND status='PENDING' ORDER BY id DESC LIMIT 1",
        (temp_id,), fetch=True
    )
    if not row:
        return False
    pk_id, child_id, uid, svc_name, qty, cost, _ = row
    execute_db("UPDATE pending_orders SET status='REJECTED' WHERE id=?", (pk_id,))
    execute_db(
        "UPDATE users SET balance=balance+?, total_spent=MAX(0.0, total_spent-?) WHERE child_id=? AND user_id=?",
        (cost, cost, child_id, uid)
    )
    target_bot = get_bot_instance(child_id)
    if target_bot:
        try:
            target_bot.send_message(
                uid,
                f"❌ <b>ORDER REJECTED & REFUNDED</b> 🔄\n"
                f"🔖 <b>Temp ID:</b> <code>TEMP-{temp_id}</code>\n"
                f"📌 <b>Service:</b> {html.escape(clean_service_name(svc_name, 35))}\n"
                f"🔢 <b>Quantity:</b> <code>{qty:,}</code>\n"
                f"💰 <b>Refunded:</b> <code>+₹{cost:.2f}</code>",
                parse_mode="HTML"
            )
        except Exception:
            pass
    reset_temp_order_sequence_if_empty()
    return True

# =======================================================================================
# 6. BOT HANDLER FACTORY (WORKS FOR BOTH MAIN BOT & EVERY CHILD PANEL)
# =======================================================================================
def register_bot_handlers(bot_obj, child_id):
    is_main = (child_id == 0)

    def get_admin_id():
        cfg = get_child_config(child_id)
        return cfg["admin_id"] if cfg else ADMIN_ID

    def main_kb(uid):
        kb = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
        kb.add("🛒 Browse Services 🚀", "🎁 Claim Free 1K Views 🌟")
        kb.add("💰 My Profile 👤", "💳 Add Funds 💸")
        kb.add("📦 Order History 📜", "🤝 Referral Program 👥")
        kb.add("📞 Support 🎫")
        adm_id = get_admin_id()
        if uid == adm_id:
            if is_main:
                kb.add("📋 Admin: Pending Orders", "🧠 Admin: Smart Sync")
                kb.add("👥 Admin: Manage Users", "📈 Admin: Margin")
                kb.add("🌐 Admin: Child Panels", "💸 Admin: Child Payouts")
                kb.add("📢 Admin: Broadcast", "📊 Admin: Stats")
                kb.add("🎫 Admin: Tickets", "💾 Admin: Backup DB")
                kb.add("🔄 Admin: Restore DB")
            else:
                kb.add("📈 Panel: My Margin", "💸 Panel: Payouts")
                kb.add("📊 Panel: My Stats", "🎫 Panel: Tickets")
                kb.add("📢 Panel: Broadcast")
        return kb

    def back_cancel_kb():
        return ReplyKeyboardMarkup(resize_keyboard=True, row_width=2).add("🔙 Step Back", "❌ Cancel to Menu")

    # ---------------- START & NAV ----------------
    @bot_obj.message_handler(commands=['start'])
    def h_start(m):
        uid = m.from_user.id
        pop_state(child_id, uid)
        u = execute_db("SELECT user_id FROM users WHERE child_id=? AND user_id=?", (child_id, uid), fetch=True)
        if not u:
            referrer_id = None
            args = (m.text or "").split()
            if len(args) > 1 and args[1].startswith('ref_'):
                try:
                    ref_candidate = int(args[1].replace('ref_', ''))
                    if ref_candidate != uid:
                        referrer_id = ref_candidate
                except Exception:
                    pass
            execute_db(
                "INSERT OR IGNORE INTO users (child_id, user_id, username, first_name, referrer_id, referral_code) "
                "VALUES (?,?,?,?,?,?)",
                (child_id, uid, m.from_user.username, m.from_user.first_name, referrer_id, f"REF{child_id}_{uid}")
            )
            if referrer_id:
                execute_db(
                    "INSERT OR IGNORE INTO referrals (child_id, referrer_id, referred_id) VALUES (?,?,?)",
                    (child_id, referrer_id, uid)
                )
                execute_db(
                    "UPDATE users SET free_views_credits = free_views_credits + 1 WHERE child_id=? AND user_id=?",
                    (child_id, referrer_id)
                )
                try:
                    bot_obj.send_message(
                        referrer_id,
                        "🎊 <b>A friend joined!</b>\n🎁 <b>You received +1 Free 1K Views Credit!</b>",
                        parse_mode="HTML"
                    )
                except Exception:
                    pass

        if is_banned(child_id, uid):
            return bot_obj.send_message(m.chat.id, "🚫 <b>YOUR ACCOUNT HAS BEEN BANNED.</b>", parse_mode="HTML")

        cfg = get_child_config(child_id)
        pname = html.escape(cfg["panel_name"]) if cfg else "SMM Panel"
        pchan = cfg["proof_channel"] if cfg else PROOF_CHANNEL
        proof_line = f"\n📢 <b>Live Order Proofs:</b> {html.escape(pchan)}" if pchan else ""
        msg = (
            f"👋 <b>Welcome to {pname}, {html.escape(m.from_user.first_name or 'User')}!</b> 🚀\n\n"
            f"👇 <b>HOW TO GET STARTED:</b>\n"
            f"1️⃣ Tap <b>'💳 Add Funds 💸'</b> to load your wallet\n"
            f"2️⃣ Tap <b>'🛒 Browse Services 🚀'</b> (Check out <b>🔥 Cheap Services</b>!)\n"
            f"3️⃣ Paste your public link and watch your account grow!{proof_line}"
        )
        bot_obj.send_message(m.chat.id, msg, parse_mode="HTML", reply_markup=main_kb(uid))

    @bot_obj.message_handler(func=lambda m: m.text == "❌ Cancel to Menu")
    def h_cancel(m):
        pop_state(child_id, m.from_user.id)
        bot_obj.send_message(
            m.chat.id,
            "🚫 <b>Action Cancelled!</b>\n🏠 <i>Returned to the main menu.</i>",
            parse_mode="HTML", reply_markup=main_kb(m.from_user.id)
        )

    @bot_obj.message_handler(func=lambda m: m.text == "🔙 Step Back")
    def h_step_back(m):
        uid = m.from_user.id
        st = get_state(child_id, uid).get("state")
        if st == "get_qty":
            s = get_state(child_id, uid)
            s["state"] = "get_link"
            set_state(child_id, uid, s)
            bot_obj.send_message(
                m.chat.id,
                "🔙 <b>Went 1 step back!</b>\n🔗 <b>STEP 1 of 2: Send Your Target Link</b>",
                parse_mode="HTML", reply_markup=back_cancel_kb()
            )
        elif st == "get_link":
            pop_state(child_id, uid)
            h_browse(m)
        elif st in ("fund_ss", "fund_utr"):
            s = get_state(child_id, uid)
            s["state"] = "fund_amt"
            set_state(child_id, uid, s)
            bot_obj.send_message(
                m.chat.id,
                "🔙 <b>Went 1 step back!</b>\n💸 <b>Enter deposit amount (₹):</b>",
                parse_mode="HTML", reply_markup=back_cancel_kb()
            )
        else:
            pop_state(child_id, uid)
            bot_obj.send_message(m.chat.id, "🏠 <b>Returned to Main Menu.</b>", parse_mode="HTML", reply_markup=main_kb(uid))

    # ---------------- PROFILE, HISTORY, REFERRAL, FREE VIEWS ----------------
    @bot_obj.message_handler(func=lambda m: m.text == "💰 My Profile 👤")
    def h_profile(m):
        u = execute_db(
            "SELECT balance, total_spent, free_views_credits FROM users WHERE child_id=? AND user_id=?",
            (child_id, m.from_user.id), fetch=True
        )
        if not u:
            return bot_obj.send_message(m.chat.id, "Please send /start first.")
        ref_count = execute_db(
            "SELECT COUNT(*) FROM referrals WHERE child_id=? AND referrer_id=?",
            (child_id, m.from_user.id), fetch=True
        )[0]
        msg = (
            f"👤 <b>YOUR ACCOUNT PROFILE</b>\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"🆔 <b>User ID:</b> <code>{m.from_user.id}</code>\n"
            f"💳 <b>Wallet Balance:</b> <code>₹{u[0]:.2f}</code>\n"
            f"📈 <b>Total Spent:</b> <code>₹{u[1]:.2f}</code>\n"
            f"🎁 <b>Free Views Credits:</b> <code>{u[2]}</code>\n"
            f"👥 <b>Total Referrals:</b> <code>{ref_count}</code>"
        )
        bot_obj.send_message(m.chat.id, msg, parse_mode="HTML")

    @bot_obj.message_handler(func=lambda m: m.text == "📦 Order History 📜")
    def h_order_history(m):
        pending = execute_db(
            "SELECT temp_id, quantity, cost, platform FROM pending_orders "
            "WHERE child_id=? AND user_id=? AND status='PENDING' ORDER BY temp_id ASC",
            (child_id, m.from_user.id), fetch_all=True
        ) or []
        orders = execute_db(
            "SELECT api_order_id, quantity, cost, status FROM orders "
            "WHERE child_id=? AND user_id=? ORDER BY placed_time DESC LIMIT 5",
            (child_id, m.from_user.id), fetch_all=True
        ) or []
        if not pending and not orders:
            return bot_obj.send_message(
                m.chat.id,
                "📦 <b>You haven't placed any orders yet!</b>\nTap <b>'🛒 Browse Services 🚀'</b> to start.",
                parse_mode="HTML"
            )
        msg = ""
        if pending:
            msg += "⏳ <b>AWAITING CONFIRMATION:</b>\n━━━━━━━━━━━━━━━━━━━\n"
            for p in pending:
                msg += f"🔖 <b>Temp ID:</b> <code>TEMP-{p[0]}</code> | {html.escape(p[3])}\n🔢 <b>Qty:</b> <code>{p[1]:,}</code> | 💰 <b>Cost:</b> <code>₹{p[2]:.2f}</code>\n───────────────────\n"
        if orders:
            msg += "📦 <b>YOUR LAST 5 DISPATCHED ORDERS:</b>\n━━━━━━━━━━━━━━━━━━━\n"
            for o in orders:
                st_low = (o[3] or "").lower()
                if st_low == "completed":
                    badge = "✅ Completed"
                elif st_low in ["canceled", "cancelled", "partial", "refunded", "rejected"]:
                    badge = "🔄 Refunded to Wallet"
                else:
                    badge = f"⚡ {html.escape((o[3] or 'Pending').capitalize())}"
                msg += f"🧾 <b>Order ID:</b> <code>{html.escape(str(o[0]))}</code>\n🔢 <b>Qty:</b> <code>{o[1]:,}</code> | 💰 <b>Cost:</b> <code>₹{o[2]:.2f}</code>\n📊 <b>Status:</b> {badge}\n───────────────────\n"
        bot_obj.send_message(m.chat.id, msg, parse_mode="HTML")

    @bot_obj.message_handler(func=lambda m: m.text == "🤝 Referral Program 👥")
    def h_referral(m):
        u = execute_db(
            "SELECT free_views_credits FROM users WHERE child_id=? AND user_id=?",
            (child_id, m.from_user.id), fetch=True
        )
        if not u:
            return bot_obj.send_message(m.chat.id, "Please send /start first.")
        ref_count = execute_db(
            "SELECT COUNT(*) FROM referrals WHERE child_id=? AND referrer_id=?",
            (child_id, m.from_user.id), fetch=True
        )[0]
        me_uname = bot_obj.get_me().username
        link = f"https://t.me/{me_uname}?start=ref_{m.from_user.id}"
        msg = (
            f"🤝 <b>REFERRAL REWARDS PROGRAM</b>\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"🔗 <b>Your Invite Link:</b>\n<code>{link}</code>\n\n"
            f"👥 <b>Friends Joined:</b> <code>{ref_count}</code>\n"
            f"🎁 <b>Free View Credits:</b> <code>{u[0]}</code>\n\n"
            f"<i>Share your link! You get 1,000 Free Views for every friend who starts the bot!</i>"
        )
        bot_obj.send_message(m.chat.id, msg, parse_mode="HTML")

    @bot_obj.message_handler(func=lambda m: m.text == "🎁 Claim Free 1K Views 🌟")
    def h_claim_free(m):
        u = execute_db(
            "SELECT free_views_credits FROM users WHERE child_id=? AND user_id=?",
            (child_id, m.from_user.id), fetch=True
        )
        credits = u[0] if u else 0
        if credits <= 0:
            return bot_obj.send_message(
                m.chat.id,
                "❌ <b>You have 0 Free Credits!</b>\nTap <b>'🤝 Referral Program 👥'</b> to invite friends.",
                parse_mode="HTML"
            )
        set_state(child_id, m.from_user.id, {"state": "claim_free_link"})
        bot_obj.send_message(
            m.chat.id,
            f"🎁 <b>You have {credits} Free Credit(s)!</b>\n🔗 <b>Paste your public Reel / Video link for 1,000 Free Views:</b>",
            parse_mode="HTML", reply_markup=back_cancel_kb()
        )

    @bot_obj.message_handler(func=lambda m: get_state(child_id, m.from_user.id).get("state") == "claim_free_link")
    def h_process_free_claim(m):
        uid = m.from_user.id
        u = execute_db(
            "SELECT free_views_credits FROM users WHERE child_id=? AND user_id=?",
            (child_id, uid), fetch=True
        )
        if not u or u[0] <= 0:
            pop_state(child_id, uid)
            return bot_obj.send_message(m.chat.id, "❌ No free credits left.", reply_markup=main_kb(uid))
        link = (m.text or "").strip()
        if not (link.startswith("http://") or link.startswith("https://")):
            return bot_obj.send_message(
                m.chat.id,
                "❌ <b>Invalid Link!</b> Please send a URL starting with <code>https://</code>",
                parse_mode="HTML", reply_markup=back_cancel_kb()
            )
        bot_obj.send_message(m.chat.id, "⏳ <i>Dispatching your 1,000 Free Views...</i>", parse_mode="HTML")
        api_res, prov_used = call_provider_api(FREE_VIEWS_PROVIDER, 'add', {'service': FREE_VIEWS_SERVICE_ID, 'link': link, 'quantity': 1000})
        if api_res and 'order' in api_res:
            execute_db("UPDATE users SET free_views_credits = free_views_credits - 1 WHERE child_id=? AND user_id=?", (child_id, uid))
            execute_db(
                "INSERT INTO orders (child_id, user_id, provider, api_order_id, service_id, quantity, cost, floor_cost, child_earning, profit, auto_refill) "
                "VALUES (?,?,?,?,?,?,0.0,0.0,0.0,0.0,0)",
                (child_id, uid, prov_used, str(api_res['order']), FREE_VIEWS_SERVICE_ID, 1000)
            )
            bot_obj.send_message(
                m.chat.id,
                f"✅ <b>SUCCESS! 1,000 FREE VIEWS ORDERED!</b>\n🧾 <b>Order ID:</b> <code>{api_res['order']}</code>",
                parse_mode="HTML", reply_markup=main_kb(uid)
            )
        else:
            bot_obj.send_message(m.chat.id, "❌ <b>Failed to place free order!</b>", parse_mode="HTML", reply_markup=main_kb(uid))
        pop_state(child_id, uid)

    # ---------------- SUPPORT & TICKETS (ROUTED TO PANEL'S OWN ADMIN) ----------------
    @bot_obj.message_handler(func=lambda m: m.text == "📞 Support 🎫")
    def h_support(m):
        cfg = get_child_config(child_id)
        sup = (cfg["support_username"] if cfg else SUPPORT_USERNAME).replace('@', '').strip() or "itzdevrahi"
        kb = InlineKeyboardMarkup(row_width=1)
        kb.add(
            InlineKeyboardButton("💬 Direct Chat with Admin", url=f"https://t.me/{sup}"),
            InlineKeyboardButton("🎫 Open Support Ticket", callback_data="make_ticket")
        )
        bot_obj.send_message(
            m.chat.id,
            "📞 <b>CUSTOMER SUPPORT DESK</b>\n━━━━━━━━━━━━━━━━━━━\n"
            "Contact us directly or open a ticket below:",
            parse_mode="HTML", reply_markup=kb
        )

    @bot_obj.callback_query_handler(func=lambda c: c.data == "make_ticket")
    def h_ticket_init(c):
        bot_obj.answer_callback_query(c.id)
        set_state(child_id, c.from_user.id, {"state": "waiting_ticket_text"})
        bot_obj.send_message(
            c.message.chat.id,
            "📝 <b>Describe your issue below (include Order ID or TXN ID):</b>",
            parse_mode="HTML", reply_markup=back_cancel_kb()
        )

    @bot_obj.message_handler(func=lambda m: get_state(child_id, m.from_user.id).get("state") == "waiting_ticket_text")
    def h_ticket_save(m):
        uid = m.from_user.id
        tid = execute_db(
            "INSERT INTO tickets (child_id, user_id, message) VALUES (?,?,?)",
            (child_id, uid, m.text), return_id=True
        )
        bot_obj.send_message(
            m.chat.id,
            f"✅ <b>Ticket #{tid} Submitted!</b>\nOur admin team will review it shortly.",
            parse_mode="HTML", reply_markup=main_kb(uid)
        )
        adm_id = get_admin_id()
        try:
            bot_obj.send_message(
                adm_id,
                f"🚨 <b>NEW SUPPORT TICKET #{tid}</b>\nFrom: <code>{uid}</code> (@{m.from_user.username})\n💬 {html.escape(m.text or '')}",
                parse_mode="HTML"
            )
        except Exception:
            pass
        pop_state(child_id, uid)

    # ---------------- ADD FUNDS (ALWAYS INTO MAIN UPI / GMAIL IMAP) ----------------
    @bot_obj.message_handler(func=lambda m: m.text == "💳 Add Funds 💸")
    def h_add_funds(m):
        if is_banned(child_id, m.from_user.id):
            return bot_obj.send_message(m.chat.id, "🚫 You are banned.", parse_mode="HTML")
        set_state(child_id, m.from_user.id, {"state": "fund_amt"})
        bot_obj.send_message(
            m.chat.id,
            f"💸 <b>STEP 1 of 2: Enter Deposit Amount (₹)</b>\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"🔹 <b>Minimum Deposit:</b> <code>₹{MIN_DEPOSIT:.0f}</code>\n"
            f"🔢 <i>Type the amount in numbers only (e.g., 20, 50, 100):</i>",
            parse_mode="HTML", reply_markup=back_cancel_kb()
        )

    @bot_obj.message_handler(func=lambda m: get_state(child_id, m.from_user.id).get("state") == "fund_amt")
    def h_fund_qr(m):
        try:
            amt = float((m.text or "").strip())
            if amt < MIN_DEPOSIT:
                return bot_obj.send_message(
                    m.chat.id,
                    f"🚫 <b>Minimum deposit is ₹{MIN_DEPOSIT:.0f}!</b> Please enter ₹{MIN_DEPOSIT:.0f} or more:",
                    parse_mode="HTML", reply_markup=back_cancel_kb()
                )
            set_state(child_id, m.from_user.id, {"state": "fund_utr", "amt": amt})
            qr_url = f"https://api.qrserver.com/v1/create-qr-code/?size=400x400&data={urllib.parse.quote(f'upi://pay?pa={UPI_ID}&am={amt}&cu=INR')}"
            res = requests.get(qr_url, timeout=10)
            caption = (
                f"💳 <b>STEP 2 of 2: Complete FamPay / UPI Payment</b>\n"
                f"━━━━━━━━━━━━━━━━━━━\n"
                f"💰 <b>Pay Exactly:</b> <code>₹{amt:.2f}</code>\n"
                f"🏦 <b>UPI ID:</b> <code>{UPI_ID}</code> <i>(Tap to copy)</i>\n"
                f"━━━━━━━━━━━━━━━━━━━\n"
                f"⚡ <b>AUTO DEPOSIT:</b> Send your <b>UTR / Reference ID</b> text here for automatic Gmail IMAP verification — OR send a <b>payment screenshot</b> for manual review!"
            )
            bot_obj.send_photo(m.chat.id, BytesIO(res.content), caption=caption, parse_mode="HTML", reply_markup=back_cancel_kb())
        except Exception:
            bot_obj.send_message(m.chat.id, "❌ <b>Invalid input!</b> Please enter numbers only (e.g. <code>50</code>).", parse_mode="HTML")

    @bot_obj.message_handler(func=lambda m: get_state(child_id, m.from_user.id).get("state") == "fund_utr")
    def h_fund_utr_submit(m):
        uid = m.from_user.id
        amt = get_state(child_id, uid)["amt"]
        utr = re.sub(r"\s+", "", (m.text or "").strip().upper())
        if len(utr) < 6:
            return bot_obj.send_message(
                m.chat.id,
                "❌ Invalid UTR/Ref ID. Send a valid UTR or payment screenshot.",
                parse_mode="HTML", reply_markup=back_cancel_kb()
            )
        tx = execute_db(
            "INSERT INTO transactions (child_id, user_id, amount, status, utr) VALUES (?, ?, ?, 'PENDING', ?)",
            (child_id, uid, amt, utr), return_id=True
        )
        matched_amt = scan_gmail_for_utr(utr, amt)
        if matched_amt is not None and credit_deposit(tx, child_id, uid, matched_amt, method="FamPay Email Auto", utr=utr):
            bot_obj.send_message(
                m.chat.id,
                f"✅ <b>Auto-Verified via Email!</b> ₹{matched_amt:.2f} credited (TXN #{tx}).",
                parse_mode="HTML", reply_markup=main_kb(uid)
            )
        else:
            main_bot = get_bot_instance(0)
            if main_bot:
                kb = InlineKeyboardMarkup(row_width=2).add(
                    InlineKeyboardButton("✅ Approve", callback_data=f"ap_{tx}_{child_id}_{uid}_{amt}"),
                    InlineKeyboardButton("❌ Reject", callback_data=f"rj_{tx}_{child_id}_{uid}")
                )
                panel_tag = "Main" if child_id == 0 else f"Child #{child_id}"
                try:
                    main_bot.send_message(
                        ADMIN_ID,
                        f"🚨 <b>UTR DEPOSIT QUEUED ({panel_tag})</b>\n👤 User: <code>{uid}</code>\n💰 Amount: <code>₹{amt:.2f}</code>\n🔖 UTR: <code>{html.escape(utr)}</code>\n🧾 TXN: <code>{tx}</code>",
                        parse_mode="HTML", reply_markup=kb
                    )
                except Exception:
                    pass
            bot_obj.send_message(
                m.chat.id,
                f"⏳ <b>UTR #{html.escape(utr)} Queued (TXN #{tx})</b>\nAuto-checker will credit it once the email arrives.",
                parse_mode="HTML", reply_markup=main_kb(uid)
            )
        pop_state(child_id, uid)

    # ---------------- PHOTO HANDLER (DEPOSIT SS / CHILD QR / PAYOUT PROOF) ----------------
    @bot_obj.message_handler(content_types=['photo'])
    def h_photo(m):
        uid = m.from_user.id
        st_data = get_state(child_id, uid)
        st = st_data.get("state")

        # 1) User deposit screenshot
        if st in ("fund_ss", "fund_utr"):
            amt = st_data["amt"]
            tx = execute_db(
                "INSERT INTO transactions (child_id, user_id, amount, status) VALUES (?, ?, ?, 'PENDING')",
                (child_id, uid, amt), return_id=True
            )
            main_bot = get_bot_instance(0)
            if main_bot:
                kb = InlineKeyboardMarkup(row_width=2).add(
                    InlineKeyboardButton("✅ Approve", callback_data=f"ap_{tx}_{child_id}_{uid}_{amt}"),
                    InlineKeyboardButton("❌ Reject", callback_data=f"rj_{tx}_{child_id}_{uid}")
                )
                panel_tag = "Main" if child_id == 0 else f"Child #{child_id}"
                u_info = f"@{m.from_user.username}" if m.from_user.username else html.escape(m.from_user.first_name or "User")
                try:
                    main_bot.send_photo(
                        ADMIN_ID,
                        m.photo[-1].file_id,
                        caption=f"🚨 <b>NEW DEPOSIT ({panel_tag})</b>\n👤 <b>User:</b> {u_info} (<code>{uid}</code>)\n💰 <b>Amount:</b> <code>₹{amt:.2f}</code>\n🧾 <b>TXN ID:</b> <code>{tx}</code>",
                        parse_mode="HTML", reply_markup=kb
                    )
                except Exception:
                    pass
            bot_obj.send_message(
                m.chat.id,
                f"✅ <b>Screenshot Received! (TXN #{tx})</b>\n⏳ Waiting for approval.",
                parse_mode="HTML", reply_markup=main_kb(uid)
            )
            pop_state(child_id, uid)
            return

        # 2) Child admin uploading their Payout QR Code
        if not is_main and uid == get_admin_id() and st == "wait_child_qr":
            file_id = m.photo[-1].file_id
            execute_db("UPDATE child_panels SET payout_qr_file_id=? WHERE child_id=?", (file_id, child_id))
            pop_state(child_id, uid)
            bot_obj.send_message(
                m.chat.id,
                "✅ <b>Payout QR Code Saved!</b>\nYou can update it anytime from <b>💸 Panel: Payouts</b>.",
                parse_mode="HTML", reply_markup=main_kb(uid)
            )
            return

        # 3) Main admin uploading payout proof screenshot
        if is_main and uid == ADMIN_ID and st == "wait_payout_proof_ss":
            pid = st_data["payout_id"]
            utr = st_data["utr"]
            ss_file_id = m.photo[-1].file_id
            row = execute_db(
                "SELECT child_id, amount, status FROM payout_requests WHERE payout_id=?",
                (pid,), fetch=True
            )
            if not row or row[2] != 'PENDING':
                pop_state(child_id, uid)
                return bot_obj.send_message(m.chat.id, "⚠️ Payout already processed.", reply_markup=main_kb(uid))
            target_cid, amt, _ = row
            execute_db(
                "UPDATE payout_requests SET status='PAID', utr=?, proof_file_id=?, paid_at=CURRENT_TIMESTAMP WHERE payout_id=?",
                (utr, ss_file_id, pid)
            )
            pop_state(child_id, uid)
            bot_obj.send_message(
                m.chat.id,
                f"✅ <b>Payout #{pid} Marked PAID!</b> Proof + UTR sent to Child #{target_cid}.",
                parse_mode="HTML", reply_markup=main_kb(uid)
            )
            # Forward proof to child admin
            c_cfg = get_child_config(target_cid)
            c_bot = get_bot_instance(target_cid)
            if c_cfg and c_bot:
                try:
                    c_bot.send_photo(
                        c_cfg["admin_id"],
                        ss_file_id,
                        caption=(
                            f"🎉 <b>PAYOUT RECEIVED! (Request #{pid})</b>\n"
                            f"━━━━━━━━━━━━━━━━━━━\n"
                            f"💰 <b>Amount Paid:</b> <code>₹{amt:.2f}</code>\n"
                            f"🔖 <b>UTR / Ref:</b> <code>{html.escape(utr)}</code>\n"
                            f"✅ <b>Status:</b> <code>PAID</code>"
                        ),
                        parse_mode="HTML"
                    )
                except Exception as e:
                    logging.warning(f"Could not send payout proof to child admin: {e}")

    # ---------------- BROWSE SERVICES, CHEAP HUB & GUIDED ORDER ----------------
    def build_platforms_kb():
        platforms = execute_db("SELECT DISTINCT platform FROM managed_services WHERE disabled=0 ORDER BY platform ASC", fetch_all=True) or []
        kb = InlineKeyboardMarkup(row_width=2)
        kb.row(InlineKeyboardButton("🔥 Cheap Services (Ultra Low Price) 💸", callback_data="cheap_hub"))
        btns = [InlineKeyboardButton(f"{p[0]}", callback_data=f"plt_{idx}") for idx, p in enumerate(platforms)]
        if btns:
            kb.add(*btns)
        return kb, len(platforms) > 0

    @bot_obj.message_handler(func=lambda m: m.text == "🛒 Browse Services 🚀")
    def h_browse(m):
        if is_banned(child_id, m.from_user.id):
            return bot_obj.send_message(m.chat.id, "🚫 You are banned.")
        pop_state(child_id, m.from_user.id)
        kb, has_platforms = build_platforms_kb()
        if not has_platforms:
            return bot_obj.send_message(m.chat.id, "⚠️ No services loaded yet! Main Admin needs to run Smart Sync.")
        bot_obj.send_message(m.chat.id, "🛒 <b>CHOOSE YOUR PLATFORM OR CHEAP HUB:</b> 🌐✨", parse_mode="HTML", reply_markup=kb)

    @bot_obj.callback_query_handler(func=lambda c: c.data == "back_platforms")
    def h_back_platforms(c):
        bot_obj.answer_callback_query(c.id)
        kb, _ = build_platforms_kb()
        safe_edit(bot_obj, "🛒 <b>CHOOSE YOUR PLATFORM OR CHEAP HUB:</b> 🌐✨", c.message.chat.id, c.message.message_id, reply_markup=kb)

    @bot_obj.callback_query_handler(func=lambda c: c.data == "cheap_hub")
    def h_cheap_hub(c):
        bot_obj.answer_callback_query(c.id)
        platforms = execute_db(
            "SELECT DISTINCT platform FROM managed_services WHERE disabled=0 AND is_cheap=1 ORDER BY platform ASC",
            fetch_all=True
        ) or execute_db(
            "SELECT DISTINCT platform FROM managed_services WHERE disabled=0 ORDER BY platform ASC",
            fetch_all=True
        ) or []
        if not platforms:
            return bot_obj.answer_callback_query(c.id, "No cheap services available right now.", show_alert=True)
        kb = InlineKeyboardMarkup(row_width=2)
        btns = [InlineKeyboardButton(f"🔥 {p[0]}", callback_data=f"cplt_{idx}") for idx, p in enumerate(platforms)]
        kb.add(*btns)
        kb.row(InlineKeyboardButton("🔙 Back to Main Services", callback_data="back_platforms"))
        safe_edit(bot_obj, "🔥 <b>ULTRA CHEAP SERVICES HUB</b> 💸", c.message.chat.id, c.message.message_id, reply_markup=kb)

    @bot_obj.callback_query_handler(func=lambda c: c.data.startswith("cplt_"))
    def h_cheap_platform_services(c):
        try:
            p_idx = int(c.data.split("_")[1])
        except Exception:
            return bot_obj.answer_callback_query(c.id, "Invalid button.", show_alert=True)
        platforms = execute_db(
            "SELECT DISTINCT platform FROM managed_services WHERE disabled=0 AND is_cheap=1 ORDER BY platform ASC",
            fetch_all=True
        ) or execute_db(
            "SELECT DISTINCT platform FROM managed_services WHERE disabled=0 ORDER BY platform ASC",
            fetch_all=True
        ) or []
        if p_idx >= len(platforms):
            return bot_obj.answer_callback_query(c.id, "List updated. Please reopen Browse Services.", show_alert=True)
        bot_obj.answer_callback_query(c.id)
        platform_name = platforms[p_idx][0]
        svcs = execute_db(
            "SELECT service_id, name, rate, margin, avg_time FROM managed_services "
            "WHERE platform=? AND disabled=0 ORDER BY (rate * margin) ASC LIMIT 12",
            (platform_name,), fetch_all=True
        ) or []
        if not svcs:
            return bot_obj.answer_callback_query(c.id, "No services found for this platform.", show_alert=True)
        kb = InlineKeyboardMarkup(row_width=1)
        for s in svcs:
            _, disp_price = calc_service_prices(s[2], s[3], child_id)
            dot, _, _ = get_service_health_and_speed(s[1], s[4])
            kb.add(InlineKeyboardButton(f"{dot} ₹{disp_price:.2f}/1K | {clean_service_name(s[1], 23)}", callback_data=f"ccard_{s[0]}_{p_idx}"))
        kb.add(InlineKeyboardButton("🔙 Back to Cheap Platforms", callback_data="cheap_hub"))
        safe_edit(bot_obj, f"🔥 <b>CHEAPEST {html.escape(platform_name.upper())} SERVICES</b> 💸", c.message.chat.id, c.message.message_id, reply_markup=kb)

    @bot_obj.callback_query_handler(func=lambda c: c.data.startswith("ccard_"))
    def h_cheap_card_view(c):
        try:
            _, sid, p_idx = c.data.split("_")
            sid = int(sid)
        except Exception:
            return bot_obj.answer_callback_query(c.id, "Invalid service button.", show_alert=True)
        svc = execute_db(
            "SELECT service_id, platform, name, rate, min_qty, max_qty, avg_time, margin, category "
            "FROM managed_services WHERE service_id=? AND disabled=0",
            (sid,), fetch=True
        )
        if not svc:
            return bot_obj.answer_callback_query(c.id, "Service unavailable. Please refresh.", show_alert=True)
        bot_obj.answer_callback_query(c.id)
        _, final_price = calc_service_prices(svc[3], svc[7], child_id)
        _, speed_bar, health_txt = get_service_health_and_speed(svc[2], svc[6])
        kb = InlineKeyboardMarkup(row_width=1).add(
            InlineKeyboardButton("🚀 Order This Cheap Service Now", callback_data=f"buy_{svc[0]}"),
            InlineKeyboardButton("🔙 Back to Cheap List", callback_data=f"cplt_{p_idx}")
        )
        msg = (
            f"🔥 <b>ULTRA CHEAP SERVICE CARD</b> 📋\n"
            f"📌 <b>Full Name:</b> {html.escape(svc[2])}\n"
            f"💰 <b>Price:</b> <code>₹{final_price:.2f}</code> per 1,000\n"
            f"📊 <b>Limits:</b> Min <code>{svc[4]:,}</code> — Max <code>{svc[5]:,}</code>\n"
            f"🩺 <b>Health:</b> <code>{html.escape(health_txt)}</code>\n"
            f"⏱️ <code>{html.escape(speed_bar)}</code>"
        )
        safe_edit(bot_obj, msg, c.message.chat.id, c.message.message_id, reply_markup=kb)

    @bot_obj.callback_query_handler(func=lambda c: c.data.startswith("plt_"))
    def h_platform_view(c):
        try:
            idx = int(c.data.split("_")[1])
        except Exception:
            return bot_obj.answer_callback_query(c.id, "Invalid platform button.", show_alert=True)
        platforms = execute_db("SELECT DISTINCT platform FROM managed_services WHERE disabled=0 ORDER BY platform ASC", fetch_all=True) or []
        if idx >= len(platforms):
            return bot_obj.answer_callback_query(c.id, "Platform list updated. Reopen Browse Services.", show_alert=True)
        platform_name = platforms[idx][0]
        cats = execute_db("SELECT DISTINCT category FROM managed_services WHERE platform=? AND disabled=0", (platform_name,), fetch_all=True) or []
        if not cats:
            return bot_obj.answer_callback_query(c.id, "No categories available.", show_alert=True)
        bot_obj.answer_callback_query(c.id)
        kb = InlineKeyboardMarkup(row_width=1)
        for c_idx, cat in enumerate(cats):
            short_cat = cat[0][:38] + ".." if len(cat[0]) > 40 else cat[0]
            kb.add(InlineKeyboardButton(f"📁 {short_cat}", callback_data=f"cat_{idx}_{c_idx}"))
        kb.add(InlineKeyboardButton("🔙 Back to Platforms", callback_data="back_platforms"))
        safe_edit(bot_obj, f"📂 <b>{html.escape(platform_name.upper())} CATEGORIES</b> 🚀", c.message.chat.id, c.message.message_id, reply_markup=kb)

    @bot_obj.callback_query_handler(func=lambda c: c.data.startswith("cat_"))
    def h_category_services(c):
        try:
            _, p_idx, c_idx = map(int, c.data.split("_"))
        except Exception:
            return bot_obj.answer_callback_query(c.id, "Invalid category button.", show_alert=True)
        platforms = execute_db("SELECT DISTINCT platform FROM managed_services WHERE disabled=0 ORDER BY platform ASC", fetch_all=True) or []
        if p_idx >= len(platforms):
            return bot_obj.answer_callback_query(c.id, "Platform list updated. Reopen Browse Services.", show_alert=True)
        platform_name = platforms[p_idx][0]
        cats = execute_db("SELECT DISTINCT category FROM managed_services WHERE platform=? AND disabled=0", (platform_name,), fetch_all=True) or []
        if c_idx >= len(cats):
            return bot_obj.answer_callback_query(c.id, "Category list updated. Please go back.", show_alert=True)
        category_name = cats[c_idx][0]
        svcs = execute_db(
            "SELECT service_id, name, rate, margin, avg_time FROM managed_services "
            "WHERE platform=? AND category=? AND disabled=0 ORDER BY (rate * margin) ASC",
            (platform_name, category_name), fetch_all=True
        ) or []
        if not svcs:
            return bot_obj.answer_callback_query(c.id, "No services in this category.", show_alert=True)
        bot_obj.answer_callback_query(c.id)
        kb = InlineKeyboardMarkup(row_width=1)
        for s in svcs:
            _, disp_price = calc_service_prices(s[2], s[3], child_id)
            dot, _, _ = get_service_health_and_speed(s[1], s[4])
            kb.add(InlineKeyboardButton(f"{dot} ₹{disp_price:.2f}/1K | {clean_service_name(s[1], 23)}", callback_data=f"card_{s[0]}_{p_idx}_{c_idx}"))
        kb.add(InlineKeyboardButton(f"🔙 Back to {platform_name}", callback_data=f"plt_{p_idx}"))
        safe_edit(bot_obj, f"📂 <b>{html.escape(category_name.upper())}</b> 📊", c.message.chat.id, c.message.message_id, reply_markup=kb)

    @bot_obj.callback_query_handler(func=lambda c: c.data.startswith("card_"))
    def h_card_view(c):
        try:
            _, sid, p_idx, c_idx = c.data.split("_")
            sid = int(sid)
        except Exception:
            return bot_obj.answer_callback_query(c.id, "Invalid service button.", show_alert=True)
        svc = execute_db(
            "SELECT service_id, platform, name, rate, min_qty, max_qty, avg_time, margin "
            "FROM managed_services WHERE service_id=? AND disabled=0",
            (sid,), fetch=True
        )
        if not svc:
            return bot_obj.answer_callback_query(c.id, "Service unavailable. Please refresh.", show_alert=True)
        bot_obj.answer_callback_query(c.id)
        _, final_price = calc_service_prices(svc[3], svc[7], child_id)
        _, speed_bar, health_txt = get_service_health_and_speed(svc[2], svc[6])
        kb = InlineKeyboardMarkup(row_width=1).add(
            InlineKeyboardButton("🚀 Order This Service Now", callback_data=f"buy_{svc[0]}"),
            InlineKeyboardButton("🔙 Back to Services", callback_data=f"cat_{p_idx}_{c_idx}")
        )
        msg = (
            f"🏷️ <b>SERVICE DETAILS & HEALTH</b> 📋\n"
            f"📌 <b>Full Name:</b> {html.escape(svc[2])}\n"
            f"💰 <b>Price:</b> <code>₹{final_price:.2f}</code> per 1,000\n"
            f"📊 <b>Limits:</b> Min <code>{svc[4]:,}</code> — Max <code>{svc[5]:,}</code>\n"
            f"🩺 <b>Health:</b> <code>{html.escape(health_txt)}</code>\n"
            f"⏱️ <code>{html.escape(speed_bar)}</code>"
        )
        safe_edit(bot_obj, msg, c.message.chat.id, c.message.message_id, reply_markup=kb)

    @bot_obj.callback_query_handler(func=lambda c: c.data.startswith("buy_"))
    def h_buy_service(c):
        if is_banned(child_id, c.from_user.id):
            return bot_obj.answer_callback_query(c.id, "You are banned.", show_alert=True)
        try:
            sid = int(c.data.split("_")[1])
        except Exception:
            return bot_obj.answer_callback_query(c.id, "Invalid service.", show_alert=True)
        svc = execute_db(
            "SELECT platform, name, min_qty, max_qty, rate, margin FROM managed_services WHERE service_id=? AND disabled=0",
            (sid,), fetch=True
        )
        if not svc:
            return bot_obj.answer_callback_query(c.id, "Service no longer available.", show_alert=True)
        bot_obj.answer_callback_query(c.id)
        set_state(child_id, c.from_user.id, {"state": "get_link", "sid": sid})
        bot_obj.send_message(
            c.message.chat.id,
            f"🧭 <b>STEP 1 of 2: Send Target Link</b>\n"
            f"🌐 Platform: <b>{html.escape(svc[0])}</b>\n"
            f"📌 Service: {html.escape(clean_service_name(svc[1], 45))}",
            parse_mode="HTML", reply_markup=back_cancel_kb()
        )

    @bot_obj.message_handler(func=lambda m: get_state(child_id, m.from_user.id).get("state") == "get_link")
    def h_link_input(m):
        uid = m.from_user.id
        sid = get_state(child_id, uid)["sid"]
        svc = execute_db(
            "SELECT platform, name, min_qty, max_qty, rate, margin FROM managed_services WHERE service_id=? AND disabled=0",
            (sid,), fetch=True
        )
        if not svc:
            pop_state(child_id, uid)
            return bot_obj.send_message(m.chat.id, "❌ Service no longer available.", reply_markup=main_kb(uid))
        is_valid, result_or_err = validate_order_link(svc[0], m.text)
        if not is_valid:
            return bot_obj.send_message(m.chat.id, result_or_err, parse_mode="HTML", reply_markup=back_cancel_kb())
        _, unit_price = calc_service_prices(svc[4], svc[5], child_id)
        st = get_state(child_id, uid)
        st.update({"state": "get_qty", "link": result_or_err})
        set_state(child_id, uid, st)
        bot_obj.send_message(
            m.chat.id,
            f"✅ <b>Link Locked!</b> <code>{html.escape(result_or_err)}</code>\n"
            f"🧭 <b>STEP 2 of 2: Quantity</b> (Min <code>{svc[2]:,}</code> — Max <code>{svc[3]:,}</code>, Rate <code>₹{unit_price:.2f}/1K</code>)",
            parse_mode="HTML", reply_markup=back_cancel_kb(), disable_web_page_preview=True
        )

    @bot_obj.message_handler(func=lambda m: get_state(child_id, m.from_user.id).get("state") == "get_qty")
    def h_qty_input(m):
        uid = m.from_user.id
        st = get_state(child_id, uid)
        try:
            qty = int((m.text or "").strip().replace(",", ""))
        except Exception:
            return bot_obj.send_message(m.chat.id, "❌ Numbers only.", reply_markup=back_cancel_kb())

        svc = execute_db(
            "SELECT provider, provider_service_id, rate, margin, min_qty, max_qty, name, platform "
            "FROM managed_services WHERE service_id=? AND disabled=0",
            (st["sid"],), fetch=True
        )
        if not svc:
            pop_state(child_id, uid)
            return bot_obj.send_message(m.chat.id, "❌ Service unavailable.", reply_markup=main_kb(uid))
        if qty < svc[4] or qty > svc[5]:
            return bot_obj.send_message(
                m.chat.id,
                f"🚫 Range: <code>{svc[4]:,}</code> — <code>{svc[5]:,}</code>",
                parse_mode="HTML", reply_markup=back_cancel_kb()
            )

        floor_per_1k, disp_per_1k = calc_service_prices(svc[2], svc[3], child_id)
        base_cost = (qty / 1000.0) * float(svc[2])
        floor_cost = (qty / 1000.0) * floor_per_1k
        customer_cost = (qty / 1000.0) * disp_per_1k
        child_earning = max(0.0, customer_cost - floor_cost) if child_id != 0 else 0.0
        main_profit = max(0.0, floor_cost - base_cost)

        u_row = execute_db("SELECT balance FROM users WHERE child_id=? AND user_id=?", (child_id, uid), fetch=True)
        u_bal = u_row[0] if u_row else 0.0
        if u_bal < customer_cost:
            pop_state(child_id, uid)
            return bot_obj.send_message(
                m.chat.id,
                f"❌ Insufficient balance. Need <code>₹{customer_cost - u_bal:.2f}</code> more.",
                parse_mode="HTML", reply_markup=main_kb(uid)
            )

        # Hold balance & queue in pending_orders
        execute_db(
            "UPDATE users SET balance=balance-?, total_spent=total_spent+? WHERE child_id=? AND user_id=?",
            (customer_cost, customer_cost, child_id, uid)
        )
        temp_id = allocate_temp_order_id()
        execute_db(
            """INSERT INTO pending_orders
            (temp_id, child_id, user_id, first_name, service_id, provider, provider_service_id,
             platform, service_name, link, quantity, cost, floor_cost, child_earning, profit, status)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'PENDING')""",
            (temp_id, child_id, uid, m.from_user.first_name or "User", st["sid"], svc[0], svc[1],
             svc[7], svc[6], st["link"], qty, customer_cost, floor_cost, child_earning, main_profit)
        )

        bot_obj.send_message(
            m.chat.id,
            f"⏳ <b>ORDER QUEUED FOR CONFIRMATION!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"🔖 <b>Temp Order ID:</b> <code>TEMP-{temp_id}</code>\n"
            f"🌐 <b>Platform:</b> {html.escape(svc[7])}\n"
            f"📌 <b>Service:</b> {html.escape(clean_service_name(svc[6], 38))}\n"
            f"🔗 <b>Link:</b> <code>{html.escape(st['link'])}</code>\n"
            f"🔢 <b>Quantity:</b> <code>{qty:,}</code>\n"
            f"💰 <b>Amount Held:</b> <code>₹{customer_cost:.2f}</code>",
            parse_mode="HTML", reply_markup=main_kb(uid), disable_web_page_preview=True
        )

        main_bot = get_bot_instance(0)
        if main_bot:
            panel_tag = "Main" if child_id == 0 else f"Child #{child_id}"
            kb = InlineKeyboardMarkup(row_width=2).add(
                InlineKeyboardButton("✅ Approve", callback_data=f"pord_ap_{temp_id}"),
                InlineKeyboardButton("❌ Reject", callback_data=f"pord_rj_{temp_id}")
            )
            try:
                main_bot.send_message(
                    ADMIN_ID,
                    f"🆕 <b>PENDING ORDER TEMP-{temp_id} ({panel_tag})</b>\n"
                    f"👤 User: <code>{uid}</code> | {html.escape(svc[7])}\n"
                    f"📌 {html.escape(clean_service_name(svc[6], 35))}\n"
                    f"🔗 <code>{html.escape(st['link'])}</code>\n"
                    f"🔢 Qty: <code>{qty:,}</code> | 💰 Paid: <code>₹{customer_cost:.2f}</code> (Floor: <code>₹{floor_cost:.2f}</code>)",
                    parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True
                )
            except Exception:
                pass
        pop_state(child_id, uid)

    # ===================================================================================
    # 7. CHILD PANEL ADMIN MENUS (ONLY ON CHILD BOTS)
    # ===================================================================================
    if not is_main:
        @bot_obj.message_handler(func=lambda m: m.text == "📈 Panel: My Margin" and m.from_user.id == get_admin_id())
        def h_child_margin_menu(m):
            cfg = get_child_config(child_id)
            cur = cfg["margin_pct"] if cfg else 0.0
            set_state(child_id, m.from_user.id, {"state": "wait_child_margin"})
            bot_obj.send_message(
                m.chat.id,
                f"📈 <b>SET YOUR CHILD PANEL MARGIN %</b>\n"
                f"Current: <code>{cur:.1f}%</code>\n"
                f"<i>This is added on top of the main panel price. Enter a number >= 0 (e.g. 0, 10, 25):</i>",
                parse_mode="HTML", reply_markup=back_cancel_kb()
            )

        @bot_obj.message_handler(func=lambda m: get_state(child_id, m.from_user.id).get("state") == "wait_child_margin" and m.from_user.id == get_admin_id())
        def h_child_margin_save(m):
            try:
                pct = max(0.0, float((m.text or "").strip()))
            except Exception:
                return bot_obj.send_message(m.chat.id, "❌ Numbers only.", reply_markup=back_cancel_kb())
            execute_db("UPDATE child_panels SET margin_pct=? WHERE child_id=?", (pct, child_id))
            pop_state(child_id, m.from_user.id)
            bot_obj.send_message(
                m.chat.id,
                f"✅ <b>Margin updated to {pct:.1f}%!</b>",
                parse_mode="HTML", reply_markup=main_kb(m.from_user.id)
            )

        @bot_obj.message_handler(func=lambda m: m.text == "💸 Panel: Payouts" and m.from_user.id == get_admin_id())
        def h_child_payouts(m):
            cfg = get_child_config(child_id)
            earned, paid, pending, avail = get_child_payout_summary(child_id)
            upi_txt = html.escape(cfg["payout_upi"]) if cfg and cfg["payout_upi"] else "Not set"
            qr_txt = "✅ Uploaded" if cfg and cfg["payout_qr_file_id"] else "Not set"

            kb = InlineKeyboardMarkup(row_width=2)
            kb.add(
                InlineKeyboardButton("🏦 Set / Change UPI", callback_data="cpay_upi"),
                InlineKeyboardButton("🖼️ Upload / Change QR", callback_data="cpay_qr")
            )
            kb.row(InlineKeyboardButton(f"🔔 Request Payout (Min ₹{MIN_PAYOUT:.0f})", callback_data="cpay_req"))

            msg = (
                f"💸 <b>PAYOUTS & EARNINGS</b>\n"
                f"━━━━━━━━━━━━━━━━━━━\n"
                f"📈 <b>Total Margin Earned:</b> <code>₹{earned:.2f}</code>\n"
                f"✅ <b>Already Paid Out:</b> <code>₹{paid:.2f}</code>\n"
                f"⏳ <b>Pending Request:</b> <code>₹{pending:.2f}</code>\n"
                f"💰 <b>Available to Withdraw:</b> <code>₹{avail:.2f}</code>\n"
                f"━━━━━━━━━━━━━━━━━━━\n"
                f"🏦 <b>UPI ID:</b> <code>{upi_txt}</code>\n"
                f"🖼️ <b>QR Code:</b> {qr_txt}\n"
                f"⏱️ <i>Cooldown: 1 request per 24h | Min: ₹{MIN_PAYOUT:.0f}</i>"
            )
            bot_obj.send_message(m.chat.id, msg, parse_mode="HTML", reply_markup=kb)

        @bot_obj.callback_query_handler(func=lambda c: c.data.startswith("cpay_") and c.from_user.id == get_admin_id())
        def h_child_payout_cb(c):
            if c.data == "cpay_upi":
                bot_obj.answer_callback_query(c.id)
                set_state(child_id, c.from_user.id, {"state": "wait_child_upi"})
                bot_obj.send_message(c.message.chat.id, "🏦 <b>Send your Payout UPI ID (e.g. name@fam):</b>", parse_mode="HTML", reply_markup=back_cancel_kb())
            elif c.data == "cpay_qr":
                bot_obj.answer_callback_query(c.id)
                set_state(child_id, c.from_user.id, {"state": "wait_child_qr"})
                bot_obj.send_message(c.message.chat.id, "🖼️ <b>Send your Payout QR Code image photo:</b>", parse_mode="HTML", reply_markup=back_cancel_kb())
            elif c.data == "cpay_req":
                cfg = get_child_config(child_id)
                earned, paid, pending, avail = get_child_payout_summary(child_id)
                if not cfg or (not cfg["payout_upi"] and not cfg["payout_qr_file_id"]):
                    return bot_obj.answer_callback_query(c.id, "Set your UPI ID or QR Code first!", show_alert=True)
                if avail < MIN_PAYOUT:
                    return bot_obj.answer_callback_query(
                        c.id,
                        f"Minimum payout is ₹{MIN_PAYOUT:.0f}. You have ₹{avail:.2f} available.",
                        show_alert=True
                    )
                now = time.time()
                elapsed = now - float(cfg.get("last_payout_ping") or 0.0)
                if elapsed < PAYOUT_COOLDOWN_SEC:
                    rem_h = int((PAYOUT_COOLDOWN_SEC - elapsed) // 3600)
                    rem_m = int(((PAYOUT_COOLDOWN_SEC - elapsed) % 3600) // 60)
                    return bot_obj.answer_callback_query(
                        c.id,
                        f"Cooldown active! Try again in {rem_h}h {rem_m}m.",
                        show_alert=True
                    )
                bot_obj.answer_callback_query(c.id, "Payout request sent!")
                # Snapshot UPI/QR at request time
                pid = execute_db(
                    "INSERT INTO payout_requests (child_id, amount, upi_id, qr_file_id, status) VALUES (?,?,?,?,'PENDING')",
                    (child_id, avail, cfg["payout_upi"], cfg["payout_qr_file_id"]), return_id=True
                )
                execute_db("UPDATE child_panels SET last_payout_ping=? WHERE child_id=?", (now, child_id))
                bot_obj.send_message(
                    c.message.chat.id,
                    f"✅ <b>Payout Request #{pid} Sent!</b>\n💰 Amount: <code>₹{avail:.2f}</code>\nMain Admin has been notified.",
                    parse_mode="HTML"
                )
                main_bot = get_bot_instance(0)
                if main_bot:
                    kb = InlineKeyboardMarkup(row_width=2).add(
                        InlineKeyboardButton("✅ Pay & Send Proof", callback_data=f"mpay_ap_{pid}"),
                        InlineKeyboardButton("❌ Reject", callback_data=f"mpay_rj_{pid}")
                    )
                    caption = (
                        f"💸 <b>NEW CHILD PAYOUT REQUEST #{pid}</b>\n"
                        f"━━━━━━━━━━━━━━━━━━━\n"
                        f"🏷️ <b>Panel:</b> {html.escape(cfg['panel_name'])} (Child #{child_id})\n"
                        f"💰 <b>Amount:</b> <code>₹{avail:.2f}</code>\n"
                        f"🏦 <b>UPI ID:</b> <code>{html.escape(cfg['payout_upi'] or 'Not set')}</code>"
                    )
                    try:
                        if cfg["payout_qr_file_id"]:
                            # Note: file_id is per-bot, so send details text via main bot
                            main_bot.send_message(ADMIN_ID, caption + "\n<i>(QR stored on child bot — check UPI ID above or ask child admin)</i>", parse_mode="HTML", reply_markup=kb)
                        else:
                            main_bot.send_message(ADMIN_ID, caption, parse_mode="HTML", reply_markup=kb)
                    except Exception:
                        pass

        @bot_obj.message_handler(func=lambda m: get_state(child_id, m.from_user.id).get("state") == "wait_child_upi" and m.from_user.id == get_admin_id())
        def h_child_upi_save(m):
            upi = (m.text or "").strip()
            if "@" not in upi or len(upi) < 5:
                return bot_obj.send_message(m.chat.id, "❌ Invalid UPI ID format (must contain @).", reply_markup=back_cancel_kb())
            execute_db("UPDATE child_panels SET payout_upi=? WHERE child_id=?", (upi, child_id))
            pop_state(child_id, m.from_user.id)
            bot_obj.send_message(m.chat.id, f"✅ <b>Payout UPI saved:</b> <code>{html.escape(upi)}</code>", parse_mode="HTML", reply_markup=main_kb(m.from_user.id))

        @bot_obj.message_handler(func=lambda m: m.text == "📊 Panel: My Stats" and m.from_user.id == get_admin_id())
        def h_child_stats(m):
            u_cnt = execute_db("SELECT COUNT(*) FROM users WHERE child_id=?", (child_id,), fetch=True)[0]
            deps = execute_db("SELECT COALESCE(SUM(amount), 0.0) FROM transactions WHERE child_id=? AND status='APPROVED'", (child_id,), fetch=True)[0]
            ord_cnt = execute_db("SELECT COUNT(*) FROM orders WHERE child_id=?", (child_id,), fetch=True)[0]
            earned, paid, pending, avail = get_child_payout_summary(child_id)
            msg = (
                f"📊 <b>CHILD PANEL STATS</b>\n"
                f"━━━━━━━━━━━━━━━━━━━\n"
                f"👥 <b>Users:</b> <code>{u_cnt}</code>\n"
                f"💳 <b>Total Deposits:</b> <code>₹{deps:.2f}</code>\n"
                f"📦 <b>Approved Orders:</b> <code>{ord_cnt}</code>\n"
                f"📈 <b>Total Margin Earned:</b> <code>₹{earned:.2f}</code>\n"
                f"💰 <b>Available Payout:</b> <code>₹{avail:.2f}</code>"
            )
            bot_obj.send_message(m.chat.id, msg, parse_mode="HTML")

        @bot_obj.message_handler(func=lambda m: m.text == "🎫 Panel: Tickets" and m.from_user.id == get_admin_id())
        def h_child_tickets(m):
            tickets = execute_db("SELECT ticket_id, user_id, message FROM tickets WHERE child_id=? AND status='OPEN' LIMIT 5", (child_id,), fetch_all=True) or []
            if not tickets:
                return bot_obj.send_message(m.chat.id, "✅ No open tickets.")
            for t in tickets:
                bot_obj.send_message(m.chat.id, f"🎫 <b>Ticket #{t[0]}</b>\nUser: <code>{t[1]}</code>\n💬 {html.escape(t[2] or '')}", parse_mode="HTML")

        @bot_obj.message_handler(func=lambda m: m.text == "📢 Panel: Broadcast" and m.from_user.id == get_admin_id())
        def h_child_bcast_prompt(m):
            set_state(child_id, m.from_user.id, {"state": "wait_broadcast"})
            bot_obj.send_message(m.chat.id, "📢 <b>Enter broadcast message for your panel users:</b>", parse_mode="HTML", reply_markup=back_cancel_kb())

        @bot_obj.message_handler(func=lambda m: get_state(child_id, m.from_user.id).get("state") == "wait_broadcast" and m.from_user.id == get_admin_id())
        def h_child_bcast_send(m):
            users = execute_db("SELECT user_id FROM users WHERE child_id=? AND is_banned=0", (child_id,), fetch_all=True) or []
            sent = 0
            for (u_id,) in users:
                try:
                    bot_obj.send_message(u_id, f"📢 <b>ANNOUNCEMENT:</b>\n\n{m.text}", parse_mode="HTML")
                    sent += 1
                    time.sleep(0.04)
                except Exception:
                    pass
            pop_state(child_id, m.from_user.id)
            bot_obj.send_message(m.chat.id, f"✅ Broadcast sent to {sent} users.", parse_mode="HTML", reply_markup=main_kb(m.from_user.id))

    # ===================================================================================
    # 8. MAIN ADMIN MENUS (ONLY ON MAIN BOT)
    # ===================================================================================
    if is_main:
        @bot_obj.callback_query_handler(func=lambda c: c.data.startswith(("ap_", "rj_")))
        def h_admin_deposit_approval(c):
            if c.from_user.id != ADMIN_ID:
                return
            bot_obj.answer_callback_query(c.id)
            p = c.data.split("_")
            action, tx, cid, uid = p[0], int(p[1]), int(p[2]), int(p[3])
            tx_row = execute_db("SELECT status FROM transactions WHERE tx_id=?", (tx,), fetch=True)
            if not tx_row or tx_row[0] != 'PENDING':
                return safe_edit(bot_obj, f"⚠️ <b>TXN-{tx} Already Processed</b>", c.message.chat.id, c.message.message_id)
            if action == "ap":
                amt = float(p[4])
                credit_deposit(tx, cid, uid, amt, method="Admin Manual UPI")
                try:
                    bot_obj.edit_message_caption(f"✅ <b>APPROVED TXN-{tx}</b> | ₹{amt:.2f}", c.message.chat.id, c.message.message_id, parse_mode="HTML")
                except Exception:
                    safe_edit(bot_obj, f"✅ <b>APPROVED TXN-{tx}</b> | ₹{amt:.2f}", c.message.chat.id, c.message.message_id)
            else:
                execute_db("UPDATE transactions SET status='REJECTED' WHERE tx_id=?", (tx,))
                try:
                    bot_obj.edit_message_caption(f"❌ <b>REJECTED TXN-{tx}</b>", c.message.chat.id, c.message.message_id, parse_mode="HTML")
                except Exception:
                    safe_edit(bot_obj, f"❌ <b>REJECTED TXN-{tx}</b>", c.message.chat.id, c.message.message_id)
                tb = get_bot_instance(cid)
                if tb:
                    try:
                        tb.send_message(uid, "❌ <b>DEPOSIT REJECTED!</b> Contact Support if needed.", parse_mode="HTML")
                    except Exception:
                        pass

        @bot_obj.message_handler(func=lambda m: m.text == "📋 Admin: Pending Orders" and m.from_user.id == ADMIN_ID)
        def h_admin_pending_orders(m):
            rows = execute_db(
                "SELECT temp_id, child_id, user_id, platform, service_name, link, quantity, cost, floor_cost "
                "FROM pending_orders WHERE status='PENDING' ORDER BY temp_id ASC LIMIT 15",
                fetch_all=True
            ) or []
            if not rows:
                reset_temp_order_sequence_if_empty()
                return bot_obj.send_message(ADMIN_ID, "✅ <b>Pending Orders Queue is Empty!</b> Temp ID counter reset to <code>TEMP-1</code>.", parse_mode="HTML")

            kb_all = InlineKeyboardMarkup().add(InlineKeyboardButton("⚡ Approve All Pending", callback_data="pord_all"))
            bot_obj.send_message(ADMIN_ID, f"📋 <b>PENDING ORDERS ({len(rows)} shown):</b>", parse_mode="HTML", reply_markup=kb_all)
            for tid, cid, uid, plat, sname, link, qty, cost, floor_cost in rows:
                tag = "Main" if cid == 0 else f"Child #{cid}"
                kb = InlineKeyboardMarkup(row_width=2).add(
                    InlineKeyboardButton("✅ Approve", callback_data=f"pord_ap_{tid}"),
                    InlineKeyboardButton("❌ Reject", callback_data=f"pord_rj_{tid}")
                )
                msg = (
                    f"🔖 <b>TEMP-{tid}</b> ({tag}) | User <code>{uid}</code>\n"
                    f"🌐 {html.escape(plat)} | {html.escape(clean_service_name(sname, 35))}\n"
                    f"🔗 <code>{html.escape(link)}</code>\n"
                    f"🔢 Qty: <code>{qty:,}</code> | 💰 Paid: <code>₹{cost:.2f}</code> (Floor: <code>₹{floor_cost:.2f}</code>)"
                )
                bot_obj.send_message(ADMIN_ID, msg, parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True)

        @bot_obj.callback_query_handler(func=lambda c: c.data.startswith("pord_"))
        def h_pending_order_callbacks(c):
            if c.from_user.id != ADMIN_ID:
                return
            if c.data == "pord_all":
                bot_obj.answer_callback_query(c.id, "Approving all in background...")
                safe_edit(bot_obj, "⏳ <i>Dispatching all pending orders...</i>", c.message.chat.id, c.message.message_id)

                def _run_all():
                    rows = execute_db("SELECT temp_id FROM pending_orders WHERE status='PENDING' ORDER BY temp_id ASC", fetch_all=True) or []
                    ok, fail = 0, 0
                    for (tid,) in rows:
                        success, _ = _dispatch_pending_order(tid)
                        if success:
                            ok += 1
                        else:
                            fail += 1
                        time.sleep(0.25)
                    reset_temp_order_sequence_if_empty()
                    bot_obj.send_message(ADMIN_ID, f"⚡ <b>Approve All Finished:</b> ✅ {ok} dispatched | ❌ {fail} failed.", parse_mode="HTML")

                threading.Thread(target=_run_all, daemon=True).start()
                return

            bot_obj.answer_callback_query(c.id)
            parts = c.data.split("_")
            action, tid = parts[1], int(parts[2])
            if action == "ap":
                success, info = _dispatch_pending_order(tid)
                if success:
                    safe_edit(bot_obj, f"✅ <b>TEMP-{tid} Approved</b> → Order ID <code>{html.escape(info)}</code>", c.message.chat.id, c.message.message_id)
                else:
                    safe_edit(bot_obj, f"⚠️ <b>TEMP-{tid} Failed:</b> <code>{html.escape(info)}</code>", c.message.chat.id, c.message.message_id)
            elif action == "rj":
                if _reject_pending_order(tid):
                    safe_edit(bot_obj, f"❌ <b>TEMP-{tid} Rejected & Refunded.</b>", c.message.chat.id, c.message.message_id)

        # ---- ADMIN: CHILD PANELS ----
        @bot_obj.message_handler(func=lambda m: m.text == "🌐 Admin: Child Panels" and m.from_user.id == ADMIN_ID)
        def h_admin_child_panels(m):
            rows = execute_db(
                "SELECT child_id, panel_name, admin_id, margin_pct, is_active FROM child_panels ORDER BY child_id ASC",
                fetch_all=True
            ) or []
            kb = InlineKeyboardMarkup(row_width=1)
            kb.add(InlineKeyboardButton("➕ Add New Child Panel", callback_data="cpadm_add"))
            txt = "🌐 <b>CHILD PANELS MANAGER</b>\n━━━━━━━━━━━━━━━━━━━\n"
            if not rows:
                txt += "<i>No child panels added yet.</i>"
            else:
                for cid, name, aid, mpct, active in rows:
                    status = "🟢 Active" if active else "🔴 Off"
                    _, _, _, avail = get_child_payout_summary(cid)
                    txt += f"• <b>#{cid} {html.escape(name)}</b> | Admin: <code>{aid}</code> | Margin: <code>{mpct:.1f}%</code> | Payout Due: <code>₹{avail:.2f}</code> | {status}\n"
            bot_obj.send_message(ADMIN_ID, txt, parse_mode="HTML", reply_markup=kb)

        @bot_obj.callback_query_handler(func=lambda c: c.data == "cpadm_add" and c.from_user.id == ADMIN_ID)
        def h_cpadm_add_start(c):
            bot_obj.answer_callback_query(c.id)
            set_state(0, ADMIN_ID, {"state": "wait_new_child_token"})
            bot_obj.send_message(
                ADMIN_ID,
                "🤖 <b>STEP 1/3: Send the Child Bot Token</b> (from @BotFather):",
                parse_mode="HTML", reply_markup=back_cancel_kb()
            )

        @bot_obj.message_handler(func=lambda m: get_state(0, ADMIN_ID).get("state") == "wait_new_child_token" and m.from_user.id == ADMIN_ID)
        def h_cpadm_token(m):
            tok = (m.text or "").strip()
            if ":" not in tok or len(tok) < 25:
                return bot_obj.send_message(ADMIN_ID, "❌ Invalid bot token format.", reply_markup=back_cancel_kb())
            set_state(0, ADMIN_ID, {"state": "wait_new_child_admin", "token": tok})
            bot_obj.send_message(ADMIN_ID, "👤 <b>STEP 2/3: Send the Child Admin's Telegram User ID</b> (numbers only):", parse_mode="HTML", reply_markup=back_cancel_kb())

        @bot_obj.message_handler(func=lambda m: get_state(0, ADMIN_ID).get("state") == "wait_new_child_admin" and m.from_user.id == ADMIN_ID)
        def h_cpadm_admin(m):
            try:
                aid = int((m.text or "").strip())
            except Exception:
                return bot_obj.send_message(ADMIN_ID, "❌ Numbers only.", reply_markup=back_cancel_kb())
            st = get_state(0, ADMIN_ID)
            st.update({"state": "wait_new_child_name", "admin_id": aid})
            set_state(0, ADMIN_ID, st)
            bot_obj.send_message(ADMIN_ID, "🏷️ <b>STEP 3/3: Send a Name for this Child Panel</b> (e.g. Rahi Reseller):", parse_mode="HTML", reply_markup=back_cancel_kb())

        @bot_obj.message_handler(func=lambda m: get_state(0, ADMIN_ID).get("state") == "wait_new_child_name" and m.from_user.id == ADMIN_ID)
        def h_cpadm_name(m):
            st = get_state(0, ADMIN_ID)
            name = (m.text or "Child Panel").strip()[:40]
            cid = execute_db(
                "INSERT INTO child_panels (panel_name, bot_token, admin_id, margin_pct, is_active) VALUES (?,?,?,0.0,1)",
                (name, st["token"], st["admin_id"]), return_id=True
            )
            pop_state(0, ADMIN_ID)
            if not cid:
                return bot_obj.send_message(ADMIN_ID, "❌ Failed to add child panel (token may already exist).", reply_markup=main_kb(ADMIN_ID))
            start_child_bot_thread(cid)
            bot_obj.send_message(
                ADMIN_ID,
                f"✅ <b>Child Panel #{cid} ({html.escape(name)}) Launched!</b>\n"
                f"👤 Child Admin: <code>{st['admin_id']}</code>\n"
                f"📈 Default Margin: <code>0.0%</code> (child admin can change anytime)",
                parse_mode="HTML", reply_markup=main_kb(ADMIN_ID)
            )

        # ---- ADMIN: CHILD PAYOUTS ----
        @bot_obj.message_handler(func=lambda m: m.text == "💸 Admin: Child Payouts" and m.from_user.id == ADMIN_ID)
        def h_admin_child_payouts(m):
            rows = execute_db(
                "SELECT payout_id, child_id, amount, upi_id, requested_at FROM payout_requests WHERE status='PENDING' ORDER BY payout_id ASC",
                fetch_all=True
            ) or []
            if not rows:
                return bot_obj.send_message(ADMIN_ID, "✅ <b>No pending child payout requests!</b>", parse_mode="HTML")
            for pid, cid, amt, upi, req_at in rows:
                kb = InlineKeyboardMarkup(row_width=2).add(
                    InlineKeyboardButton("✅ Pay & Send Proof", callback_data=f"mpay_ap_{pid}"),
                    InlineKeyboardButton("❌ Reject", callback_data=f"mpay_rj_{pid}")
                )
                bot_obj.send_message(
                    ADMIN_ID,
                    f"💸 <b>PAYOUT #{pid}</b> | Child #{cid}\n"
                    f"💰 <b>Amount:</b> <code>₹{amt:.2f}</code>\n"
                    f"🏦 <b>UPI:</b> <code>{html.escape(upi or 'Not set')}</code>\n"
                    f"🕒 <code>{req_at}</code>",
                    parse_mode="HTML", reply_markup=kb
                )

        @bot_obj.callback_query_handler(func=lambda c: c.data.startswith("mpay_") and c.from_user.id == ADMIN_ID)
        def h_main_payout_cb(c):
            parts = c.data.split("_")
            action, pid = parts[1], int(parts[2])
            row = execute_db("SELECT child_id, amount, status FROM payout_requests WHERE payout_id=?", (pid,), fetch=True)
            if not row or row[2] != 'PENDING':
                return bot_obj.answer_callback_query(c.id, "Already processed.", show_alert=True)
            bot_obj.answer_callback_query(c.id)
            if action == "ap":
                set_state(0, ADMIN_ID, {"state": "wait_payout_utr", "payout_id": pid})
                bot_obj.send_message(ADMIN_ID, f"🔖 <b>Payout #{pid} (₹{row[1]:.2f}):</b>\nSend the <b>UTR / Reference ID</b> first:", parse_mode="HTML", reply_markup=back_cancel_kb())
            elif action == "rj":
                execute_db("UPDATE payout_requests SET status='REJECTED' WHERE payout_id=?", (pid,))
                safe_edit(bot_obj, f"❌ <b>Payout #{pid} Rejected.</b> Balance remains available to child.", c.message.chat.id, c.message.message_id)
                c_cfg = get_child_config(row[0])
                c_bot = get_bot_instance(row[0])
                if c_cfg and c_bot:
                    try:
                        c_bot.send_message(c_cfg["admin_id"], f"❌ <b>Payout Request #{pid} Rejected.</b> Contact Main Admin for details.", parse_mode="HTML")
                    except Exception:
                        pass

        @bot_obj.message_handler(func=lambda m: get_state(0, ADMIN_ID).get("state") == "wait_payout_utr" and m.from_user.id == ADMIN_ID)
        def h_main_payout_utr(m):
            utr = (m.text or "").strip()
            if len(utr) < 4:
                return bot_obj.send_message(ADMIN_ID, "❌ Enter a valid UTR/Ref ID.", reply_markup=back_cancel_kb())
            st = get_state(0, ADMIN_ID)
            st.update({"state": "wait_payout_proof_ss", "utr": utr})
            set_state(0, ADMIN_ID, st)
            bot_obj.send_message(ADMIN_ID, "📸 Now upload the <b>payment screenshot</b> to send proof to the child admin:", parse_mode="HTML", reply_markup=back_cancel_kb())

        # ---- ADMIN: STATS, USERS, SYNC, MARGIN, BROADCAST, TICKETS, BACKUP/RESTORE ----
        @bot_obj.message_handler(func=lambda m: (m.text == "📊 Admin: Stats" or m.text == "/stats") and m.from_user.id == ADMIN_ID)
        def h_admin_stats(m):
            profit_row = execute_db("SELECT SUM(profit) FROM orders WHERE date(placed_time) = date('now') AND status NOT IN ('Canceled', 'Partial', 'Refunded')", fetch=True)
            profit_today = profit_row[0] if profit_row and profit_row[0] else 0.0
            active_users = execute_db("SELECT COUNT(*) FROM users WHERE is_banned=0", fetch=True)[0]
            wallet_funds = execute_db("SELECT COALESCE(SUM(balance), 0.0) FROM users", fetch=True)[0]
            orders_today = execute_db("SELECT COUNT(*) FROM orders WHERE date(placed_time) = date('now')", fetch=True)[0]
            pending_q = execute_db("SELECT COUNT(*) FROM pending_orders WHERE status='PENDING'", fetch=True)[0]
            child_cnt = execute_db("SELECT COUNT(*) FROM child_panels WHERE is_active=1", fetch=True)[0]
            cheap_count = execute_db("SELECT COUNT(*) FROM managed_services WHERE is_cheap=1 AND disabled=0", fetch=True)[0]
            msg = (
                f"📊 <b>ADMIN ANALYTICS DASHBOARD</b> 📊\n"
                f"━━━━━━━━━━━━━━━━━━━\n"
                f"💵 <b>Net Profit Today:</b> <code>₹{profit_today:.2f}</code>\n"
                f"👥 <b>Total Active Users (All Panels):</b> <code>{active_users}</code>\n"
                f"💰 <b>Funds Sitting in Wallets:</b> <code>₹{wallet_funds:.2f}</code>\n"
                f"📦 <b>Orders Placed Today:</b> <code>{orders_today}</code>\n"
                f"⏳ <b>Pending Order Queue:</b> <code>{pending_q}</code>\n"
                f"🌐 <b>Active Child Panels:</b> <code>{child_cnt}</code>\n"
                f"🔥 <b>Ultra-Cheap Services Active:</b> <code>{cheap_count}</code>"
            )
            bot_obj.send_message(ADMIN_ID, msg, parse_mode="HTML")

        @bot_obj.message_handler(func=lambda m: m.text == "👥 Admin: Manage Users" and m.from_user.id == ADMIN_ID)
        def h_admin_manage_users(m):
            set_state(0, ADMIN_ID, {"state": "wait_manage_uid"})
            bot_obj.send_message(ADMIN_ID, "🔍 Enter the <b>User ID</b> (Main Panel):", parse_mode="HTML", reply_markup=back_cancel_kb())

        @bot_obj.message_handler(func=lambda m: get_state(0, ADMIN_ID).get("state") == "wait_manage_uid" and m.from_user.id == ADMIN_ID)
        def h_admin_manage_uid(m):
            try:
                target_uid = int((m.text or "").strip())
            except Exception:
                return bot_obj.send_message(ADMIN_ID, "❌ User ID must be numbers.", reply_markup=back_cancel_kb())
            user = execute_db("SELECT username, first_name, balance, total_spent, is_banned FROM users WHERE child_id=0 AND user_id=?", (target_uid,), fetch=True)
            if not user:
                return bot_obj.send_message(ADMIN_ID, "❌ User not found.")
            status = "🔴 BANNED" if user[4] else "🟢 ACTIVE"
            msg = f"👤 <b>USER</b> <code>{target_uid}</code> (@{user[0]})\n💰 <b>Wallet:</b> ₹{user[2]:.2f}\n📈 <b>Spent:</b> ₹{user[3]:.2f}\n🛡️ <b>Status:</b> {status}"
            kb = InlineKeyboardMarkup(row_width=2)
            kb.add(InlineKeyboardButton("➕ Add Balance", callback_data=f"adm_add_{target_uid}"), InlineKeyboardButton("➖ Deduct Balance", callback_data=f"adm_sub_{target_uid}"))
            kb.add(InlineKeyboardButton("✅ Unban User" if user[4] else "🚫 Ban User", callback_data=f"adm_{'unban' if user[4] else 'ban'}_{target_uid}"))
            pop_state(0, ADMIN_ID)
            bot_obj.send_message(ADMIN_ID, msg, parse_mode="HTML", reply_markup=main_kb(ADMIN_ID))
            bot_obj.send_message(ADMIN_ID, "⚙️ <b>Actions:</b>", parse_mode="HTML", reply_markup=kb)

        @bot_obj.callback_query_handler(func=lambda c: c.data.startswith("adm_") and c.from_user.id == ADMIN_ID)
        def h_admin_user_actions(c):
            bot_obj.answer_callback_query(c.id)
            parts = c.data.split("_")
            action, target_uid = parts[1], int(parts[2])
            if action == "add":
                set_state(0, ADMIN_ID, {"state": "wait_adm_add", "uid": target_uid})
                bot_obj.send_message(ADMIN_ID, f"➕ Enter amount to <b>ADD</b> to User <code>{target_uid}</code>:", parse_mode="HTML", reply_markup=back_cancel_kb())
            elif action == "sub":
                set_state(0, ADMIN_ID, {"state": "wait_adm_sub", "uid": target_uid})
                bot_obj.send_message(ADMIN_ID, f"➖ Enter amount to <b>DEDUCT</b> from User <code>{target_uid}</code>:", parse_mode="HTML", reply_markup=back_cancel_kb())
            elif action == "ban":
                execute_db("UPDATE users SET is_banned=1 WHERE child_id=0 AND user_id=?", (target_uid,))
                safe_edit(bot_obj, f"🚫 <b>User {target_uid} BANNED.</b>", c.message.chat.id, c.message.message_id)
            elif action == "unban":
                execute_db("UPDATE users SET is_banned=0 WHERE child_id=0 AND user_id=?", (target_uid,))
                safe_edit(bot_obj, f"✅ <b>User {target_uid} UNBANNED.</b>", c.message.chat.id, c.message.message_id)

        @bot_obj.message_handler(func=lambda m: get_state(0, ADMIN_ID).get("state") in ["wait_adm_add", "wait_adm_sub"] and m.from_user.id == ADMIN_ID)
        def h_admin_bal_adjust(m):
            st_data = get_state(0, ADMIN_ID)
            action, target_uid = st_data["state"], st_data["uid"]
            try:
                amt = float((m.text or "").strip())
            except Exception:
                return bot_obj.send_message(ADMIN_ID, "❌ Numbers only.", reply_markup=back_cancel_kb())
            if action == "wait_adm_add":
                execute_db("UPDATE users SET balance=balance+? WHERE child_id=0 AND user_id=?", (amt, target_uid))
                bot_obj.send_message(ADMIN_ID, f"✅ <b>Added ₹{amt:.2f}</b> to <code>{target_uid}</code>.", parse_mode="HTML", reply_markup=main_kb(ADMIN_ID))
                try:
                    bot_obj.send_message(target_uid, f"🎁 <b>₹{amt:.2f}</b> added to your wallet by Admin!", parse_mode="HTML")
                except Exception:
                    pass
            else:
                user = execute_db("SELECT balance FROM users WHERE child_id=0 AND user_id=?", (target_uid,), fetch=True)
                new_bal = max(0.0, (user[0] if user else 0.0) - amt)
                execute_db("UPDATE users SET balance=? WHERE child_id=0 AND user_id=?", (new_bal, target_uid))
                bot_obj.send_message(ADMIN_ID, f"✅ <b>Deducted ₹{amt:.2f}</b> from <code>{target_uid}</code>.", parse_mode="HTML", reply_markup=main_kb(ADMIN_ID))
            pop_state(0, ADMIN_ID)

        @bot_obj.message_handler(func=lambda m: m.text == "🧠 Admin: Smart Sync" and m.from_user.id == ADMIN_ID)
        def h_admin_smart_sync(m):
            bot_obj.send_message(ADMIN_ID, "🧠 <i>Smart Sync v2.0 running...</i>", parse_mode="HTML")
            res, _ = call_provider_api("provider_primary", "services")
            if not res or not isinstance(res, list):
                return bot_obj.send_message(ADMIN_ID, "❌ Provider API Failed or returned invalid data.")

            margin_row = execute_db("SELECT value FROM settings WHERE key='global_margin'", fetch=True)
            margin = float(margin_row[0]) if margin_row else 1.50
            categories, platform_all_candidates = {}, {}

            for s in res:
                try:
                    rate = float(s.get('rate', 0))
                    if rate <= 0:
                        continue
                    cat_name = s.get('category', 'General').strip()
                    svc_name = s.get('name', 'Service').strip()
                    platform = detect_platform(cat_name, svc_name)
                    s['_platform'], s['_rate'] = platform, rate
                    categories.setdefault(cat_name, []).append(s)
                    platform_all_candidates.setdefault(platform, []).append(s)
                except Exception:
                    continue

            selected_services = {}
            for cat_name, svcs in categories.items():
                cat_lower = cat_name.lower()
                if any(x in cat_lower for x in ['like', 'view', 'share', 'impression', 'reach']):
                    svcs.sort(key=lambda x: x['_rate'])
                    best = svcs[:3]
                elif any(x in cat_lower for x in ['follower', 'subscriber', 'member']):
                    hq = [x for x in svcs if any(k in x.get('name', '').lower() for k in ['refill', 'guarantee', 'hq', 'non drop', 'real'])] or svcs
                    hq.sort(key=lambda x: x['_rate'])
                    best = hq[:3]
                else:
                    svcs.sort(key=lambda x: x['_rate'])
                    best = svcs[:2]
                for s in best:
                    selected_services[int(s['service'])] = (s, 0)

            cheap_total = 0
            for plat, svcs in platform_all_candidates.items():
                svcs.sort(key=lambda x: x['_rate'])
                for s in svcs[:10]:
                    selected_services[int(s['service'])] = (s, 1)
                    cheap_total += 1

            rows_to_insert = []
            for sid, (s, is_cheap_flag) in selected_services.items():
                try:
                    platform = s['_platform']
                    cat_name = s.get('category', 'General').strip()
                    name = s.get('name', 'Service').strip()
                    rate = s['_rate']
                    min_q, max_q = int(s.get('min', 10)), int(s.get('max', 100000))
                    avg = "10-30 Mins" if any(w in name.lower() for w in ["instant", "fast"]) else "1-6 Hours"
                    rows_to_insert.append((sid, platform, cat_name, name, 'provider_primary', sid, rate, min_q, max_q, avg, margin, 0, is_cheap_flag))
                except Exception:
                    continue

            execute_db("DELETE FROM managed_services")
            execute_db(
                """INSERT OR REPLACE INTO managed_services
                (service_id, platform, category, name, provider, provider_service_id, rate, min_qty, max_qty, avg_time, margin, disabled, is_cheap)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                rows_to_insert, many=True
            )
            bot_obj.send_message(ADMIN_ID, f"✅ <b>Smart Sync Complete!</b>\n📦 Curated: <code>{len(rows_to_insert)}</code> | 🔥 Cheap Hub: <code>{cheap_total}</code>", parse_mode="HTML")

        @bot_obj.message_handler(func=lambda m: m.text == "📈 Admin: Margin" and m.from_user.id == ADMIN_ID)
        def h_admin_margin(m):
            set_state(0, ADMIN_ID, {"state": "wait_margin"})
            bot_obj.send_message(ADMIN_ID, "📈 <b>Enter global profit % (e.g. 50):</b>", parse_mode="HTML", reply_markup=back_cancel_kb())

        @bot_obj.message_handler(func=lambda m: get_state(0, ADMIN_ID).get("state") == "wait_margin" and m.from_user.id == ADMIN_ID)
        def h_process_margin(m):
            try:
                pct = float((m.text or "").strip())
                multiplier = 1.0 + (pct / 100.0)
                execute_db("UPDATE settings SET value=? WHERE key='global_margin'", (str(multiplier),))
                execute_db("UPDATE managed_services SET margin=?", (multiplier,))
                bot_obj.send_message(ADMIN_ID, f"✅ Margin updated to {pct}% markup.", parse_mode="HTML", reply_markup=main_kb(ADMIN_ID))
            except Exception:
                bot_obj.send_message(ADMIN_ID, "❌ Numbers only.")
            pop_state(0, ADMIN_ID)

        @bot_obj.message_handler(func=lambda m: m.text == "📢 Admin: Broadcast" and m.from_user.id == ADMIN_ID)
        def h_admin_broadcast(m):
            set_state(0, ADMIN_ID, {"state": "wait_broadcast"})
            bot_obj.send_message(ADMIN_ID, "📢 <b>Enter broadcast message (Main Panel):</b>", parse_mode="HTML", reply_markup=back_cancel_kb())

        @bot_obj.message_handler(func=lambda m: get_state(0, ADMIN_ID).get("state") == "wait_broadcast" and m.from_user.id == ADMIN_ID)
        def h_process_broadcast(m):
            users = execute_db("SELECT user_id FROM users WHERE child_id=0 AND is_banned=0", fetch_all=True) or []
            sent = 0
            for (u_id,) in users:
                try:
                    bot_obj.send_message(u_id, f"📢 <b>ANNOUNCEMENT:</b>\n\n{m.text}", parse_mode="HTML")
                    sent += 1
                    time.sleep(0.04)
                except Exception:
                    pass
            bot_obj.send_message(ADMIN_ID, f"✅ Broadcast sent to {sent} users.", parse_mode="HTML", reply_markup=main_kb(ADMIN_ID))
            pop_state(0, ADMIN_ID)

        @bot_obj.message_handler(func=lambda m: m.text == "🎫 Admin: Tickets" and m.from_user.id == ADMIN_ID)
        def h_admin_view_tickets(m):
            tickets = execute_db("SELECT ticket_id, user_id, message FROM tickets WHERE child_id=0 AND status='OPEN' LIMIT 5", fetch_all=True) or []
            if not tickets:
                return bot_obj.send_message(ADMIN_ID, "✅ No open tickets.")
            for t in tickets:
                bot_obj.send_message(ADMIN_ID, f"🎫 <b>Ticket #{t[0]}</b>\nUser: <code>{t[1]}</code>\n💬 {html.escape(t[2] or '')}", parse_mode="HTML")

        @bot_obj.message_handler(func=lambda m: m.text == "💾 Admin: Backup DB" and m.from_user.id == ADMIN_ID)
        def handle_admin_backup(m):
            bot_obj.send_message(ADMIN_ID, "⏳ <i>Generating snapshot...</i>", parse_mode="HTML")
            backup_file = f"backup_{int(time.time())}.db"
            try:
                with db_lock:
                    with sqlite3.connect(DB_PATH) as src, sqlite3.connect(backup_file) as dst:
                        src.backup(dst)
                with open(backup_file, 'rb') as doc:
                    bot_obj.send_document(ADMIN_ID, doc, caption="💾 <b>Database Backup</b> ✅", parse_mode="HTML")
            except Exception as e:
                bot_obj.send_message(ADMIN_ID, f"❌ Backup Failed: <code>{html.escape(str(e))}</code>", parse_mode="HTML")
            finally:
                if os.path.exists(backup_file):
                    os.remove(backup_file)

        @bot_obj.message_handler(func=lambda m: m.text == "🔄 Admin: Restore DB" and m.from_user.id == ADMIN_ID)
        def handle_admin_restore_prompt(m):
            set_state(0, ADMIN_ID, {"state": "wait_for_db_upload"})
            bot_obj.send_message(ADMIN_ID, "⚠️ Upload <code>.db</code> file below:", parse_mode="HTML", reply_markup=back_cancel_kb())

        @bot_obj.message_handler(content_types=['document'])
        def handle_document_upload(m):
            if m.from_user.id == ADMIN_ID and get_state(0, ADMIN_ID).get("state") == "wait_for_db_upload":
                if not m.document.file_name.endswith('.db'):
                    return bot_obj.send_message(ADMIN_ID, "❌ .db file only.", reply_markup=main_kb(ADMIN_ID))
                temp_file = f"restore_{int(time.time())}.db"
                try:
                    bot_obj.send_message(ADMIN_ID, "⏳ <i>Restoring...</i>", parse_mode="HTML")
                    downloaded = bot_obj.download_file(bot_obj.get_file(m.document.file_id).file_path)
                    with open(temp_file, 'wb') as f:
                        f.write(downloaded)
                    with db_lock:
                        with sqlite3.connect(temp_file) as src, sqlite3.connect(DB_PATH) as dst:
                            src.backup(dst)
                    init_database()
                    bot_obj.send_message(ADMIN_ID, "✅ <b>RESTORED SUCCESSFULLY!</b>", parse_mode="HTML", reply_markup=main_kb(ADMIN_ID))
                except Exception as e:
                    bot_obj.send_message(ADMIN_ID, f"❌ Failed: {html.escape(str(e))}", reply_markup=main_kb(ADMIN_ID))
                finally:
                    pop_state(0, ADMIN_ID)
                    if os.path.exists(temp_file):
                        os.remove(temp_file)

# =======================================================================================
# 9. THREAD FACTORY FOR MAIN & CHILD BOTS
# =======================================================================================
def run_bot_polling_forever(bot_obj, child_id):
    backoff = 5
    while True:
        try:
            bot_obj.remove_webhook()
            time.sleep(0.5)
            bot_obj.infinity_polling(skip_pending=True, timeout=60, long_polling_timeout=30)
        except Exception as e:
            err = str(e)
            logging.error(f"[Bot child_id={child_id}] Polling error: {err}")
            if "401" in err or "Unauthorized" in err:
                logging.error(f"[Bot child_id={child_id}] Invalid token — stopping thread.")
                main_bot = get_bot_instance(0)
                if child_id != 0 and main_bot:
                    try:
                        main_bot.send_message(ADMIN_ID, f"⚠️ Child Panel #{child_id} stopped: Invalid/Unauthorized bot token.")
                    except Exception:
                        pass
                break
            time.sleep(backoff)
            backoff = min(backoff * 2, 60)

def start_child_bot_thread(child_id):
    cfg = get_child_config(child_id)
    if not cfg or not cfg["is_active"]:
        return False
    with bots_lock:
        if child_id in active_bots:
            return True
    try:
        b = telebot.TeleBot(cfg["bot_token"], threaded=True, num_threads=6)
        register_bot_handlers(b, child_id)
        with bots_lock:
            active_bots[child_id] = b
        threading.Thread(target=run_bot_polling_forever, args=(b, child_id), daemon=True).start()
        logging.info(f"Started bot thread for child_id={child_id}")
        return True
    except Exception as e:
        logging.error(f"Failed to launch child_id={child_id}: {e}")
        return False

# =======================================================================================
# 10. BACKGROUND MONITORS: AUTO-REFUNDS, @CSPLOGS & GMAIL IMAP AUTO-DEPOSIT
# =======================================================================================
def auto_refill_and_status_monitor():
    while True:
        try:
            orders = execute_db(
                "SELECT db_id, child_id, provider, api_order_id, status, user_id, quantity, service_id, cost "
                "FROM orders WHERE status IN ('pending', 'In progress', 'Processing', 'Pending')",
                fetch_all=True
            ) or []
            for o in orders:
                db_id, cid, prov, api_oid, old_status, uid, qty, sid, cost = o
                res, _ = call_provider_api(prov, 'status', {'order': api_oid})
                if res and 'status' in res:
                    new_status = str(res['status']).strip().capitalize()
                    if new_status != old_status:
                        svc = execute_db("SELECT name, platform FROM managed_services WHERE service_id=?", (sid,), fetch=True)
                        svc_name = svc[0] if svc else "SMM Service"
                        plat_name = svc[1] if svc else "Social Media"
                        tb = get_bot_instance(cid)
                        if new_status in ['Canceled', 'Cancelled', 'Partial']:
                            execute_db("UPDATE orders SET status='Refunded', profit=0.0, child_earning=0.0 WHERE db_id=?", (db_id,))
                            if cost > 0:
                                execute_db("UPDATE users SET balance = balance + ?, total_spent = MAX(0.0, total_spent - ?) WHERE child_id=? AND user_id=?", (cost, cost, cid, uid))
                                execute_db("INSERT INTO transactions (child_id, user_id, amount, status) VALUES (?, ?, ?, ?)", (cid, uid, cost, f"AUTO_REFUND_#{api_oid}"))
                            if tb:
                                try:
                                    tb.send_message(uid, f"🛡️ <b>AUTO REFUND</b> 🔄\n🧾 Order <code>#{api_oid}</code> | 💰 <code>+₹{cost:.2f}</code>", parse_mode="HTML")
                                except Exception:
                                    pass
                        elif new_status == 'Completed':
                            execute_db("UPDATE orders SET status='Completed' WHERE db_id=?", (db_id,))
                            if tb:
                                try:
                                    tb.send_message(uid, f"✅ <b>ORDER COMPLETED!</b> 🎉\n🧾 Order <code>#{api_oid}</code> | 🔢 <code>{qty:,}</code>", parse_mode="HTML")
                                except Exception:
                                    pass
                            u_row = execute_db("SELECT first_name FROM users WHERE child_id=? AND user_id=?", (cid, uid), fetch=True)
                            fname = u_row[0] if u_row else "User"
                            send_proof_log(
                                cid,
                                f"✅ <b>ORDER COMPLETED PROOF</b> 🎉\n👤 {mask_user(uid, fname)}\n🌐 {html.escape(plat_name)}\n"
                                f"📦 {html.escape(clean_service_name(svc_name, 32))}\n🔢 <code>{qty:,}</code>\n🧾 <code>#{api_oid}</code>"
                            )
                        else:
                            execute_db("UPDATE orders SET status=? WHERE db_id=?", (new_status, db_id))
        except Exception as e:
            logging.error(f"Monitor error: {e}")
        time.sleep(180)

def gmail_auto_deposit_monitor():
    while True:
        try:
            if GMAIL_USER and GMAIL_APP_PASSWORD:
                pending_tx = execute_db(
                    "SELECT tx_id, child_id, user_id, amount, utr FROM transactions "
                    "WHERE status='PENDING' AND utr IS NOT NULL AND utr != ''",
                    fetch_all=True
                ) or []
                for tx_id, cid, uid, amt, utr in pending_tx:
                    matched_amt = scan_gmail_for_utr(utr, amt)
                    if matched_amt is not None:
                        credit_deposit(tx_id, cid, uid, matched_amt, method="FamPay Email Auto", utr=utr)
        except Exception as e:
            logging.error(f"IMAP monitor error: {e}")
        time.sleep(AUTO_DEPOSIT_POLL_SEC)

# =======================================================================================
# 11. BOOTSTRAP
# =======================================================================================
if __name__ == '__main__':
    init_database()
    reset_temp_order_sequence_if_empty()

    # Start main bot (child_id = 0)
    main_bot = telebot.TeleBot(BOT_TOKEN, threaded=True, num_threads=10)
    register_bot_handlers(main_bot, 0)
    with bots_lock:
        active_bots[0] = main_bot
    threading.Thread(target=run_bot_polling_forever, args=(main_bot, 0), daemon=True).start()

    # Start all active child panel bots from DB
    active_children = execute_db("SELECT child_id FROM child_panels WHERE is_active=1", fetch_all=True) or []
    for (cid,) in active_children:
        start_child_bot_thread(cid)

    # Start background monitors
    threading.Thread(target=auto_refill_and_status_monitor, daemon=True).start()
    threading.Thread(target=gmail_auto_deposit_monitor, daemon=True).start()

    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
