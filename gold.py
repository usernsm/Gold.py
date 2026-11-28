#!/usr/bin/env python3
# Gold Drop Dhamaka — Unified Merged Runner
# Merged from: by-lionel.py + GoldDropmodified.py + auto2.py win/SMS capture
# =============================================================================

import requests, json, base64, hashlib, hmac, time, os, sys, random, itertools
import re, sqlite3, threading, argparse, io, struct, zlib, string, secrets
from datetime import datetime
from collections import deque, Counter
from urllib.parse import urlparse, parse_qs, unquote

import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

try:
    from rich.console import Console
    from rich.prompt import Prompt
    _rich_ok = True
    console = Console()
except ImportError:
    _rich_ok = False
    console = None

try:
    import telebot
    from telebot import types
    _telebot_ok = True
except ImportError:
    _telebot_ok = False

try:
    from solvegate import SolveGate as _SolveGateSDK
except ImportError:
    _SolveGateSDK = None

try:
    from patchright.sync_api import sync_playwright
    _playwright_ok = True
except ImportError:
    try:
        from playwright.sync_api import sync_playwright
        _playwright_ok = True
    except ImportError:
        _playwright_ok = False

# =============================================================================
# CONFIG
# =============================================================================
BOT_TOKEN       = os.environ.get("9148320305:AAHYRqbtFfzeX6OPT_wbdSDdlLJJKKwwh3M",       "").strip()
ADMIN_CHAT_ID   = os.environ.get("6420941417",   "").strip()
BATCH_CODE      = os.environ.get("BATCH_CODE",      "KKD2LS01261026").strip()
BASE_URL        = "https://golddropgolddhamaka.com"
PINCODE         = os.environ.get("PINCODE",         "500001").strip()
IP_API_KEY      = "W3uwTeHN4EN2hAd"
MASTER_KEY_SEED = os.environ.get("MASTER_KEY",      "1435467957").strip()

OTP_TIMEOUT     = 60
OTP_LOOKBACK    = 30
OTP_DIGITS      = 6
OTP_KEYWORD     = "bigcity"
MIN_FIREBASE_MSGS = 5

CAPBYPASS_CREATE_URL  = "https://api.capbypass.pro/createTask"
CAPBYPASS_RESULT_URL  = "https://api.capbypass.pro/getTaskResult"
CAPBYPASS_BALANCE_URL = "https://api.capbypass.pro/getBalance"
SITEKEY               = "0x4AAAAAAGE1rl5Luu7yDEl0"
TURNSTILE_URL         = "https://www.golddropgolddhamaka.com/login/"
CAPTCHA_TIMEOUT       = 240

SOLVEGATE_KEY   = os.environ.get("SOLVEGATE_KEY",
                  "sk_live_utHDUD0c09SFoODinblZukhOTazPWFsQQzZFYnU8").strip()

DB_PATH             = "golddrop.db"
PANELS_FILE         = "golddrop_panels.json"
BIGCITY_REWARDS_FILE = "bigcity_rewards.json"

FIREBASE_OTP_SUBPATHS = [
    "messages", "sms", "inbox", "Sms", "SMS", "callLogs",
    "call_logs", "smsList", "sms_list", "mms", "notifications"
]

PINCODES = ["500001", "509412", "501101", "505532",
            "500002", "500003", "500004", "500005"]
_pincode_iter = itertools.cycle(PINCODES)
def next_pincode(): return str(next(_pincode_iter))

# =============================================================================
# WIN SYSTEM + WIN SMS CAPTURE (from auto2.py)
# =============================================================================
CODE_LEN = 12
REDEEM_URL = "https://www.golddropwins.com/"

REWARD_PATTERNS = [
    re.compile(r"Reward\s*Code\s*(?:is|:)?\s*[:\s]*\*?\s*([A-Za-z0-9]{12})\b", re.I),
    re.compile(r"Your\s*Reward\s*Code\s*(?:is|:)?\s*[:\s]*\*?\s*([A-Za-z0-9]{12})\b", re.I),
    re.compile(r"Winning\s*Code\s*(?:is|:)?\s*[:\s]*\*?\s*([A-Za-z0-9]{12})\b", re.I),
    re.compile(r"Voucher\s*Code\s*(?:is|:)?\s*[:\s]*\*?\s*([A-Za-z0-9]{12})\b", re.I),
]

def extract_reward_code(text):
    if not text:
        return ""
    for rx in REWARD_PATTERNS:
        m = rx.search(text)
        if m:
            code = m.group(1).rstrip(".*").upper()
            if len(code) == CODE_LEN and code.isalnum() and not code.startswith("KKD2"):
                return code
    return ""

def is_msg_recent(m, max_age_seconds=900):
    if not isinstance(m, dict):
        return True
    for f in ('id', 'timestamp', 'time', 'date'):
        v = m.get(f)
        if isinstance(v, (int, float)):
            try:
                ts = v / 1000.0 if v > 1e11 else float(v)
                if ts > 1e8:
                    return (time.time() - ts) <= max_age_seconds
            except Exception:
                pass
        elif v and str(v).isdigit():
            try:
                n = int(v)
                ts = n / 1000.0 if n > 1e11 else float(n)
                if ts > 1e8:
                    return (time.time() - ts) <= max_age_seconds
            except Exception:
                pass
    return True

def is_special_reward(prize_label="", text=""):
    s = f"{prize_label} {text}".lower().strip()
    if not s:
        return False
    special_keywords = (
        "voucher", "coupon", "gold", "coin", "gram", "gm", "100gm", "10gm",
        "amazon", "flipkart", "swiggy", "zomato", "myntra", "uber", "bms",
        "bookmyshow", "bike", "car", "phone", "tv", "gift", "watch",
        "bumper", "mega", "physical", "special", "hamper", "ticket"
    )
    for kw in special_keywords:
        if kw in s:
            return True
    is_cashback = "cashback" in s or "cash" in s or re.search(r'\b(?:₹|rs\.?)\s*\d+\b', s)
    if is_cashback:
        return False
    return prize_label.lower() not in ("none", "false", "0", "null", "")

SMS_SUBPATHS = ["messages", "sms", "inbox", "Sms", "SMS"]

def wait_for_reward_sms(firebase_url, device_id, timeout=15):
    deadline = time.time() + timeout
    s = requests.Session()
    s.headers.update(HEADERS_BROWSER)
    while time.time() < deadline:
        for subpath in SMS_SUBPATHS:
            try:
                r = s.get(f"{firebase_url.rstrip('/')}/{subpath}/{device_id}.json", timeout=3.0)
                if r.status_code == 200 and isinstance(r.json(), dict):
                    for m in reversed(list(r.json().values())):
                        if isinstance(m, dict):
                            body = str(m.get("body") or m.get("message") or m.get("text") or "")
                            if body:
                                code = extract_reward_code(body)
                                if code and len(code) == CODE_LEN:
                                    return code
            except Exception:
                pass
        time.sleep(1.5)
    return ""

def log_reward(phone, code, win_type="Reward", source="Auto-Register"):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open("golddrop_rewards.txt", "a", encoding="utf-8") as f:
        f.write(f"{ts} | {phone or '?'} | {code} | {win_type} | {source}\n")

# =============================================================================
# IDENTITY
# =============================================================================
FIRST_NAMES = ["Aarav","Aditya","Akash","Amit","Ankit","Arjun","Arnav","Aryan","Ashish","Ayush",
    "Dev","Dhruv","Gaurav","Harsh","Hemant","Ishaan","Karan","Krishna","Kunal","Manish",
    "Mohit","Neeraj","Nikhil","Nitin","Om","Pranav","Prateek","Rahul","Raj","Rajesh",
    "Ravi","Ritesh","Rohit","Rohan","Sachin","Sagar","Sahil","Sanjay","Shivam","Shubham",
    "Siddharth","Sourav","Sumit","Suresh","Tarun","Uday","Varun","Vikas","Vikram","Vivek",
]
LAST_NAMES = ["Agarwal","Arora","Bansal","Batra","Bhatt","Chauhan","Chawla","Chopra","Desai","Dubey",
    "Garg","Goyal","Gupta","Jain","Joshi","Kapoor","Kaur","Khatri","Kumar","Mahajan",
    "Malhotra","Mehta","Mishra","Mittal","Nair","Pandey","Patel","Pillai","Rai","Rawat",
    "Reddy","Saxena","Shah","Sharma","Shukla","Singh","Sinha","Srivastava","Tiwari","Verma",
]
CHARSET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"

def random_name():
    return f"{random.choice(FIRST_NAMES)} {random.choice(LAST_NAMES)}"

def random_email(name=""):
    base = name.lower().replace(" ", random.choice([".", "_", ""]))
    suffix = random.choice([str(random.randint(1, 9999)), str(random.randint(10, 99)), ""])
    domains = ["gmail.com", "yahoo.com", "outlook.com", "hotmail.com"]
    return f"{base}{suffix}@{random.choice(domains)}"

def generate_random_identity():
    name = random_name()
    return name, random_email(name)

# =============================================================================
# HEADERS
# =============================================================================
HEADERS_BROWSER = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 Safari/537.36",
    "Accept": "*/*",
    "Origin": BASE_URL,
    "Referer": BASE_URL + "/",
    "sec-ch-ua": '"Not-A.Brand";v="99", "Brave";v="157", "Chromium";v="157"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
    "sec-fetch-site": "same-origin",
    "sec-fetch-mode": "cors",
    "sec-fetch-dest": "empty",
    "accept-language": "en-US,en;q=0.8",
    "sec-gpc": "1",
}

# =============================================================================
# ENCODING
# =============================================================================
def encode_data(payload_dict, t_ms, data_key):
    pl = {**payload_dict, "t": str(t_ms)}
    t_b64   = base64.b64encode(str(t_ms).encode()).decode()
    json_b64 = base64.b64encode(json.dumps(pl, separators=(",", ":")).encode()).decode()
    hmac_key = data_key[4:18]
    sig      = hmac.new(hmac_key.encode(), (t_b64 + "." + json_b64).encode(), hashlib.sha256).hexdigest()
    f        = base64.b64encode(sig.encode()).decode()
    p, rlen  = random.randint(1, 6), random.randint(2, 8)
    rstr     = "".join(random.choices(CHARSET, k=rlen))
    return f"{t_b64}.{json_b64}.{rlen}{p}{f[:p]}{rstr}{f[p:]}"

def encode_payload(payload_dict, data_key):
    t = str(int(time.time() * 1000))
    return encode_data(payload_dict, t, data_key), t

def decode_response(raw):
    if hasattr(raw, "json"):
        try:
            raw = raw.json()
        except Exception:
            return {"raw_text": getattr(raw, "text", "")}
    if isinstance(raw, dict) and "resp" in raw:
        try:
            return json.loads(base64.b64decode(raw["resp"] + "==").decode("utf-8"))
        except Exception:
            pass
    return raw

# =============================================================================
# IMAGE
# =============================================================================
_image_cache = None

def get_active_image_payload():
    global _image_cache
    if _image_cache:
        return _image_cache
    for fname in ("base64_cache.txt", "image_base64.txt"):
        if os.path.exists(fname):
            try:
                with open(fname, "r") as f:
                    b64 = f.read().strip()
                if b64:
                    raw = base64.b64decode(b64)
                    _image_cache = {"b64": b64, "bytes": raw, "size_kb": round(len(raw)/1024, 1)}
                    return _image_cache
            except Exception:
                pass
    if os.path.exists("photo.jpg"):
        try:
            with open("photo.jpg", "rb") as f:
                raw = f.read()
            b64 = base64.b64encode(raw).decode()
            _image_cache = {"b64": b64, "bytes": raw, "size_kb": round(len(raw)/1024, 1)}
            return _image_cache
        except Exception:
            pass
    return None

def set_image_from_bytes(raw_bytes):
    global _image_cache
    b64 = base64.b64encode(raw_bytes).decode()
    _image_cache = {"b64": b64, "bytes": raw_bytes, "size_kb": round(len(raw_bytes)/1024, 1)}
    with open("base64_cache.txt", "w") as f:
        f.write(b64)
    with open("photo.jpg", "wb") as f:
        f.write(raw_bytes)
    return _image_cache

def set_image_from_b64(b64_str):
    return set_image_from_bytes(base64.b64decode(b64_str))

# =============================================================================
# SQLITE
# =============================================================================
def init_db():
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS processed (
        phone TEXT PRIMARY KEY, status TEXT, reward TEXT, ts TEXT)""")
    con.commit()
    con.close()

def is_processed(phone):
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("SELECT 1 FROM processed WHERE phone=?", (phone,))
    r = cur.fetchone()
    con.close()
    return r is not None

def mark_processed(phone, status, reward=""):
    con = sqlite3.connect(DB_PATH)
    con.execute("INSERT OR REPLACE INTO processed (phone,status,reward,ts) VALUES (?,?,?,?)",
                (phone, status, reward, datetime.now().isoformat()))
    con.commit()
    con.close()

def stats_summary():
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("SELECT COUNT(*) FROM processed"); total = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM processed WHERE status='success'"); succ = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM processed WHERE status='success' AND reward!=''"); rewards = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM processed WHERE status='verified_no_reward'"); ver_no = cur.fetchone()[0]
    con.close()
    return total, succ, rewards, ver_no

def recent_phones(n=12):
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("SELECT phone,status,reward,ts FROM processed ORDER BY ts DESC LIMIT ?", (n,))
    rows = cur.fetchall()
    con.close()
    return rows

# =============================================================================
# MAIN (stub — yahan tumhara registration flow aayega)
# =============================================================================
def main():
    init_db()
    print("golddrop_merged.py loaded — win system + win SMS capture ready.")
    return 0

if __name__ == "__main__":
    sys.exit(main())